# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Synchronise l'etat et les positions des moteurs externes dans la base (toutes les minutes)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.engines.base import Engine, EnginePosition
from app.models import EngineRow, Position, utcnow

log = get_logger(__name__)


def upsert_engine_row(session: Session, engine: Engine) -> EngineRow:
    st = engine.status()
    row = session.execute(select(EngineRow).where(EngineRow.name == st.name)).scalar_one_or_none()
    if row is None:
        row = EngineRow(name=st.name)
        session.add(row)
    row.mode = st.mode
    row.status = st.status
    if st.last_seen is not None:
        row.last_seen = st.last_seen
    row.details_json = json.dumps(st.details, default=str)
    return row


def _state(d: EnginePosition) -> str:
    return json.dumps({"mark_price": d.mark_price, "unrealized": d.unrealized_pnl})


def sync_positions(
    session: Session, engine: Engine, declared: list[EnginePosition]
) -> dict[str, int]:
    """Upsert des positions declarees ; celles disparues sont fermees au dernier mark."""
    opened = {
        p.external_id: p
        for p in session.execute(
            select(Position).where(Position.engine == engine.name, Position.status == "open")
        ).scalars()
        if p.external_id
    }
    created = updated = closed = 0
    seen: set[str] = set()
    for d in declared:
        seen.add(d.external_id)
        row = opened.get(d.external_id)
        if row is None:
            if not d.inputs:
                log.warning("position_without_inputs_skipped", engine=engine.name, pair=d.pair)
                continue
            session.add(
                Position(
                    engine=engine.name,
                    strategy=d.strategy,
                    pair=d.pair,
                    side=d.side,
                    status="open",
                    external_id=d.external_id,
                    opened_at=d.opened_at,
                    entry_price=d.entry_price,
                    qty=d.qty,
                    notional_usd=d.notional_usd,
                    fees=d.fees,
                    funding=d.funding,
                    inputs_json=json.dumps(d.inputs, default=str),
                    state_json=_state(d),
                )
            )
            created += 1
        else:
            row.qty = d.qty
            row.fees = d.fees
            row.funding = d.funding
            row.notional_usd = d.notional_usd
            row.state_json = _state(d)
            updated += 1
    for ext_id, row in opened.items():
        if ext_id in seen:
            continue
        st: dict[str, Any] = json.loads(row.state_json or "{}")
        row.status = "closed"
        row.closed_at = utcnow()
        row.exit_price = float(st.get("mark_price", row.entry_price))
        row.exit_reason = row.exit_reason or "engine_closed"
        row.pnl_net = float(st.get("unrealized", 0.0))
        closed += 1
    return {"created": created, "updated": updated, "closed": closed}


def run_sync(session: Session, engines: list[Engine]) -> dict[str, Any]:
    report: dict[str, Any] = {}
    for engine in engines:
        row = upsert_engine_row(session, engine)
        if row.status in {"offline", "error", "unknown"}:
            report[engine.name] = {"status": row.status}
            continue
        synced = sync_positions(session, engine, engine.positions())
        report[engine.name] = {"status": row.status, **synced}
    return report
