# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import OrderOut
from app.core.db import get_db
from app.models import LlmCall, Order

router = APIRouter(prefix="/journal", tags=["journal"])


class LlmCallOut(BaseModel):
    id: int
    agent: str
    ts: datetime
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    ok: bool
    error: str | None
    response_preview: str


@router.get("/orders", response_model=list[OrderOut])
def list_orders(
    engine: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    q = select(Order).order_by(Order.ts.desc()).limit(limit)
    if engine:
        q = q.where(Order.engine == engine)
    return [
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
            details=json.loads(o.details_json or "{}"),
        )
        for o in db.execute(q).scalars()
    ]


@router.get("/llm-calls", response_model=list[LlmCallOut])
def list_llm_calls(
    agent: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
    db: Session = Depends(get_db),
) -> list[LlmCallOut]:
    q = select(LlmCall).order_by(LlmCall.ts.desc()).limit(limit)
    if agent:
        q = q.where(LlmCall.agent == agent)
    return [
        LlmCallOut(
            id=c.id,
            agent=c.agent,
            ts=c.ts,
            model=c.model,
            input_tokens=c.input_tokens,
            output_tokens=c.output_tokens,
            cost_usd=c.cost_usd,
            ok=c.ok,
            error=c.error,
            response_preview=(c.response_json or "")[:400],
        )
        for c in db.execute(q).scalars()
    ]
