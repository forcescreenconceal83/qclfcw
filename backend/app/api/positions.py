# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import OrderOut, PositionDetailOut, PositionOut, TimelineEvent
from app.core.db import get_db
from app.models import Order, Position

router = APIRouter(prefix="/positions", tags=["positions"])


def _loads(s: str | None) -> dict[str, Any]:
    if not s:
        return {}
    data: dict[str, Any] = json.loads(s)
    return data


def to_out(p: Position) -> PositionOut:
    st = _loads(p.state_json)
    return PositionOut(
        id=p.id,
        engine=p.engine,
        strategy=p.strategy,
        pair=p.pair,
        side=p.side,
        status=p.status,
        opened_at=p.opened_at,
        closed_at=p.closed_at,
        entry_price=p.entry_price,
        exit_price=p.exit_price,
        qty=p.qty,
        notional_usd=p.notional_usd,
        pnl_net=p.pnl_net,
        fees=p.fees,
        funding=p.funding,
        exit_reason=p.exit_reason,
        explanation_text=p.explanation_text,
        exit_explanation_text=p.exit_explanation_text,
        unrealized_pnl=st.get("unrealized"),
        liq_distance=st.get("liq_distance"),
    )


@router.get("", response_model=list[PositionOut])
def list_positions(
    engine: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
    db: Session = Depends(get_db),
) -> list[PositionOut]:
    q = select(Position).order_by(Position.opened_at.desc()).limit(limit)
    if engine:
        q = q.where(Position.engine == engine)
    if status:
        q = q.where(Position.status == status)
    return [to_out(p) for p in db.execute(q).scalars()]


@router.get("/{position_id}", response_model=PositionDetailOut)
def get_position(position_id: int, db: Session = Depends(get_db)) -> PositionDetailOut:
    p = db.get(Position, position_id)
    if p is None:
        raise HTTPException(404, "position inconnue")
    orders = list(
        db.execute(
            select(Order).where(Order.position_id == p.id).order_by(Order.ts.asc())
        ).scalars()
    )
    timeline = [TimelineEvent(ts=p.opened_at, kind="open", label=f"Ouverture {p.pair}")]
    for o in orders:
        timeline.append(
            TimelineEvent(
                ts=o.ts,
                kind="order",
                label=f"{o.side} {o.qty:.6g} {o.pair} @ {o.fill_price or o.price:.6g}",
                details=_loads(o.details_json),
            )
        )
    st = _loads(p.state_json)
    for r in st.get("reductions", []):
        timeline.append(TimelineEvent(ts=r["ts"], kind="reduce", label="Reduction risk", details=r))
    if p.closed_at:
        timeline.append(
            TimelineEvent(
                ts=p.closed_at,
                kind="close",
                label=f"Fermeture ({p.exit_reason or '-'})",
                details={"pnl_net": p.pnl_net},
            )
        )
    timeline.sort(key=lambda e: e.ts.isoformat())
    base = to_out(p)
    return PositionDetailOut(
        **base.model_dump(),
        inputs=_loads(p.inputs_json),
        state=st,
        orders=[
            OrderOut(
                id=o.id,
                engine=o.engine,
                position_id=o.position_id,
                pair=o.pair,
                side=o.side,
                order_type=o.order_type,
                qty=o.qty,
                price=o.price,
                fill_price=o.fill_price,
                fees=o.fees,
                status=o.status,
                ts=o.ts,
                details=_loads(o.details_json),
            )
            for o in orders
        ],
        timeline=timeline,
    )
