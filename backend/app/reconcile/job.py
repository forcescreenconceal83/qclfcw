# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Job de reconciliation : positions en base vs exchange via ccxt. Ecrit risk_events si ecart."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.models import EngineRow, Position, RiskEvent
from app.reconcile.compare import Discrepancy, compare_positions
from app.risk.events import emit
from app.risk.limits import load_limits

log = get_logger(__name__)

PAPER_ENGINES = {"core_paper", "satellite", "freqtrade"}


def declared_positions(session: Session, engine: str) -> dict[str, float]:
    rows = session.execute(
        select(Position).where(Position.engine == engine, Position.status == "open")
    ).scalars()
    out: dict[str, float] = {}
    for p in rows:
        out[p.pair] = out.get(p.pair, 0.0) + p.qty
    return out


def fetch_exchange_positions(settings: Settings) -> dict[str, float]:
    from app.core.exchange import make_exchange

    ex = make_exchange(settings, with_keys=True)
    out: dict[str, float] = {}
    for p in ex.fetch_positions():
        contracts = float(p.get("contracts") or 0.0)
        if contracts:
            out[str(p["symbol"])] = out.get(str(p["symbol"]), 0.0) + contracts
    return out


def record_discrepancies(
    session: Session, engine: str, discrepancies: list[Discrepancy]
) -> list[RiskEvent]:
    events: list[RiskEvent] = []
    for d in discrepancies:
        ev = emit(
            session,
            "reconcile_mismatch",
            "critical",
            {
                "pair": d.pair,
                "declared_qty": d.declared_qty,
                "actual_qty": d.actual_qty,
                "kind": d.kind,
            },
            action="stop_engine",
            engine=engine,
        )
        events.append(ev)
    if events:
        row = session.execute(
            select(EngineRow).where(EngineRow.name == engine)
        ).scalar_one_or_none()
        if row is not None:
            row.status = "stopped"
    return events


def run_reconcile(
    session: Session,
    settings: Settings | None = None,
    fetch_actual: Callable[[Settings], dict[str, float]] | None = None,
) -> dict[str, Any]:
    s = settings or get_settings()
    engines = [r.name for r in session.execute(select(EngineRow)).scalars()]
    report: dict[str, Any] = {}
    tolerance = load_limits(session).reconcile_tolerance
    for name in engines:
        if name in PAPER_ENGINES:
            report[name] = {"skipped": "paper"}
            continue
        if not s.exchange_api_key and fetch_actual is None:
            report[name] = {"skipped": "no_api_key"}
            continue
        declared = declared_positions(session, name)
        try:
            actual = (fetch_actual or fetch_exchange_positions)(s)
        except Exception as exc:  # noqa: BLE001
            log.warning("reconcile_fetch_failed", engine=name, error=str(exc))
            report[name] = {"error": str(exc)}
            continue
        disc = compare_positions(declared, actual, tolerance)
        record_discrepancies(session, name, disc)
        report[name] = {"discrepancies": len(disc)}
        if disc:
            log.error("reconcile_mismatch", engine=name, count=len(disc))
    return report
