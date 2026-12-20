# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Monitor risk (toutes les minutes) : evalue les limites et applique les actions."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.engines.base import Engine
from app.engines.core_paper import CorePaperEngine
from app.models import EngineRow, PnlDaily
from app.risk import killswitch
from app.risk.events import emit
from app.risk.limits import (
    RiskLimits,
    check_daily_drawdown,
    check_liq_distances,
    check_satellite_drawdown,
    load_limits,
)

log = get_logger(__name__)


UNREADABLE = {"offline", "unknown", "error"}


def total_equity(
    core: CorePaperEngine, others: list[Engine], last_good: dict[str, float] | None = None
) -> tuple[float, list[str]]:
    """Equity globale et moteurs comptes a leur derniere valeur fiable (ADR-043).

    Un moteur injoignable ou dont la lecture n'est pas fiable (prix manquants) compte pour sa
    derniere equity fiable ; sans valeur connue, il est ignore. `last_good` est mis a jour avec
    les lectures fiables.
    """
    memo = last_good if last_good is not None else {}
    eq = core.pnl().equity_usd
    degraded: list[str] = []
    for e in others:
        pnl = None if e.status().status in UNREADABLE else e.pnl()
        if pnl is not None and pnl.equity_reliable:
            memo[e.name] = pnl.equity_usd
            eq += pnl.equity_usd
        elif e.name in memo:
            eq += memo[e.name]
            degraded.append(e.name)
    return eq, degraded


def day_start_equity(session: Session, equity_now: float, now: datetime) -> float:
    """Equity de debut de journee, memorisee dans risk_state (reset a minuit UTC)."""
    st = killswitch.get_state(session)
    today = now.date().isoformat()
    if st.day_start_date != today or not st.day_start_equity:
        st.day_start_date = today
        st.day_start_equity = equity_now
    return float(st.day_start_equity)


def satellite_window_start_equity(session: Session, limits: RiskLimits, now: datetime) -> float:
    start = (now - timedelta(days=limits.satellite_window_days)).date().isoformat()
    row = (
        session.execute(
            select(PnlDaily)
            .where(PnlDaily.engine == "satellite", PnlDaily.date >= start)
            .order_by(PnlDaily.date.asc())
        )
        .scalars()
        .first()
    )
    return row.equity if row else 0.0


def satellite_equity_now(session: Session) -> float:
    row = (
        session.execute(
            select(PnlDaily).where(PnlDaily.engine == "satellite").order_by(PnlDaily.date.desc())
        )
        .scalars()
        .first()
    )
    return row.equity if row else 0.0


def run_monitor(
    session: Session,
    core: CorePaperEngine,
    others: list[Engine],
    now: datetime | None = None,
    limits: RiskLimits | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    limits = limits or load_limits(session)
    actions: list[str] = []

    # 1. drawdown journalier global -> kill switch
    state = killswitch.get_state(session)
    last_good = _loads_equities(state.engine_equity_json)
    eq_now, degraded = total_equity(core, others, last_good)
    state.engine_equity_json = json.dumps(last_good, separators=(",", ":"))
    if degraded:
        log.warning("risk_equity_degraded", engines=degraded)
    eq_start = day_start_equity(session, eq_now, now)
    dd = check_daily_drawdown(eq_now, eq_start, limits)
    if dd is not None and not killswitch.get_state(session).kill_switch_active:
        killswitch.activate(session, f"drawdown journalier {dd.details['drawdown']:.2%}", "monitor")
        emit(session, dd.type, dd.severity, dd.details, dd.action)
        actions.append("kill_switch")

    # 2. distance de liquidation core -> reduction du short
    distances = {p.pair: p.liq_distance for p in core.positions() if p.liq_distance is not None}
    for chk in check_liq_distances(distances, limits, core.name):
        assert chk.pair is not None
        core.reduce_short(chk.pair, limits.liq_reduce_fraction)
        emit(session, chk.type, chk.severity, chk.details, chk.action, engine=core.name)
        actions.append(f"reduce_short:{chk.pair}")

    # 3. satellite < -30 % sur la fenetre -> arret du moteur satellite
    sat_now = satellite_equity_now(session)
    sat_start = satellite_window_start_equity(session, limits, now)
    sat = check_satellite_drawdown(sat_now, sat_start, limits) if sat_now else None
    if sat is not None:
        row = session.execute(
            select(EngineRow).where(EngineRow.name == "satellite")
        ).scalar_one_or_none()
        if row is not None and row.status != "stopped":
            row.status = "stopped"
            emit(session, sat.type, sat.severity, sat.details, sat.action, engine="satellite")
            actions.append("stop_satellite")

    return {"equity": eq_now, "day_start": eq_start, "actions": actions, "degraded": degraded}


def _loads_equities(raw: str | None) -> dict[str, float]:
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return {str(k): float(v) for k, v in data.items()} if isinstance(data, dict) else {}
