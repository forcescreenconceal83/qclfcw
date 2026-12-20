# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.postmortem import run_postmortem
from app.core.db import get_db
from app.models import Postmortem

router = APIRouter(prefix="/postmortems", tags=["postmortems"])


class PostmortemOut(BaseModel):
    id: int
    week: str
    created_at: datetime
    report_md: str
    hypotheses: list[dict[str, Any]]
    applied: bool


def _out(p: Postmortem) -> PostmortemOut:
    return PostmortemOut(
        id=p.id,
        week=p.week,
        created_at=p.created_at,
        report_md=p.report_md,
        hypotheses=json.loads(p.hypotheses_json or "[]"),
        applied=p.applied,
    )


@router.get("", response_model=list[PostmortemOut])
def list_postmortems(db: Session = Depends(get_db)) -> list[PostmortemOut]:
    return [
        _out(p) for p in db.execute(select(Postmortem).order_by(Postmortem.week.desc())).scalars()
    ]


@router.post("/run", response_model=PostmortemOut)
def run_now(db: Session = Depends(get_db)) -> PostmortemOut:
    p = run_postmortem(db, force=True)
    db.commit()
    return _out(p)


@router.get("/{postmortem_id}", response_model=PostmortemOut)
def get_postmortem(postmortem_id: int, db: Session = Depends(get_db)) -> PostmortemOut:
    p = db.get(Postmortem, postmortem_id)
    if p is None:
        raise HTTPException(404, "post-mortem inconnu")
    return _out(p)
