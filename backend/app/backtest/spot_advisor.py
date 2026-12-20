# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backtest journalier du conseiller spot (ADR-018). Fonctions pures, aucun I/O.

Chaque jour : decision a la cloture avec les regles de `app/strategies/spot_advisor.py`, execution
a l'ouverture du jour suivant avec frais taker et slippage (regle 7). Aucun look-ahead : l'equity
du jour i ne depend que des bougies jusqu'au jour i. Comparaison au panier equipondere en hold et
a BTC hold sur la meme periode.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.backtest.metrics import PerfMetrics, compute_metrics
from app.revolutx.pnl import FilledOrder, replay
from app.strategies.spot_advisor import (
    AdvisorContext,
    AssetState,
    Candle,
    Holding,
    Recommendation,
    SpotAdvisorParams,
    TrendSignals,
    Wallet,
    recommend,
    trend_signals_series,
)


@dataclass
class AdvisorBacktestResult:
    days: list[int]
    equity: list[float]
    metrics: PerfMetrics
    benchmarks: dict[str, PerfMetrics]
    benchmark_equity: dict[str, list[float]]
    n_trades: int = 0
    fees_usd: float = 0.0
    slippage_usd: float = 0.0
    turnover_usd: float = 0.0
    avg_invested_weight: float = 0.0
    wins: int = 0
    losses: int = 0
    rules: dict[str, int] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        basket = self.benchmarks.get("basket")
        closed = self.wins + self.losses
        out: dict[str, Any] = {
            "start": _iso(self.days[0]) if self.days else None,
            "end": _iso(self.days[-1]) if self.days else None,
            "total_return": self.metrics.total_return,
            "annualized_return": self.metrics.annualized_return,
            "sharpe": self.metrics.sharpe,
            "max_drawdown": self.metrics.max_drawdown,
            "volatility": self.metrics.volatility,
            "days": self.metrics.days,
            "n_trades": self.n_trades,
            "fees_usd": self.fees_usd,
            "slippage_usd": self.slippage_usd,
            "turnover_usd": self.turnover_usd,
            "avg_invested_weight": self.avg_invested_weight,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": self.wins / closed if closed else None,
            "rules": self.rules,
            "benchmarks": {k: _perf(v) for k, v in self.benchmarks.items()},
            "periods": self.periods(),
        }
        out["verdict"] = verdict(
            sharpe=self.metrics.sharpe,
            total=self.metrics.total_return,
            basket=basket.total_return if basket else 0.0,
            mdd=self.metrics.max_drawdown,
            basket_mdd=basket.max_drawdown if basket else 0.0,
        )
        return out

    def periods(self, n: int = 2) -> list[dict[str, Any]]:
        """Decoupage en n sous-periodes egales (robustesse)."""
        size = len(self.equity) // n
        rows: list[dict[str, Any]] = []
        for k in range(n):
            lo = k * size
            hi = len(self.equity) if k == n - 1 else (k + 1) * size + 1
            if hi - lo < 3:
                continue
            m = compute_metrics(self.equity[lo:hi])
            b = self.benchmark_equity.get("basket", [])
            bm = compute_metrics(b[lo:hi]) if len(b) >= hi else None
            rows.append(
                {
                    "start": _iso(self.days[lo]),
                    "end": _iso(self.days[hi - 1]),
                    "total_return": m.total_return,
                    "sharpe": m.sharpe,
                    "max_drawdown": m.max_drawdown,
                    "basket_total_return": bm.total_return if bm else None,
                }
            )
        return rows


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts / 1000, tz=UTC).date().isoformat()


def _perf(m: PerfMetrics) -> dict[str, float | int]:
    return {
        "total_return": m.total_return,
        "annualized_return": m.annualized_return,
        "sharpe": m.sharpe,
        "max_drawdown": m.max_drawdown,
        "volatility": m.volatility,
        "days": m.days,
    }


def verdict(*, sharpe: float, total: float, basket: float, mdd: float, basket_mdd: float) -> str:
    """positive : Sharpe > 1 et bat le hold. defensive : bat le hold avec un drawdown moindre mais
    sans Sharpe suffisant (garde-fou de risque, pas source de rendement). negative sinon."""
    if sharpe > 1.0 and total > basket:
        return "positive"
    if total > basket and mdd > basket_mdd:
        return "defensive"
    return "negative"


def adopt(
    baseline: dict[str, Any], variant: dict[str, Any], max_dd_worsening: float = 0.05
) -> bool:
    """Critere d'adoption pre-declare d'un signal optionnel, sur des `summary()` :
    Sharpe ameliore sur toute la periode ET rendement total ameliore dans les deux moities ET
    drawdown maximal pas degrade de plus de `max_dd_worsening` (5 points)."""
    b_periods, v_periods = baseline["periods"], variant["periods"]
    if len(b_periods) != len(v_periods) or not b_periods:
        return False
    halves_better = all(
        v["total_return"] > b["total_return"] for b, v in zip(b_periods, v_periods, strict=True)
    )
    return (
        variant["sharpe"] > baseline["sharpe"]
        and halves_better
        and variant["max_drawdown"] >= baseline["max_drawdown"] - max_dd_worsening
    )


def fear_greed_by_day(points: dict[int, int], days: list[int]) -> dict[int, int]:
    """Valeur du Fear & Greed Index utilisable pour la decision a la cloture du jour d.

    alternative.me horodate chaque valeur a 00:00 UTC du jour de publication : la valeur
    horodatee d est donc connue a la cloture du jour d. On prend la derniere valeur horodatee
    <= d (debut du jour), jamais une valeur publiee pendant ou apres le jour d (aucun look-ahead).
    """
    if not points:
        return {}
    stamps = sorted(points)
    out: dict[int, int] = {}
    j = -1
    for d in sorted(days):
        while j + 1 < len(stamps) and stamps[j + 1] <= d:
            j += 1
        if j >= 0:
            out[d] = points[stamps[j]]
    return out


def _hold_equity(
    data: dict[str, list[Candle]], days: list[int], capital: float, fee: float, slippage: float
) -> list[float]:
    """Panier equipondere achete a l'ouverture du premier jour, conserve."""
    first = days[0]
    starters = {a: {c.ts: c for c in bars} for a, bars in data.items()}
    members = [a for a, by in starters.items() if first in by]
    if not members:
        return []
    alloc = capital / len(members)
    qty = {a: alloc * (1 - fee) / (starters[a][first].open * (1 + slippage)) for a in members}
    last = {a: starters[a][first].open for a in members}
    out: list[float] = []
    for d in days:
        for a in members:
            bar = starters[a].get(d)
            if bar:
                last[a] = bar.close
        out.append(sum(qty[a] * last[a] for a in members))
    return out


def run_advisor_backtest(
    data: dict[str, list[Candle]],
    params: SpotAdvisorParams,
    capital: float,
    *,
    fee: float = 0.0009,
    slippage: float = 0.0005,
    funding: dict[str, dict[int, float]] | None = None,
    start_ts: int | None = None,
    fear_greed: dict[int, int] | None = None,
) -> AdvisorBacktestResult:
    """`fear_greed` : valeurs brutes du Fear & Greed Index {horodatage ms: valeur}, alignees sur les
    jours par `fear_greed_by_day`. Le regime de BTC du contexte vient des bougies BTC de `data`."""
    by_ts: dict[str, dict[int, Candle]] = {a: {c.ts: c for c in bars} for a, bars in data.items()}
    signals: dict[str, dict[int, TrendSignals]] = {}
    for a, bars in data.items():
        series = trend_signals_series(bars, params)
        signals[a] = {c.ts: s for c, s in zip(bars, series, strict=True)}
    days = sorted({c.ts for bars in data.values() for c in bars})
    if start_ts is not None:
        days = [d for d in days if d >= start_ts]
    if not days:
        raise ValueError("aucune bougie a backtester")
    fg_by_day = fear_greed_by_day(fear_greed or {}, days)

    cash = capital
    qty: dict[str, float] = {}
    cost: dict[str, float] = {}
    last_close: dict[str, float] = {}
    last_signal: dict[str, TrendSignals] = {}
    pending: list[Recommendation] = []
    fills: list[FilledOrder] = []
    equity: list[float] = []
    invested: list[float] = []
    result_rules: dict[str, int] = {}
    fees_total = slip_total = turnover = 0.0

    for i, d in enumerate(days):
        # 1. execution a l'ouverture des decisions de la veille (ventes d'abord)
        for rec in sorted(pending, key=lambda r: r.action != "sell"):
            bar = by_ts[rec.asset].get(d)
            if bar is None:
                continue
            held = qty.get(rec.asset, 0.0)
            if rec.action == "sell":
                q = min(rec.qty, held)
                if q <= 0:
                    continue
                px = bar.open * (1 - slippage)
                gross = q * px
                f = gross * fee
                cash += gross - f
                cost[rec.asset] = cost.get(rec.asset, 0.0) * (1 - q / held)
                qty[rec.asset] = held - q
                slip_total += q * bar.open * slippage
                oid = f"{i}-{rec.asset}-s"
                fills.append(FilledOrder(oid, d, rec.asset, "USD", "sell", q, px, f))
            else:
                spend = min(rec.amount_usd, cash)
                if spend <= 0:
                    continue
                f = spend * fee
                px = bar.open * (1 + slippage)
                q = (spend - f) / px
                cash -= spend
                qty[rec.asset] = held + q
                cost[rec.asset] = cost.get(rec.asset, 0.0) + spend
                slip_total += q * bar.open * slippage
                oid = f"{i}-{rec.asset}-b"
                fills.append(FilledOrder(oid, d, rec.asset, "USD", "buy", q, px, f))
            fees_total += f
            turnover += rec.amount_usd
            result_rules[rec.rule] = result_rules.get(rec.rule, 0) + 1
        pending = []

        # 2. cloture : equity et decisions pour le lendemain
        states: dict[str, AssetState] = {}
        for a in data:
            bar = by_ts[a].get(d)
            if bar is not None:
                last_close[a] = bar.close
                last_signal[a] = signals[a][d]
            if a in last_close and (bar is not None or qty.get(a, 0.0) > 0):
                states[a] = AssetState(
                    asset=a,
                    price_usd=last_close[a],
                    trend=last_signal.get(a),
                    funding_annualized=(funding or {}).get(a, {}).get(d),
                )
        holdings_value = sum(q * last_close[a] for a, q in qty.items() if q > 0)
        total = cash + holdings_value
        equity.append(total)
        invested.append(holdings_value / total if total > 0 else 0.0)
        holdings = {
            a: Holding(
                asset=a,
                qty=q,
                available_qty=q,
                cost_basis_usd=cost.get(a, 0.0) / q if q > 0 else None,
                known_qty=q,
            )
            for a, q in qty.items()
            if q > 1e-12
        }
        btc = last_signal.get("BTC")
        ctx = AdvisorContext(
            entries_allowed=True,
            btc_regime=btc.regime if btc is not None else None,
            fear_greed=fg_by_day.get(d),
        )
        advice = recommend(states, Wallet(holdings, cash, cash), ctx, params)
        pending = advice.recommendations

    trades, _ = replay(fills, {"USD": 1.0})
    closed = [t.realized_pnl_usd for t in trades if t.realized_pnl_usd is not None]
    basket = _hold_equity(data, days, capital, fee, slippage)
    bench_equity: dict[str, list[float]] = {"basket": basket}
    if "BTC" in data:
        bench_equity["btc"] = _hold_equity({"BTC": data["BTC"]}, days, capital, fee, slippage)
    return AdvisorBacktestResult(
        days=days,
        equity=equity,
        metrics=compute_metrics(equity),
        benchmarks={k: compute_metrics(v) for k, v in bench_equity.items() if v},
        benchmark_equity=bench_equity,
        n_trades=len(fills),
        fees_usd=fees_total,
        slippage_usd=slip_total,
        turnover_usd=turnover,
        avg_invested_weight=sum(invested) / len(invested) if invested else 0.0,
        wins=sum(1 for p in closed if p > 0),
        losses=sum(1 for p in closed if p < 0),
        rules=result_rules,
    )
