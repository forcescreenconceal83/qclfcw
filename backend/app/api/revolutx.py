# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Routes de la page Revolut X : conseils en lecture seule sur le compte reel (ADR-018)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.logging import get_logger
from app.models.revolutx import RevolutXSnapshot
from app.revolutx import service
from app.revolutx.client import RevolutXError
from app.revolutx.execution import ExecutionError, execute_recommendation, prepare

router = APIRouter(prefix="/revolutx", tags=["revolutx"])
log = get_logger(__name__)


class StatusOut(BaseModel):
    configured: bool
    last_snapshot_at: datetime | None
    sync: dict[str, Any]
    sync_running: bool


class OverviewOut(BaseModel):
    configured: bool
    snapshot_id: int | None
    generated_at: datetime | None
    payload: dict[str, Any] | None
    sync_running: bool


class EquityPoint(BaseModel):
    ts: datetime
    total_value_usd: float
    realized_pnl_usd: float | None
    unrealized_pnl_usd: float | None


def _overview(session: Session, settings: Settings) -> OverviewOut:
    snap = service.latest_snapshot(session)
    return OverviewOut(
        configured=service.is_configured(settings),
        snapshot_id=snap.id if snap else None,
        generated_at=snap.ts if snap else None,
        payload=json.loads(snap.payload_json) if snap else None,
        sync_running=service.backfill_running(),
    )


@router.get("/status", response_model=StatusOut)
def status(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> StatusOut:
    snap = service.latest_snapshot(db)
    return StatusOut(
        configured=service.is_configured(settings),
        last_snapshot_at=snap.ts if snap else None,
        sync=service._sync_out(service.sync_state(db)),
        sync_running=service.backfill_running(),
    )


@router.get("/overview", response_model=OverviewOut)
def overview(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> OverviewOut:
    return _overview(db, settings)


@router.post("/refresh", response_model=OverviewOut)
def refresh(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> OverviewOut:
    if not service.is_configured(settings):
        raise HTTPException(409, "Revolut X non configure : renseigner la cle dans Configuration")
    try:
        service.refresh(db, settings)
        db.commit()
    except RevolutXError as exc:
        db.rollback()
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, f"cle Revolut X invalide : {exc}") from exc
    st = service.sync_state(db)
    if not (st.backfill_done and st.tx_backfill_done):
        service.start_full_sync_thread()
    return _overview(db, settings)


@router.get("/trades")
def trades(
    limit: int = Query(500, ge=1, le=5000), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    snap = service.latest_snapshot(db)
    rates: dict[str, float] = {"USD": 1.0}
    if snap:
        rates = json.loads(snap.payload_json).get("rates_usd") or rates
    return service.trade_rows(db, rates, limit=limit)


@router.get("/equity", response_model=list[EquityPoint])
def equity(
    days: int = Query(90, ge=1, le=3650), db: Session = Depends(get_db)
) -> list[EquityPoint]:
    since = datetime.now(UTC) - timedelta(days=days)
    rows = db.execute(
        select(RevolutXSnapshot).where(RevolutXSnapshot.ts >= since).order_by(RevolutXSnapshot.ts)
    ).scalars()
    # un point par heure au plus (le dernier de chaque heure)
    by_hour: dict[str, RevolutXSnapshot] = {}
    for r in rows:
        by_hour[r.ts.strftime("%Y-%m-%dT%H")] = r
    return [
        EquityPoint(
            ts=r.ts,
            total_value_usd=r.total_value_usd,
            realized_pnl_usd=r.realized_pnl_usd,
            unrealized_pnl_usd=r.unrealized_pnl_usd,
        )
        for r in by_hour.values()
    ]


# ---------------------------------------------------------------------------
# Execution sur clic humain (ADR-021)


class ExecuteIn(BaseModel):
    snapshot_id: int
    action: str
    asset: str
    order_type: str = "market"
    fraction: float = 1.0  # part de la recommandation (0,5 = 50 %)
    confirm_amount_usd: float | None = None
    # ordre manuel sur une opportunite speculative (ADR-026)
    source: str = "recommendation"
    amount_usd: float | None = None
    intent_id: str | None = None
    confirm_asset: str | None = None


class PlanOut(BaseModel):
    allowed: bool
    blockers: list[str]
    action: str
    asset: str
    symbol: str | None
    side: str
    order_type: str
    fraction: float = 1.0
    base_size: str | None
    quote_size: str | None
    price: str | None
    est_price_usd: float | None
    est_amount_usd: float
    est_fee_usd: float
    client_order_id: str
    already_sent: bool = False
    warnings: list[str] = []
    source: str = "recommendation"


class ExecuteOut(BaseModel):
    plan: PlanOut
    venue_order_id: str
    state: str


def _plan_out(plan: dict[str, Any], already_sent: bool = False) -> PlanOut:
    data = {k: v for k, v in plan.items() if k != "body"}
    return PlanOut(**data, already_sent=already_sent)


@router.post("/execute/preview", response_model=PlanOut)
def execute_preview(
    body: ExecuteIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> PlanOut:
    """Ordre exact et blocages, sans rien envoyer."""
    from app.models.revolutx import RevolutXExecution

    if not service.is_configured(settings):
        raise HTTPException(409, "Revolut X non configure")
    client = service.build_client(settings)
    try:
        plan, _rec = prepare(
            db,
            client,
            snapshot_id=body.snapshot_id,
            action=body.action,
            asset=body.asset,
            order_type=body.order_type,
            confirm_amount_usd=None,
            settings=settings,
            fraction=body.fraction,
            source=body.source,
            amount_usd=body.amount_usd,
            intent_id=body.intent_id,
        )
    except ExecutionError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    except RevolutXError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        client.close()
    sent = db.get(RevolutXExecution, plan.client_order_id)
    return _plan_out(plan.to_dict(), already_sent=sent is not None and sent.status != "error")


@router.post("/execute", response_model=ExecuteOut)
def execute(
    body: ExecuteIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> ExecuteOut:
    """Envoie un ordre reel. Exige la confirmation du montant affiche."""
    if not service.is_configured(settings):
        raise HTTPException(409, "Revolut X non configure")
    if body.confirm_amount_usd is None:
        raise HTTPException(400, "confirmation du montant requise")
    if body.source == "manual_opportunity" and (body.confirm_asset or "").strip().upper() != (
        body.asset.upper()
    ):
        raise HTTPException(400, f"recopier le ticker {body.asset} pour confirmer l'ordre manuel")
    client = service.build_client(settings)
    try:
        result = execute_recommendation(
            db,
            client,
            snapshot_id=body.snapshot_id,
            action=body.action,
            asset=body.asset,
            order_type=body.order_type,
            confirm_amount_usd=body.confirm_amount_usd,
            settings=settings,
            fraction=body.fraction,
            source=body.source,
            amount_usd=body.amount_usd,
            intent_id=body.intent_id,
        )
        db.commit()
    except ExecutionError as exc:
        db.commit()  # conserve la trace d'un envoi en erreur
        raise HTTPException(exc.status, exc.message) from exc
    finally:
        client.close()
    # recalcul en arriere-plan : soldes et conseils a jour apres l'ordre
    service.start_full_sync_thread()
    return ExecuteOut(
        plan=_plan_out(result["plan"]),
        venue_order_id=result["venue_order_id"],
        state=result["state"],
    )


class ExecutionRowOut(BaseModel):
    client_order_id: str
    snapshot_id: int
    action: str
    asset: str
    symbol: str
    order_type: str
    est_amount_usd: float
    fraction: float
    source: str = "recommendation"
    status: str
    venue_order_id: str | None
    error: str | None
    created_at: datetime


@router.get("/executions", response_model=list[ExecutionRowOut])
def executions(
    limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)
) -> list[ExecutionRowOut]:
    from app.models.revolutx import RevolutXExecution

    rows = db.execute(
        select(RevolutXExecution).order_by(RevolutXExecution.created_at.desc()).limit(limit)
    ).scalars()
    return [
        ExecutionRowOut(
            client_order_id=r.client_order_id,
            snapshot_id=r.snapshot_id,
            action=r.action,
            asset=r.asset,
            symbol=r.symbol,
            order_type=r.order_type,
            est_amount_usd=r.est_amount_usd,
            fraction=r.fraction,
            source=r.source,
            status=r.status,
            venue_order_id=r.venue_order_id,
            error=r.error,
            created_at=r.created_at,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Analyse LLM d'une recommandation (ADR-022) : lecture seule, sans effet sur l'ordre


class ExplainIn(BaseModel):
    snapshot_id: int
    action: str
    asset: str


@router.post("/explain")
def explain(body: ExplainIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.agents.base import LlmUnavailableError
    from app.agents.revolutx_news import explain_recommendation
    from app.models.revolutx import RevolutXExplanation, RevolutXSnapshot

    key = f"{body.snapshot_id}:{body.action}:{body.asset}"
    cached = db.get(RevolutXExplanation, key)
    if cached is not None:
        return dict(json.loads(cached.payload_json), cached=True)
    snap = db.get(RevolutXSnapshot, body.snapshot_id)
    if snap is None or snap.payload_json == "{}":
        raise HTTPException(404, "calcul introuvable : actualiser")
    payload = json.loads(snap.payload_json)
    rec = next(
        (
            r
            for r in payload.get("recommendations") or []
            if r.get("action") == body.action and r.get("asset") == body.asset
        ),
        None,
    )
    if rec is None:
        raise HTTPException(404, "recommandation absente de ce calcul")
    try:
        out = explain_recommendation(db, rec, payload.get("asset_names") or {})
    except LlmUnavailableError as exc:
        db.commit()
        raise HTTPException(409, f"analyse LLM indisponible : {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        db.commit()  # l'appel en erreur reste journalise dans llm_calls
        raise HTTPException(502, f"analyse LLM en echec : {str(exc)[:200]}") from exc
    db.add(RevolutXExplanation(key=key, payload_json=json.dumps(out, ensure_ascii=False)))
    db.commit()
    return dict(out, cached=False)
