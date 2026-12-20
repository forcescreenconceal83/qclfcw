# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AutoCryptoBot (ADR-028) : pilotage du run en mode ombre, decisions, performance, vues IA."""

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
from app.engines import autobot as engine
from app.models import (
    AutobotAiView,
    AutobotBook,
    AutobotDecision,
    AutobotOrder,
    AutobotPosition,
    AutobotRun,
    BacktestRun,
)
from app.risk.autobot_limits import AUTOBOT_MAX_BUDGET_EUR, AutobotLimits

router = APIRouter(prefix="/autobot", tags=["autobot"])


class StartIn(BaseModel):
    budget_eur: float


class RunOut(BaseModel):
    id: int
    created_at: datetime
    mode: str
    status: str
    budget_eur: float
    budget_usd: float
    eur_usd: float
    params_version: int
    pause_reason: str | None
    no_buy_day: str | None
    stopped_at: datetime | None
    last_cycle_at: datetime | None
    breakers: list[dict[str, Any]]
    shadow_days: float


class BookOut(BaseModel):
    book: str
    cash_usd: float
    equity_usd: float
    pnl_usd: float
    pnl_pct: float
    fees_usd: float
    day_start_equity_usd: float | None


class PositionOut(BaseModel):
    book: str
    asset: str
    qty: float
    avg_cost_usd: float
    tp_done: int
    opened_at: datetime


class LiveGateOut(BaseModel):
    implemented: bool
    conditions: list[dict[str, Any]]


class StatusOut(BaseModel):
    run: RunOut | None
    books: list[BookOut]
    positions: list[PositionOut]
    limits: dict[str, Any]
    max_budget_eur: float
    live_gate: LiveGateOut


def _run_out(run: AutobotRun) -> RunOut:
    return RunOut(
        id=run.id,
        created_at=run.created_at,
        mode=run.mode,
        status=run.status,
        budget_eur=run.budget_eur,
        budget_usd=run.budget_usd,
        eur_usd=run.eur_usd,
        params_version=run.params_version,
        pause_reason=run.pause_reason,
        no_buy_day=run.no_buy_day,
        stopped_at=run.stopped_at,
        last_cycle_at=run.last_cycle_at,
        breakers=json.loads(run.last_breakers_json or "[]"),
        shadow_days=round(engine.shadow_days(run), 2),
    )


def _latest_run(session: Session) -> AutobotRun | None:
    return session.execute(
        select(AutobotRun).order_by(AutobotRun.id.desc()).limit(1)
    ).scalar_one_or_none()


def _live_gate(session: Session, run: AutobotRun | None, settings: Settings) -> LiveGateOut:
    """Conditions du reel (ADR-030) : Revolut X configure, budget <= 200 EUR, cash suffisant."""
    from app.revolutx import service

    return LiveGateOut(
        implemented=True,
        conditions=[
            {"label": "Revolut X configure", "ok": service.is_configured(settings)},
            {"label": f"Budget de {AUTOBOT_MAX_BUDGET_EUR:.0f} EUR au plus", "ok": True},
            {
                "label": "Cash disponible sur le compte >= budget (verifie a l'activation)",
                "ok": None,
            },
        ],
    )


@router.get("/status", response_model=StatusOut)
def status(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> StatusOut:
    run = engine.active_run(db) or _latest_run(db)
    books: list[BookOut] = []
    positions: list[PositionOut] = []
    if run is not None:
        for b in db.execute(select(AutobotBook).where(AutobotBook.run_id == run.id)).scalars():
            pnl = b.equity_usd - run.budget_usd
            books.append(
                BookOut(
                    book=b.book,
                    cash_usd=b.cash_usd,
                    equity_usd=b.equity_usd,
                    pnl_usd=pnl,
                    pnl_pct=pnl / run.budget_usd if run.budget_usd else 0.0,
                    fees_usd=b.fees_usd,
                    day_start_equity_usd=b.day_start_equity_usd,
                )
            )
        positions = [
            PositionOut(
                book=p.book,
                asset=p.asset,
                qty=p.qty,
                avg_cost_usd=p.avg_cost_usd,
                tp_done=p.tp_done,
                opened_at=p.opened_at,
            )
            for p in db.execute(
                select(AutobotPosition).where(AutobotPosition.run_id == run.id)
            ).scalars()
        ]
    limits = AutobotLimits()
    return StatusOut(
        run=_run_out(run) if run else None,
        books=sorted(books, key=lambda b: b.book),
        positions=positions,
        limits=limits.__dict__,
        max_budget_eur=AUTOBOT_MAX_BUDGET_EUR,
        live_gate=_live_gate(db, run, settings),
    )


@router.post("/runs", response_model=RunOut)
def start(body: StartIn, db: Session = Depends(get_db)) -> RunOut:
    try:
        run = engine.start_run(db, body.budget_eur)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _run_out(run)


def _require_run(db: Session) -> AutobotRun:
    run = engine.active_run(db)
    if run is None:
        raise HTTPException(404, "aucun run actif")
    return run


@router.post("/live", response_model=RunOut)
def live_on(
    body: StartIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> RunOut:
    """Interrupteur Live AutoCryptoBot active par le proprietaire (ADR-030) : ordres reels."""
    from app.revolutx import service

    if not service.is_configured(settings):
        raise HTTPException(409, "Revolut X non configure")
    client = service.build_client(settings)
    try:
        run = engine.start_live_run(db, client, body.budget_eur)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        client.close()
    db.commit()
    return _run_out(run)


@router.post("/live/off")
def live_off(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> dict[str, Any]:
    """Interrupteur coupe : ordres ouverts annules, run arrete, positions laissees sur le compte."""
    from app.revolutx import service

    run = engine.active_run(db)
    if run is None or run.mode != "live":
        return {"stopped": False}
    client = service.build_client(settings)
    try:
        engine.stop_live_run(db, client)
    finally:
        client.close()
    db.commit()
    return {"stopped": True, "run": run.id}


@router.post("/pause", response_model=RunOut)
def pause(db: Session = Depends(get_db)) -> RunOut:
    run = _require_run(db)
    engine.set_status(db, run, "paused", "pause demandee par le proprietaire")
    db.commit()
    return _run_out(run)


@router.post("/resume", response_model=RunOut)
def resume(db: Session = Depends(get_db)) -> RunOut:
    run = _require_run(db)
    engine.set_status(db, run, "running", None)
    db.commit()
    return _run_out(run)


@router.post("/stop", response_model=RunOut)
def stop(
    liquidate: bool = False,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RunOut:
    run = _require_run(db)
    if liquidate:
        from app.revolutx import service

        if not service.is_configured(settings):
            raise HTTPException(409, "Revolut X non configure : prix indisponibles")
        client = service.build_client(settings)
        try:
            engine.liquidate(db, client)
        finally:
            client.close()
    else:
        engine.set_status(db, run, "stopped", "arret demande par le proprietaire")
    db.commit()
    return _run_out(run)


@router.post("/cycle")
def cycle(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> dict[str, Any]:
    """Cycle immediat (bouton de la page) : utile au demarrage d'un run."""
    from app.revolutx import service

    if engine.active_run(db) is None:
        raise HTTPException(404, "aucun run actif")
    if not service.is_configured(settings):
        raise HTTPException(409, "Revolut X non configure")
    client = service.build_client(settings)
    try:
        report = engine.run_cycle(db, client, kind="manual")
    finally:
        client.close()
    db.commit()
    return report


@router.get("/decisions")
def decisions(
    limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    run = _latest_run(db)
    if run is None:
        return []
    rows = db.execute(
        select(AutobotDecision)
        .where(AutobotDecision.run_id == run.id)
        .order_by(AutobotDecision.ts.desc())
        .limit(limit)
    ).scalars()
    return [
        {
            "id": d.id,
            "ts": d.ts,
            "kind": d.kind,
            "equity_ia_usd": d.equity_ia_usd,
            "equity_sans_ia_usd": d.equity_sans_ia_usd,
            "n_signals": d.n_signals,
            "skipped": d.skipped,
            "payload": json.loads(d.payload_json or "{}"),
        }
        for d in rows
    ]


@router.get("/orders")
def orders(
    book: str = "ia", limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    run = _latest_run(db)
    if run is None:
        return []
    rows = db.execute(
        select(AutobotOrder)
        .where(AutobotOrder.run_id == run.id, AutobotOrder.book == book)
        .order_by(AutobotOrder.ts.desc())
        .limit(limit)
    ).scalars()
    return [
        {
            "id": o.id,
            "ts": o.ts,
            "mode": o.mode,
            "action": o.action,
            "asset": o.asset,
            "qty": o.qty,
            "price_usd": o.price_usd,
            "amount_usd": o.amount_usd,
            "fee_usd": o.fee_usd,
            "slippage_usd": o.slippage_usd,
            "rule": o.rule,
            "status": o.status,
            "order_type": o.order_type,
            "venue_order_id": o.venue_order_id,
            "error": o.error,
            "realized_pnl_usd": o.realized_pnl_usd,
            "reasons": json.loads(o.inputs_json or "{}").get("reasons", []),
        }
        for o in rows
    ]


@router.get("/equity")
def equity(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    run = _latest_run(db)
    if run is None:
        return []
    rows = db.execute(
        select(
            AutobotDecision.ts, AutobotDecision.equity_ia_usd, AutobotDecision.equity_sans_ia_usd
        )
        .where(AutobotDecision.run_id == run.id)
        .order_by(AutobotDecision.ts)
    ).all()
    return [{"ts": ts, "ia": ia, "sans_ia": sans} for ts, ia, sans in rows]


@router.get("/ai-views")
def ai_views(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    since = datetime.now(UTC) - timedelta(hours=48)
    rows = db.execute(
        select(AutobotAiView).where(AutobotAiView.ts >= since).order_by(AutobotAiView.ts)
    ).scalars()
    latest = {r.asset: r for r in rows}
    return [
        {
            "asset": r.asset,
            "ts": r.ts,
            "conviction": r.conviction,
            "horizon": r.horizon,
            "thesis": r.thesis,
            "facts": json.loads(r.facts_json or "[]"),
        }
        for r in sorted(latest.values(), key=lambda r: -r.conviction)
    ]


@router.post("/ai-views/refresh")
def ai_views_refresh(db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.agents.autobot_outlook import MANUAL_COOLDOWN_H, run_outlook

    last = db.execute(select(AutobotAiView.ts).order_by(AutobotAiView.ts.desc()).limit(1)).scalar()
    if last is not None and datetime.now(UTC) - last < timedelta(hours=MANUAL_COOLDOWN_H):
        raise HTTPException(429, "vues IA recentes : nouvel essai possible dans moins d'une heure")
    report = run_outlook(db, force=True)
    db.commit()
    return report


@router.get("/method")
def method(db: Session = Depends(get_db)) -> dict[str, Any]:
    params, version = engine.autobot_params(db)
    bt = db.execute(
        select(BacktestRun)
        .where(BacktestRun.engine == "autobot")
        .order_by(BacktestRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    return {
        "params": params.model_dump(),
        "params_version": version,
        "limits": AutobotLimits().__dict__,
        "backtest": None
        if bt is None
        else {
            "run_id": bt.run_id,
            "created_at": bt.created_at,
            "metrics": json.loads(bt.metrics_json or "{}"),
        },
    }
