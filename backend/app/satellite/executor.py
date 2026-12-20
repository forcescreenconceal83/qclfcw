# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Moteur satellite en paper : entrees apres approbation humaine, sorties mecaniques.

PaperBroker avec frais DEX et slippage fonction de la taille vs liquidite. Positions en base
(engine='satellite', comptabilite isolee : capital = initial_capital_usd x satellite_max_pct).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.engines.base import Engine, EnginePnl, EnginePosition, EngineStatus
from app.engines.paper_broker import PaperBroker
from app.models import Candidate, EngineRow, Position, utcnow
from app.risk.killswitch import entries_allowed
from app.satellite.rules import (
    CandidateView,
    SatelliteParams,
    SatPosition,
    SatSignal,
    approval_expired,
    dex_slippage,
    entry_eligible,
    exit_signal,
    position_size_usd,
    slots_available,
)

log = get_logger(__name__)

ENGINE_NAME = "satellite"
STRATEGY = "new_tokens"


def _loads(s: str | None) -> dict[str, Any]:
    if not s:
        return {}
    data: dict[str, Any] = json.loads(s)
    return data


class PriceSource:
    """Prix courant d'un candidat (market_json rafraichi par l'enrichissement)."""

    def price(self, c: Candidate) -> float | None:
        p = _loads(c.market_json).get("price_usd")
        return float(p) if p else None

    def liquidity(self, c: Candidate) -> float | None:
        v = _loads(c.market_json).get("liquidity_usd")
        return float(v) if v else None


class SatelliteEngine(Engine):
    name = ENGINE_NAME

    def __init__(
        self,
        params: SatelliteParams,
        total_capital: float,
        satellite_capital: float,
        prices: PriceSource | None = None,
    ) -> None:
        self.params = params
        self.total_capital = total_capital
        self.initial_capital = satellite_capital
        self.prices = prices or PriceSource()
        self.broker = PaperBroker(ENGINE_NAME, params.dex_fee, 0.0)
        self._session: Session | None = None

    def bind(self, session: Session) -> SatelliteEngine:
        self._session = session
        return self

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("SatelliteEngine.bind(session) requis")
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

    def _candidate_for(self, p: Position) -> Candidate | None:
        cid = _loads(p.state_json).get("candidate_id")
        return self.session.get(Candidate, int(cid)) if cid else None

    def cash(self) -> float:
        closed = self.session.execute(
            select(Position.pnl_net).where(
                Position.engine == ENGINE_NAME, Position.status == "closed"
            )
        ).scalars()
        cash = self.initial_capital + float(sum(closed))
        for p in self._open():
            cash -= p.qty * p.entry_price + p.fees
            cash += float(_loads(p.state_json).get("realized_partial", 0.0))
        return cash

    # --- interface ---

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
        out: list[EnginePosition] = []
        for p in self._open():
            st = _loads(p.state_json)
            mark = float(st.get("mark_price") or p.entry_price)
            out.append(
                EnginePosition(
                    external_id=str(p.id),
                    pair=p.pair,
                    strategy=STRATEGY,
                    side="long",
                    qty=p.qty,
                    entry_price=p.entry_price,
                    mark_price=mark,
                    notional_usd=p.qty * mark,
                    unrealized_pnl=p.qty * (mark - p.entry_price) - p.fees,
                    fees=p.fees,
                    opened_at=p.opened_at,
                    inputs=_loads(p.inputs_json),
                )
            )
        return out

    def pnl(self) -> EnginePnl:
        opened = self._open()
        unreal = 0.0
        exposure = 0.0
        for p in opened:
            mark = float(_loads(p.state_json).get("mark_price") or p.entry_price)
            unreal += p.qty * (mark - p.entry_price) - p.fees
            exposure += p.qty * mark
        closed = list(
            self.session.execute(
                select(Position).where(Position.engine == ENGINE_NAME, Position.status == "closed")
            ).scalars()
        )
        return EnginePnl(
            realized=sum(p.pnl_net for p in closed),
            unrealized=unreal,
            fees=sum(p.fees for p in closed) + sum(p.fees for p in opened),
            exposure_usd=exposure,
            equity_usd=self.cash() + exposure,
            initial_capital_usd=self.initial_capital,
        )

    def start(self) -> None:
        self._row().status = "running"

    def stop(self) -> None:
        self._row().status = "stopped"

    def close_position(self, external_id: str, reason: str) -> None:
        for p in self._open():
            if str(p.id) == external_id:
                price = self._mark(p)
                self._close(p, SatSignal("exit", reason, 1.0), price)

    # --- entrees ---

    def enter_approved(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Entre sur les candidats approuves (non expires), dans la limite des slots et du cash.

        Kill switch actif : aucune entree, les approbations restent jusqu'a leur expiration.
        """
        now = now or utcnow()
        if self._row().status == "stopped":
            return []
        done: list[dict[str, Any]] = []
        approved = list(
            self.session.execute(
                select(Candidate)
                .where(Candidate.status == "approved")
                .order_by(Candidate.approved_at)
            ).scalars()
        )
        slots = slots_available(len(self._open()), self.params)
        kill = not entries_allowed(self.session)
        for c in approved:
            if approval_expired(c.approval_expires_at, now):
                c.status = "expired"
                done.append({"candidate": c.id, "action": "expired"})
                continue
            if kill:
                # kill switch global : aucune nouvelle entree, l'approbation reste en attente
                done.append({"candidate": c.id, "action": "skipped", "reason": "kill_switch"})
                continue
            ok, why = entry_eligible(
                CandidateView(c.llm_score, c.filters_passed, c.status, True), self.params
            )
            if not ok:
                done.append({"candidate": c.id, "action": "skipped", "reason": why})
                continue
            if slots <= 0:
                done.append({"candidate": c.id, "action": "skipped", "reason": "no_slot"})
                continue
            price = self.prices.price(c)
            if not price:
                done.append({"candidate": c.id, "action": "skipped", "reason": "no_price"})
                continue
            size = position_size_usd(self.total_capital, self.params)
            if self.cash() < size:
                done.append({"candidate": c.id, "action": "skipped", "reason": "no_cash"})
                continue
            pos = self._enter(c, price, size, now)
            slots -= 1
            done.append({"candidate": c.id, "action": "entered", "position_id": pos.id})
        return done

    def _enter(self, c: Candidate, price: float, size: float, now: datetime) -> Position:
        slip = dex_slippage(size, self.prices.liquidity(c), self.params.max_slippage)
        qty = size / (price * (1 + slip))
        pair = f"{c.token}/USD:{c.chain}"
        fill = self.broker.execute(
            self.session,
            pair,
            "buy",
            qty,
            price,
            order_type="limit",
            slippage=slip,
            details={"candidate_id": c.id, "contract": c.contract, "size_usd": size},
        )
        inputs = {
            "rule": "satellite_entry",
            "score": c.llm_score,
            "min_score": self.params.min_score,
            "filters": json.loads(c.filters_json or "{}"),
            "market": {k: v for k, v in _loads(c.market_json).items() if k != "security"},
            "approved_by": c.approved_by,
            "approved_at": c.approved_at.isoformat() if c.approved_at else None,
            "size_usd": size,
            "slippage": slip,
            "params": self.params.model_dump(),
            "reasoning": _loads(c.llm_reasoning) if c.llm_reasoning else None,
            "ts": now.isoformat(),
        }
        state = {
            "candidate_id": c.id,
            "high_water": fill.price,
            "tp_done": False,
            "mark_price": fill.price,
            "realized_partial": 0.0,
        }
        pos = Position(
            engine=ENGINE_NAME,
            strategy=STRATEGY,
            pair=pair,
            side="long",
            status="open",
            opened_at=now,
            entry_price=fill.price,
            qty=qty,
            notional_usd=qty * fill.price,
            fees=fill.fees,
            inputs_json=json.dumps(inputs, default=str),
            state_json=json.dumps(state),
        )
        self.session.add(pos)
        self.session.flush()
        if fill.order is not None:
            fill.order.position_id = pos.id
        c.status = "entered"
        log.info("satellite_enter", token=c.token, qty=qty, price=fill.price, size=size)
        publish(
            Notification(
                category="satellite",
                severity="info",
                title=f"Position satellite ouverte (paper) : {c.token}",
                body=f"{qty:.6g} a {fill.price:.6g} $, taille {size:.2f} $.",
                url=page_url(f"/positions/{pos.id}"),
            )
        )
        return pos

    # --- sorties ---

    def _mark(self, p: Position) -> float:
        c = self._candidate_for(p)
        price = self.prices.price(c) if c is not None else None
        return price or float(_loads(p.state_json).get("mark_price") or p.entry_price)

    def tick_exits(self, now: datetime | None = None) -> list[dict[str, Any]]:
        now = now or utcnow()
        row = self._row()
        done: list[dict[str, Any]] = []
        for p in self._open():
            c = self._candidate_for(p)
            price = self._mark(p)
            st = _loads(p.state_json)
            st["mark_price"] = price
            st["high_water"] = max(float(st.get("high_water", p.entry_price)), price)
            st["unrealized"] = p.qty * (price - p.entry_price) - p.fees
            p.state_json = json.dumps(st)
            sat = SatPosition(
                entry_price=p.entry_price,
                qty=p.qty,
                opened_at=p.opened_at,
                high_water=float(st["high_water"]),
                tp_done=bool(st.get("tp_done", False)),
                filters_passed_now=c.filters_passed if c is not None else None,
            )
            sig = exit_signal(sat, price, now, self.params)
            if sig is None:
                continue
            self._close(p, sig, price)
            done.append({"position_id": p.id, "action": sig.action, "reason": sig.reason})
        row.last_seen = now
        return done

    def _close(self, p: Position, sig: SatSignal, price: float) -> None:
        c = self._candidate_for(p)
        liq = self.prices.liquidity(c) if c is not None else None
        qty = p.qty * sig.fraction
        slip = dex_slippage(qty * price, liq, self.params.max_slippage)
        fill = self.broker.execute(
            self.session,
            p.pair,
            "sell",
            qty,
            price,
            position_id=p.id,
            order_type="limit",
            slippage=slip,
            details={"reason": sig.reason, "metrics": sig.metrics},
        )
        st = _loads(p.state_json)
        proceeds = qty * fill.price - fill.fees
        if sig.fraction >= 1.0:
            realized_partial = float(st.get("realized_partial", 0.0))
            p.status = "closed"
            p.closed_at = utcnow()
            p.exit_price = fill.price
            p.exit_reason = sig.reason
            p.fees += fill.fees
            cost_remaining = p.qty * p.entry_price
            p.pnl_net = realized_partial + (proceeds + fill.fees) - cost_remaining - p.fees
            st["exit_metrics"] = sig.metrics
            p.state_json = json.dumps(st)
            if c is not None:
                c.status = "closed"
            log.info("satellite_exit", pair=p.pair, reason=sig.reason, pnl_net=p.pnl_net)
            publish(
                Notification(
                    category="satellite",
                    severity="info",
                    title=f"Position satellite fermee (paper) : {p.pair}",
                    body=f"Raison : {sig.reason}. PnL net {p.pnl_net:+.2f} $ (frais inclus).",
                    url=page_url(f"/positions/{p.id}"),
                )
            )
        else:
            # TP partiel : on realise la fraction, le reste continue avec trailing
            gain = qty * (fill.price - p.entry_price) - fill.fees
            st["realized_partial"] = (
                float(st.get("realized_partial", 0.0)) + gain + qty * p.entry_price
            )
            st["tp_done"] = True
            st["high_water"] = max(float(st.get("high_water", price)), price)
            st.setdefault("reductions", []).append(
                {
                    "ts": utcnow().isoformat(),
                    "fraction": sig.fraction,
                    "reason": sig.reason,
                    "price": fill.price,
                }
            )
            p.qty -= qty
            p.notional_usd = p.qty * p.entry_price
            p.state_json = json.dumps(st)
            log.info("satellite_take_profit", pair=p.pair, fraction=sig.fraction)

    # --- approbations ---

    def expire_approvals(self, now: datetime | None = None) -> int:
        now = now or utcnow()
        n = 0
        for c in self.session.execute(
            select(Candidate).where(Candidate.status.in_(["pending_approval", "approved"]))
        ).scalars():
            if approval_expired(c.approval_expires_at, now):
                c.status = "expired"
                n += 1
        return n


def mark_pending(c: Candidate, params: SatelliteParams, now: datetime | None = None) -> bool:
    """Passe un candidat score en attente d'approbation si les regles d'entree le permettent."""
    now = now or utcnow()
    ok, _ = entry_eligible(CandidateView(c.llm_score, c.filters_passed, c.status, True), params)
    if not ok:
        c.status = "scored"
        return False
    c.status = "pending_approval"
    c.approval_expires_at = now + timedelta(hours=params.approval_ttl_hours)
    return True
