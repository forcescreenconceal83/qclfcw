# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Moteur de backtest evenementiel pour le funding arbitrage.

Horloge : les timestamps de funding (toutes les 8 h ou 4 h selon la paire).
A chaque evenement : encaissement du funding des positions ouvertes, mark-to-market,
puis application des regles pures de app.strategies.funding_arb.
Frais et slippage sur chaque leg a l'entree et a la sortie (regle 7).
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.backtest.metrics import PerfMetrics, compute_metrics
from app.strategies.funding_arb import (
    FundingArbParams,
    OpenPosition,
    PairSnapshot,
    Portfolio,
    evaluate,
    liquidation_distance,
    window_size,
)


@dataclass(frozen=True)
class FundingPoint:
    ts: int  # ms
    rate: float


@dataclass
class PriceSeries:
    """Serie de prix (close) indexee par timestamp ms, recherche du dernier prix connu."""

    ts: list[int]
    close: list[float]

    def at(self, t: int) -> float | None:
        i = bisect.bisect_right(self.ts, t) - 1
        if i < 0:
            return None
        return self.close[i]


@dataclass(frozen=True)
class PairData:
    pair: str
    funding: list[FundingPoint]
    interval_hours: float
    spot: PriceSeries
    perp: PriceSeries


@dataclass
class Trade:
    pair: str
    opened_ts: int
    closed_ts: int | None
    entry_spot: float
    entry_perp: float
    exit_spot: float | None
    exit_perp: float | None
    qty: float
    notional: float
    funding: float = 0.0
    fees: float = 0.0
    basis_pnl: float = 0.0
    exit_reason: str | None = None
    entry_metrics: dict[str, float] = field(default_factory=dict)

    @property
    def pnl_net(self) -> float:
        return self.funding + self.basis_pnl - self.fees

    @property
    def hold_days(self) -> float:
        end = self.closed_ts if self.closed_ts is not None else self.opened_ts
        return (end - self.opened_ts) / 86_400_000


@dataclass
class BacktestResult:
    params: FundingArbParams
    initial_capital: float
    equity_ts: list[int]
    equity: list[float]
    btc_hold: list[float]
    trades: list[Trade]
    metrics: PerfMetrics
    btc_metrics: PerfMetrics
    total_funding: float
    total_fees: float
    total_basis: float
    rotations: int

    def summary(self) -> dict[str, Any]:
        closed = [t for t in self.trades if t.closed_ts is not None]
        wins = sum(1 for t in closed if t.pnl_net > 0)
        return {
            "initial_capital": self.initial_capital,
            "final_equity": self.equity[-1] if self.equity else self.initial_capital,
            "total_return": self.metrics.total_return,
            "annualized_return": self.metrics.annualized_return,
            "sharpe": self.metrics.sharpe,
            "max_drawdown": self.metrics.max_drawdown,
            "volatility": self.metrics.volatility,
            "days": self.metrics.days,
            "rotations": self.rotations,
            "trades_closed": len(closed),
            "win_rate": wins / len(closed) if closed else 0.0,
            "avg_hold_days": (sum(t.hold_days for t in closed) / len(closed)) if closed else 0.0,
            "total_funding": self.total_funding,
            "total_fees": self.total_fees,
            "total_basis": self.total_basis,
            "btc_hold_return": self.btc_metrics.total_return,
            "btc_hold_annualized": self.btc_metrics.annualized_return,
            "btc_hold_sharpe": self.btc_metrics.sharpe,
            "btc_hold_max_drawdown": self.btc_metrics.max_drawdown,
        }


def _leg_cost(notional: float, params: FundingArbParams) -> float:
    fee = params.taker_fee if params.use_taker else params.maker_fee
    return notional * (fee + params.slippage)


def _mark_to_market(
    positions: dict[str, OpenPosition], data: dict[str, PairData], t: int
) -> tuple[float, bool]:
    """Valeur des positions ouvertes (spot au marche + marge + PnL latent du short)."""
    total = 0.0
    ok = True
    for pair, pos in positions.items():
        d = data[pair]
        spot = d.spot.at(t)
        perp = d.perp.at(t)
        if spot is None or perp is None:
            ok = False
            total += pos.qty * pos.entry_spot + pos.margin
            continue
        total += pos.qty * spot + pos.margin + pos.qty * (pos.entry_perp - perp)
    return total, ok


def run_backtest(
    data: dict[str, PairData],
    params: FundingArbParams,
    initial_capital: float = 10_000.0,
    btc_spot: PriceSeries | None = None,
) -> BacktestResult:
    # Horloge : union des timestamps de funding
    events: dict[int, list[str]] = {}
    for pair, d in data.items():
        for fp in d.funding:
            events.setdefault(fp.ts, []).append(pair)
    timeline = sorted(events)
    if not timeline:
        raise ValueError("aucune donnee de funding")

    rate_hist: dict[str, list[float]] = {p: [] for p in data}
    idx: dict[str, int] = {p: 0 for p in data}
    max_window = max(window_size(params.lookback_days, d.interval_hours) for d in data.values())

    cash = initial_capital
    positions: dict[str, OpenPosition] = {}
    open_trades: dict[str, Trade] = {}
    trades: list[Trade] = []
    total_funding = 0.0
    total_fees = 0.0
    total_basis = 0.0

    equity_ts: list[int] = []
    equity: list[float] = []
    btc_hold: list[float] = []
    last_day: str | None = None
    btc0: float | None = None

    for t in timeline:
        # 1. funding encaisse et historique des taux
        for pair in events[t]:
            d = data[pair]
            fp = d.funding[idx[pair]]
            idx[pair] += 1
            rate_hist[pair].append(fp.rate)
            if len(rate_hist[pair]) > max_window * 2:
                rate_hist[pair] = rate_hist[pair][-max_window * 2 :]
            pos = positions.get(pair)
            if pos is not None:
                mark = d.perp.at(t) or pos.entry_perp
                gained = fp.rate * pos.qty * mark  # short recoit le funding positif
                cash += gained
                total_funding += gained
                open_trades[pair].funding += gained

        # 2. snapshots
        snapshots: dict[str, PairSnapshot] = {}
        for pair, d in data.items():
            spot = d.spot.at(t)
            perp = d.perp.at(t)
            if spot is None or perp is None or not rate_hist[pair]:
                continue
            snapshots[pair] = PairSnapshot(
                pair=pair,
                funding_rates=tuple(rate_hist[pair]),
                funding_interval_hours=d.interval_hours,
                spot_price=spot,
                perp_price=perp,
            )

        # 3. regles
        mtm, _ = _mark_to_market(positions, data, t)
        portfolio = Portfolio(capital=cash + mtm, cash=cash, positions=dict(positions))
        signals = evaluate(snapshots, portfolio, params)
        for sig in signals:
            if sig.action == "exit":
                pos = positions.pop(sig.pair)
                tr = open_trades.pop(sig.pair)
                snap = snapshots.get(sig.pair)
                exit_spot = snap.spot_price if snap else pos.entry_spot
                exit_perp = snap.perp_price if snap else pos.entry_perp
                slip = params.slippage
                spot_fill = exit_spot * (1 - slip)
                perp_fill = exit_perp * (1 + slip)
                # slippage inclus dans les prix de fill (donc dans basis), frais a part
                fees = pos.qty * spot_fill * _fee(params) + pos.qty * perp_fill * _fee(params)
                basis = pos.qty * (spot_fill - pos.entry_spot) + pos.qty * (
                    pos.entry_perp - perp_fill
                )
                cash += pos.qty * pos.entry_spot + pos.margin + basis - fees
                total_fees += fees
                total_basis += basis
                tr.closed_ts = t
                tr.exit_spot = spot_fill
                tr.exit_perp = perp_fill
                tr.fees += fees
                tr.basis_pnl = basis
                tr.exit_reason = sig.reason
                trades.append(tr)
            elif sig.action == "enter":
                snap = snapshots[sig.pair]
                notional = sig.notional
                slip = params.slippage
                spot_fill = snap.spot_price * (1 + slip)
                perp_fill = snap.perp_price * (1 - slip)
                qty = notional / spot_fill
                margin = qty * perp_fill / params.leverage
                fees = qty * spot_fill * _fee(params) + qty * perp_fill * _fee(params)
                cost = qty * spot_fill + margin + fees
                if cost > cash:
                    continue
                cash -= cost
                total_fees += fees
                pos = OpenPosition(
                    pair=sig.pair,
                    entry_spot=spot_fill,
                    entry_perp=perp_fill,
                    qty=qty,
                    opened_ts=t,
                    margin=margin,
                )
                positions[sig.pair] = pos
                open_trades[sig.pair] = Trade(
                    pair=sig.pair,
                    opened_ts=t,
                    closed_ts=None,
                    entry_spot=spot_fill,
                    entry_perp=perp_fill,
                    exit_spot=None,
                    exit_perp=None,
                    qty=qty,
                    notional=notional,
                    fees=fees,
                    entry_metrics=dict(sig.metrics),
                )

        # 4. equity journaliere (derniere valeur du jour)
        day = datetime.fromtimestamp(t / 1000, tz=UTC).strftime("%Y-%m-%d")
        mtm, _ = _mark_to_market(positions, data, t)
        eq = cash + mtm
        btc_px = btc_spot.at(t) if btc_spot else None
        if btc_px is not None and btc0 is None:
            btc0 = btc_px
        btc_val = initial_capital * (btc_px / btc0) if (btc_px and btc0) else initial_capital
        if day == last_day:
            equity[-1] = eq
            equity_ts[-1] = t
            btc_hold[-1] = btc_val
        else:
            equity.append(eq)
            equity_ts.append(t)
            btc_hold.append(btc_val)
            last_day = day

    # positions encore ouvertes : valorisees au marche, non fermees
    trades.extend(open_trades.values())

    metrics = compute_metrics(equity)
    btc_metrics = compute_metrics(btc_hold)
    return BacktestResult(
        params=params,
        initial_capital=initial_capital,
        equity_ts=equity_ts,
        equity=equity,
        btc_hold=btc_hold,
        trades=trades,
        metrics=metrics,
        btc_metrics=btc_metrics,
        total_funding=total_funding,
        total_fees=total_fees,
        total_basis=total_basis,
        rotations=sum(1 for t in trades),
    )


def _fee(params: FundingArbParams) -> float:
    return params.taker_fee if params.use_taker else params.maker_fee


def liq_distance_now(pos: OpenPosition, mark: float, params: FundingArbParams) -> float:
    return liquidation_distance(pos, mark, params)
