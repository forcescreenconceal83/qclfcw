# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Candidate, Position, utcnow
from app.risk.events import emit
from app.satellite.scoring import reasoning_dict

router = APIRouter(prefix="/candidates", tags=["candidates"])


class CandidateOut(BaseModel):
    id: int
    token: str
    name: str
    chain: str
    contract: str
    source: str
    sources: list[str]
    first_seen: datetime
    launched_at: datetime | None
    market: dict[str, Any]
    filters: dict[str, Any] | None
    filters_passed: bool | None
    filters_at: datetime | None
    llm_score: float | None
    llm_reasoning: dict[str, Any] | None
    scored_at: datetime | None
    status: str
    approved_by: str | None
    approved_at: datetime | None
    approval_expires_at: datetime | None
    position_id: int | None


class ApproveIn(BaseModel):
    by: str = "human"


class RejectIn(BaseModel):
    by: str = "human"
    reason: str = ""


def _position_id(db: Session, c: Candidate) -> int | None:
    if c.status not in {"entered", "closed"}:
        return None
    rows = db.execute(
        select(Position.id, Position.state_json).where(Position.engine == "satellite")
    ).all()
    for pid, st in rows:
        if json.loads(st or "{}").get("candidate_id") == c.id:
            return int(pid)
    return None


def to_out(db: Session, c: Candidate) -> CandidateOut:
    market = json.loads(c.market_json or "{}")
    market.pop("security", None)
    return CandidateOut(
        id=c.id,
        token=c.token,
        name=c.name,
        chain=c.chain,
        contract=c.contract,
        source=c.source,
        sources=json.loads(c.sources_json or "[]"),
        first_seen=c.first_seen,
        launched_at=c.launched_at,
        market=market,
        filters=json.loads(c.filters_json) if c.filters_json else None,
        filters_passed=c.filters_passed,
        filters_at=c.filters_at,
        llm_score=c.llm_score,
        llm_reasoning=reasoning_dict(c),
        scored_at=c.scored_at,
        status=c.status,
        approved_by=c.approved_by,
        approved_at=c.approved_at,
        approval_expires_at=c.approval_expires_at,
        position_id=_position_id(db, c),
    )


@router.get("", response_model=list[CandidateOut])
def list_candidates(
    status: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
    db: Session = Depends(get_db),
) -> list[CandidateOut]:
    q = select(Candidate).order_by(Candidate.updated_at.desc()).limit(limit)
    if status:
        q = q.where(Candidate.status == status)
    return [to_out(db, c) for c in db.execute(q).scalars()]


@router.get("/stats")
def stats(db: Session = Depends(get_db)) -> dict[str, dict[str, int]]:
    rows = db.execute(select(Candidate.status, func.count()).group_by(Candidate.status)).all()
    return {"counts": {str(s): int(n) for s, n in rows}}


@router.get("/{candidate_id}", response_model=CandidateOut)
def get_candidate(candidate_id: int, db: Session = Depends(get_db)) -> CandidateOut:
    c = db.get(Candidate, candidate_id)
    if c is None:
        raise HTTPException(404, "candidat inconnu")
    return to_out(db, c)


@router.post("/{candidate_id}/approve", response_model=CandidateOut)
def approve(candidate_id: int, body: ApproveIn, db: Session = Depends(get_db)) -> CandidateOut:
    c = db.get(Candidate, candidate_id)
    if c is None:
        raise HTTPException(404, "candidat inconnu")
    if c.status != "pending_approval":
        raise HTTPException(409, f"statut {c.status} : approbation impossible")
    if c.approval_expires_at and utcnow() >= c.approval_expires_at:
        c.status = "expired"
        db.commit()
        raise HTTPException(409, "fenetre d'approbation expiree (24 h)")
    c.status = "approved"
    c.approved_by = body.by
    c.approved_at = utcnow()
    emit(
        db,
        "candidate_approved",
        "info",
        {"candidate": c.id, "token": c.token, "by": body.by},
        action="enter_next_tick",
        engine="satellite",
    )
    db.commit()
    return to_out(db, c)


@router.post("/{candidate_id}/reject", response_model=CandidateOut)
def reject(candidate_id: int, body: RejectIn, db: Session = Depends(get_db)) -> CandidateOut:
    c = db.get(Candidate, candidate_id)
    if c is None:
        raise HTTPException(404, "candidat inconnu")
    if c.status in {"entered", "closed"}:
        raise HTTPException(409, f"statut {c.status} : rejet impossible")
    c.status = "rejected"
    c.approved_by = body.by
    market = json.loads(c.market_json or "{}")
    market["rejected_reason"] = body.reason
    c.market_json = json.dumps(market)
    db.commit()
    return to_out(db, c)
