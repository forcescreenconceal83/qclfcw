# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Moteur core en paper : funding arb simule avec les regles pures et des donnees reelles.

Hummingbot n'a pas de paper trading natif pour les connecteurs perp (voir ADR-007). Ce moteur
applique exactement les memes regles (app.strategies.funding_arb) sur les funding rates et prix
publics de l'exchange, avec fills simules (frais + slippage) et positions en base.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.engines.base import Engine, EnginePnl, EnginePosition, EngineStatus
from app.engines.market_data import FundingHistory, MarketData
from app.engines.paper_broker import PaperBroker
from app.models import EngineRow, Position, utcnow
from app.strategies.funding_arb import (
    FundingArbParams,
    OpenPosition,
    PairSnapshot,
    Portfolio,
    Signal,
    evaluate,
    liquidation_distance,
)

log = get_logger(__name__)

ENGINE_NAME = "core_paper"
STRATEGY = "funding_arb"


def _loads(s: str | None) -> dict[str, Any]:
    if not s:
        return {}
    data: dict[str, Any] = json.loads(s)
    return data


class CorePaperEngine(Engine):
    name = ENGINE_NAME

    def __init__(
        self,
        market: MarketData,
        universe: list[dict[str, Any]],
        params: FundingArbParams,
        initial_capital: float,
        entries_allowed: Callable[[Session], bool] | None = None,
    ) -> None:
        self.market = market
        self.universe = universe
        self.params = params
        self.initial_capital = initial_capital
        self.broker = PaperBroker(ENGINE_NAME, params.taker_fee, params.slippage)
        self._entries_allowed = entries_allowed or (lambda _s: True)
        self._session: Session | None = None
        self._price_cache: dict[str, float] = {}

    # --- acces base -------------------------------------------------------

    def bind(self, session: Session) -> CorePaperEngine:
        self._session = session
        return self

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("CorePaperEngine.bind(session) requis")
        return self._session

    def _row(self) -> EngineRow:
        row = self.session.execute(
            select(EngineRow).where(EngineRow.name == ENGINE_NAME)
        ).scalar_one_or_none()
        if row is None:
            row = EngineRow(name=ENGINE_NAME, mode="paper", status="running")
            self.session.add(row)
            self.session.flush()
        return row

    def _open(self) -> list[Position]:
        return list(
            self.session.execute(
                select(Position).where(Position.engine == ENGINE_NAME, Position.status == "open")
            ).scalars()
        )

    def _closed_pnl(self) -> float:
        rows = self.session.execute(
            select(Position.pnl_net).where(
                Position.engine == ENGINE_NAME, Position.status == "closed"
            )
        ).scalars()
        return float(sum(rows))

    def cash(self) -> float:
        cash = self.initial_capital + self._closed_pnl()
        for p in self._open():
            st = _loads(p.state_json)
            cash -= p.qty * p.entry_price + float(st.get("margin", 0.0)) + p.fees
            cash += p.funding
        return cash

    # --- valorisation ---------------------------------------------------------

    def _mtm(self, p: Position, spot: float | None, perp: float | None) -> float:
        """Valeur liquidative d'une position (spot + marge + PnL latent du short)."""
        st = _loads(p.state_json)
        margin = float(st.get("margin", 0.0))
        entry_perp = float(st.get("entry_perp", p.entry_price))
        if spot is None or perp is None:
            return p.qty * p.entry_price + margin
        return p.qty * spot + margin + p.qty * (entry_perp - perp)

    def _unrealized(self, p: Position, spot: float | None, perp: float | None) -> float:
        st = _loads(p.state_json)
        margin = float(st.get("margin", 0.0))
        cost = p.qty * p.entry_price + margin
        return self._mtm(p, spot, perp) - cost + p.funding - p.fees

    def _spot_symbol(self, perp: str) -> str:
        for u in self.universe:
            if u["perp"] == perp:
                return str(u["spot"])
        return perp.split(":")[0]

    def _refresh_prices(self) -> dict[str, float]:
        symbols: list[str] = []
        for u in self.universe:
            symbols.extend([str(u["perp"]), str(u["spot"])])
        for p in self._open():
            if p.pair not in symbols:
                symbols.extend([p.pair, self._spot_symbol(p.pair)])
        try:
            self._price_cache = self.market.prices(sorted(set(symbols)))
        except Exception as exc:  # noqa: BLE001
            log.warning("prices_failed", error=str(exc))
        return self._price_cache

    # --- interface Engine -----------------------------------------------------

    def status(self) -> EngineStatus:
        row = self._row()
        return EngineStatus(
            name=ENGINE_NAME,
            mode="paper",
            status=row.status,
            last_seen=row.last_seen,
            details={"initial_capital": self.initial_capital, "backend": "paper_sim"},
        )

    def positions(self) -> list[EnginePosition]:
        prices = self._price_cache or self._refresh_prices()
        out: list[EnginePosition] = []
        for p in self._open():
            st = _loads(p.state_json)
            spot = prices.get(self._spot_symbol(p.pair))
            perp = prices.get(p.pair)
            pos = OpenPosition(
                p.pair,
                p.entry_price,
                float(st.get("entry_perp", p.entry_price)),
                p.qty,
                0,
                float(st.get("margin", 0.0)),
            )
            out.append(
                EnginePosition(
                    external_id=str(p.id),
                    pair=p.pair,
                    strategy=STRATEGY,
                    qty=p.qty,
                    entry_price=p.entry_price,
                    mark_price=spot or p.entry_price,
                    notional_usd=p.qty * (spot or p.entry_price),
                    unrealized_pnl=self._unrealized(p, spot, perp),
                    funding=p.funding,
                    fees=p.fees,
                    opened_at=p.opened_at,
                    inputs=_loads(p.inputs_json),
                    liq_distance=(liquidation_distance(pos, perp, self.params) if perp else None),
                )
            )
        return out

    def pnl(self) -> EnginePnl:
        prices = self._price_cache or self._refresh_prices()
        opened = self._open()
        unreal = 0.0
        exposure = 0.0
        for p in opened:
            spot = prices.get(self._spot_symbol(p.pair))
            perp = prices.get(p.pair)
            unreal += self._unrealized(p, spot, perp)
            exposure += self._mtm(p, spot, perp)
        closed = list(
            self.session.execute(
                select(Position).where(Position.engine == ENGINE_NAME, Position.status == "closed")
            ).scalars()
        )
        return EnginePnl(
            realized=sum(p.pnl_net for p in closed),
            unrealized=unreal,
            fees=sum(p.fees for p in closed) + sum(p.fees for p in opened),
            funding=sum(p.funding for p in closed) + sum(p.funding for p in opened),
            exposure_usd=exposure,
            equity_usd=self.cash() + exposure,
            initial_capital_usd=self.initial_capital,
        )

    def start(self) -> None:
        self._row().status = "running"

    def stop(self) -> None:
        self._row().status = "stopped"

    def reduce_short(self, pair: str, fraction: float) -> None:
        """Reduit la position (les deux legs) de `fraction` pour eloigner la liquidation."""
        for p in self._open():
            if p.pair == pair:
                self._close(p, fraction=fraction, reason="risk_reduce", snapshot=None)

    def close_position(self, external_id: str, reason: str) -> None:
        for p in self._open():
            if str(p.id) == external_id:
                self._close(p, fraction=1.0, reason=reason, snapshot=None)

    # --- boucle -------------------------------------------------------------------

    def tick(self, now: datetime | None = None) -> dict[str, Any]:
        """Un pas : accrual du funding, evaluation des regles, execution papier."""
        now = now or utcnow()
        row = self._row()
        if row.status == "stopped":
            row.last_seen = now
            return {"skipped": "stopped"}
        histories: dict[str, FundingHistory] = {}
        for u in self.universe:
            perp = str(u["perp"])
            try:
                histories[perp] = self.market.funding_history(perp, self.params.lookback_days + 2)
            except Exception as exc:  # noqa: BLE001
                log.warning("funding_history_failed", pair=perp, error=str(exc))
        prices = self._refresh_prices()

        accrued = self._accrue_funding(histories, prices)
        self._store_marks(prices)

        snapshots: dict[str, PairSnapshot] = {}
        for perp, h in histories.items():
            spot_sym = self._spot_symbol(perp)
            if perp not in prices or spot_sym not in prices or not h.rates:
                continue
            snapshots[perp] = PairSnapshot(
                pair=perp,
                funding_rates=h.rates,
                funding_interval_hours=h.interval_hours,
                spot_price=prices[spot_sym],
                perp_price=prices[perp],
            )

        open_positions: dict[str, OpenPosition] = {}
        by_pair: dict[str, Position] = {}
        for p in self._open():
            st = _loads(p.state_json)
            open_positions[p.pair] = OpenPosition(
                p.pair,
                p.entry_price,
                float(st.get("entry_perp", p.entry_price)),
                p.qty,
                int(p.opened_at.timestamp() * 1000),
                float(st.get("margin", 0.0)),
            )
            by_pair[p.pair] = p
        cash = self.cash()
        exposure = sum(
            self._mtm(p, prices.get(self._spot_symbol(p.pair)), prices.get(p.pair))
            for p in by_pair.values()
        )
        portfolio = Portfolio(capital=cash + exposure, cash=cash, positions=open_positions)
        signals = evaluate(snapshots, portfolio, self.params)
        entries_ok = self._entries_allowed(self.session)

        executed: list[dict[str, Any]] = []
        for sig in signals:
            if sig.action == "exit":
                self._close(by_pair[sig.pair], 1.0, sig.reason, snapshots.get(sig.pair), sig)
                executed.append({"action": "exit", "pair": sig.pair, "reason": sig.reason})
            elif sig.action == "enter":
                if not entries_ok:
                    executed.append(
                        {"action": "blocked", "pair": sig.pair, "reason": "kill_switch"}
                    )
                    continue
                self._enter(sig, snapshots[sig.pair], histories[sig.pair], now)
                executed.append({"action": "enter", "pair": sig.pair, "reason": sig.reason})
        row.last_seen = now
        row.status = "running"
        self.session.flush()
        return {"accrued_funding": accrued, "signals": executed, "pairs": len(snapshots)}

    def _store_marks(self, prices: dict[str, float]) -> None:
        """Memorise mark, PnL latent et distance de liquidation dans state_json (lecture API)."""
        for p in self._open():
            spot = prices.get(self._spot_symbol(p.pair))
            perp = prices.get(p.pair)
            if spot is None or perp is None:
                continue
            st = _loads(p.state_json)
            pos = OpenPosition(
                p.pair,
                p.entry_price,
                float(st.get("entry_perp", p.entry_price)),
                p.qty,
                0,
                float(st.get("margin", 0.0)),
            )
            st["mark_price"] = spot
            st["mark_perp"] = perp
            st["unrealized"] = self._unrealized(p, spot, perp)
            st["liq_distance"] = liquidation_distance(pos, perp, self.params)
            st["marked_at"] = utcnow().isoformat()
            p.state_json = json.dumps(st)

    def _accrue_funding(
        self, histories: dict[str, FundingHistory], prices: dict[str, float]
    ) -> float:
        total = 0.0
        for p in self._open():
            h = histories.get(p.pair)
            if h is None:
                continue
            st = _loads(p.state_json)
            last = int(st.get("last_funding_ts", 0))
            mark = prices.get(p.pair, float(st.get("entry_perp", p.entry_price)))
            gained = 0.0
            for ts, rate in zip(h.timestamps, h.rates, strict=True):
                if ts > last:
                    gained += rate * p.qty * mark
                    last = ts
            if gained != 0.0 or last != int(st.get("last_funding_ts", 0)):
                p.funding += gained
                st["last_funding_ts"] = last
                p.state_json = json.dumps(st)
                total += gained
        return total

    def _enter(
        self, sig: Signal, snap: PairSnapshot, hist: FundingHistory, now: datetime
    ) -> Position:
        qty = sig.notional / (snap.spot_price * (1 + self.params.slippage))
        spot_fill = self.broker.execute(
            self.session,
            self._spot_symbol(sig.pair),
            "buy",
            qty,
            snap.spot_price,
            details={"leg": "spot", "reason": sig.reason},
        )
        perp_fill = self.broker.execute(
            self.session,
            sig.pair,
            "sell",
            qty,
            snap.perp_price,
            details={"leg": "perp", "reason": sig.reason},
        )
        margin = qty * perp_fill.price / self.params.leverage
        inputs = {
            "rule": "funding_arb_entry",
            "reason": sig.reason,
            "metrics": sig.metrics,
            "params": self.params.model_dump(),
            "funding_rates_window": list(snap.funding_rates[-21:]),
            "funding_interval_hours": snap.funding_interval_hours,
            "spot_price": snap.spot_price,
            "perp_price": snap.perp_price,
            "notional_per_leg": sig.notional,
            "ts": now.isoformat(),
        }
        state = {
            "entry_perp": perp_fill.price,
            "margin": margin,
            "leverage": self.params.leverage,
            "last_funding_ts": hist.timestamps[-1] if hist.timestamps else 0,
        }
        pos = Position(
            engine=ENGINE_NAME,
            strategy=STRATEGY,
            pair=sig.pair,
            side="delta_neutral",
            status="open",
            opened_at=now,
            entry_price=spot_fill.price,
            qty=qty,
            notional_usd=qty * spot_fill.price,
            fees=spot_fill.fees + perp_fill.fees,
            inputs_json=json.dumps(inputs),
            state_json=json.dumps(state),
        )
        self.session.add(pos)
        self.session.flush()
        for fill in (spot_fill, perp_fill):
            if fill.order is not None:
                fill.order.position_id = pos.id
        log.info("paper_enter", pair=sig.pair, qty=qty, notional=sig.notional)
        return pos

    def _close(
        self,
        p: Position,
        fraction: float,
        reason: str,
        snapshot: PairSnapshot | None,
        sig: Signal | None = None,
    ) -> None:
        prices = self._price_cache or self._refresh_prices()
        spot_sym = self._spot_symbol(p.pair)
        spot_ref = snapshot.spot_price if snapshot else prices.get(spot_sym, p.entry_price)
        perp_ref = snapshot.perp_price if snapshot else prices.get(p.pair, p.entry_price)
        st = _loads(p.state_json)
        entry_perp = float(st.get("entry_perp", p.entry_price))
        margin = float(st.get("margin", 0.0))
        qty = p.qty * fraction
        spot_fill = self.broker.execute(
            self.session,
            spot_sym,
            "sell",
            qty,
            spot_ref,
            position_id=p.id,
            details={"leg": "spot", "reason": reason},
        )
        perp_fill = self.broker.execute(
            self.session,
            p.pair,
            "buy",
            qty,
            perp_ref,
            position_id=p.id,
            details={"leg": "perp", "reason": reason},
        )
        basis = qty * (spot_fill.price - p.entry_price) + qty * (entry_perp - perp_fill.price)
        fees = spot_fill.fees + perp_fill.fees
        if fraction >= 1.0:
            p.status = "closed"
            p.closed_at = utcnow()
            p.exit_price = spot_fill.price
            p.exit_reason = reason
            p.fees += fees
            p.pnl_net = p.funding + basis - p.fees
            st["exit_perp"] = perp_fill.price
            st["basis_pnl"] = basis
            if sig is not None:
                st["exit_metrics"] = sig.metrics
            p.state_json = json.dumps(st)
            log.info("paper_exit", pair=p.pair, reason=reason, pnl_net=p.pnl_net)
        else:
            # reduction partielle : on realise la part fermee dans une position fille fermee
            child = Position(
                engine=ENGINE_NAME,
                strategy=STRATEGY,
                pair=p.pair,
                side="delta_neutral",
                status="closed",
                opened_at=p.opened_at,
                closed_at=utcnow(),
                entry_price=p.entry_price,
                exit_price=spot_fill.price,
                qty=qty,
                notional_usd=qty * p.entry_price,
                fees=fees + p.fees * fraction,
                funding=p.funding * fraction,
                inputs_json=p.inputs_json,
                exit_reason=reason,
                state_json=json.dumps(
                    {"entry_perp": entry_perp, "margin": margin * fraction, "parent": p.id}
                ),
            )
            child.pnl_net = child.funding + basis - child.fees
            self.session.add(child)
            p.qty -= qty
            p.fees *= 1 - fraction
            p.funding *= 1 - fraction
            p.notional_usd = p.qty * p.entry_price
            st["margin"] = margin * (1 - fraction)
            st.setdefault("reductions", []).append(
                {"ts": utcnow().isoformat(), "fraction": fraction, "reason": reason}
            )
            p.state_json = json.dumps(st)
            log.info("paper_reduce", pair=p.pair, fraction=fraction, reason=reason)


def utc_ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)
