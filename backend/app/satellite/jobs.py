# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Jobs du pipeline satellite (appeles par le scheduler)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.engines.registry import active_params
from app.models import Candidate, utcnow
from app.satellite.enrich import enrich_and_filter
from app.satellite.executor import SatelliteEngine, mark_pending
from app.satellite.filters import FilterThresholds
from app.satellite.rules import SatelliteParams
from app.satellite.scoring import score_candidate
from app.satellite.sourcing import Http, run_sourcing

log = get_logger(__name__)


def satellite_params(session: Session) -> SatelliteParams:
    return SatelliteParams(**active_params(session, "satellite", SatelliteParams().model_dump()))


def filter_thresholds(session: Session) -> FilterThresholds:
    return FilterThresholds(
        **active_params(session, "satellite_filters", FilterThresholds().model_dump())
    )


def build_satellite(session: Session, settings: Settings | None = None) -> SatelliteEngine:
    s = settings or get_settings()
    return SatelliteEngine(
        satellite_params(session),
        total_capital=s.initial_capital_usd,
        satellite_capital=s.initial_capital_usd * s.satellite_max_pct,
    ).bind(session)


def job_sourcing(session: Session, http: Http | None = None) -> dict[str, int]:
    return run_sourcing(session, http=http)


def job_filters(session: Session, http: Http | None = None, limit: int = 100) -> dict[str, int]:
    """Enrichit et filtre les candidats sources/filtres, et re-verifie ceux en position."""
    h = http or Http()
    thresholds = filter_thresholds(session)
    rows = list(
        session.execute(
            select(Candidate)
            .where(Candidate.status.in_(["sourced", "filtered", "rejected", "entered"]))
            .order_by(Candidate.filters_at.asc().nulls_first())
            .limit(limit)
        ).scalars()
    )
    passed = failed = 0
    for c in rows:
        if enrich_and_filter(session, c, h, thresholds=thresholds):
            passed += 1
        else:
            failed += 1
    session.flush()
    return {"checked": len(rows), "passed": passed, "failed": failed}


def job_scoring(session: Session, limit: int = 10) -> dict[str, int]:
    """Score LLM des survivants non encore scores, puis mise en attente d'approbation."""
    params = satellite_params(session)
    rows = list(
        session.execute(
            select(Candidate)
            .where(Candidate.status == "filtered", Candidate.filters_passed.is_(True))
            .where(Candidate.llm_score.is_(None))
            .order_by(Candidate.filters_at.desc())
            .limit(limit)
        ).scalars()
    )
    scored = pending = 0
    for c in rows:
        if score_candidate(session, c) is None:
            break  # LLM indisponible ou budget atteint : on reessaiera
        scored += 1
        if mark_pending(c, params):
            pending += 1
            publish(
                Notification(
                    category="satellite",
                    severity="info",
                    title=f"Candidat satellite a approuver : {c.token}",
                    body=f"Score LLM {c.llm_score}. Approbation humaine requise sous "
                    f"{params.approval_ttl_hours} h, sinon le candidat expire.",
                    url=page_url("/candidats?onglet=pending_approval"),
                )
            )
    session.flush()
    return {"candidates": len(rows), "scored": scored, "pending_approval": pending}


def job_execution(session: Session) -> dict[str, Any]:
    """Toutes les 5 min : expirations, entrees approuvees, sorties mecaniques."""
    eng = build_satellite(session)
    expired = eng.expire_approvals()
    entries = eng.enter_approved()
    exits = eng.tick_exits()
    eng._row().last_seen = utcnow()
    return {"expired": expired, "entries": entries, "exits": exits}
