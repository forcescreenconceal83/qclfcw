# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AI Arena, AI-Engine (lot 10.9) : derniere revue, hypotheses, lecons, cout et apport mesure.

Routes sous /arena/ai-engine, dans un routeur a part de `api/arena.py`. Lecture seule, sauf la
relance manuelle (verrou : 409 si un passage ou un run nocturne tourne deja).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import arena_engine as engine
from app.agents.base import get_llm, spent_today
from app.arena.ai_queue import KIND_ANOMALY, KIND_EXPLANATION, KIND_PROPOSAL, SUBJECT_HYPOTHESIS
from app.core.config import get_settings
from app.core.db import get_db
from app.models import (
    ArenaAiReview,
    ArenaGeneration,
    ArenaGenome,
    ArenaHypothesis,
    ArenaResult,
    LlmCall,
)

router = APIRouter(prefix="/arena", tags=["arena"])


class LlmStatusOut(BaseModel):
    available: bool  # cle presente : sinon mode degrade (gabarit, aucune proposition)
    provider: str
    model: str
    budget_daily_usd: float
    spent_today_all_agents_usd: float


class AnomalyItemOut(BaseModel):
    kind: str  # family_dominance | lineage_exhaustion | witness_drift | model_no_contribution
    subject: str
    text: str


class ReviewOut(BaseModel):
    id: int
    ts: datetime
    generation_id: int | None
    run_date: str | None
    source: str  # llm | template
    degraded_reason: str | None
    model: str | None
    explanation: str
    llm_call_id: int | None
    cost_usd: float | None
    anomalies: list[AnomalyItemOut]
    report: dict[str, Any]


class ProposedGenomeOut(BaseModel):
    index: int
    genome_hash: str | None
    state: str  # queued | in_arena | rejected
    summary_fr: str
    reasons: list[str]
    genome_id: int | None
    genome_status: str | None  # alive | killed | retired
    verdict: str | None  # dernier verdict du genome
    score: float | None
    generation_id: int | None  # generation ou il est entre


class HypothesisOut(BaseModel):
    id: int
    created_at: datetime
    statement: str
    rationale: str
    status: str  # open | confirmed | refuted | rejected | withdrawn
    generation_id: int | None  # generation lue pour proposer
    lesson: str | None
    lesson_source: str | None  # auto | llm
    closed_at: datetime | None
    llm_call_id: int | None
    descendants: int
    best: dict[str, Any] | None
    genomes: list[ProposedGenomeOut]


class HypothesesPageOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[HypothesisOut]


class LessonItemOut(BaseModel):
    hypothesis_id: int
    status: str
    statement: str
    lesson: str
    closed_at: datetime | None


class CostOut(BaseModel):
    total_usd: float
    today_usd: float
    calls: int
    calls_today: int


class GroupStatsOut(BaseModel):
    n: int
    fine: int
    promote: int
    mutate: int
    kill: int
    promote_rate: float | None
    mutate_rate: float | None
    survival_rate: float | None
    fine_survival_rate: float | None
    mean_score: float | None


class GenerationContributionOut(BaseModel):
    generation_id: int
    run_date: str | None
    groups: dict[str, GroupStatsOut]  # ai_engine, mutation, crossover, seed


class ContributionOut(BaseModel):
    generations: list[GenerationContributionOut]
    totals: dict[str, GroupStatsOut]


class AiEngineOut(BaseModel):
    llm: LlmStatusOut
    running: bool
    max_hypotheses: int
    last_review: ReviewOut | None
    status_counts: dict[str, int]
    queue_pending: int
    hypotheses: list[HypothesisOut]  # 20 plus recentes
    lessons: list[LessonItemOut]
    cost: CostOut
    contribution: ContributionOut


class AiEngineRunOut(BaseModel):
    started: bool
    generation_id: int


def _loads(raw: str | None) -> Any:
    try:
        return json.loads(raw or "null")
    except ValueError:
        return None


def _dict(raw: str | None) -> dict[str, Any]:
    data = _loads(raw)
    return data if isinstance(data, dict) else {}


def _review_out(db: Session, review: ArenaAiReview) -> ReviewOut:
    payload = _dict(review.payload_json)
    gen = db.get(ArenaGeneration, review.generation_id) if review.generation_id else None
    cost = None
    if review.llm_call_id is not None:
        call = db.get(LlmCall, review.llm_call_id)
        cost = float(call.cost_usd) if call is not None else None
    anomalies = []
    for a in db.execute(
        select(ArenaAiReview)
        .where(
            ArenaAiReview.kind == KIND_ANOMALY,
            ArenaAiReview.subject_type == "review",
            ArenaAiReview.subject_id == review.id,
        )
        .order_by(ArenaAiReview.id)
    ).scalars():
        p = _dict(a.payload_json)
        anomalies.append(
            AnomalyItemOut(
                kind=str(p.get("kind") or "other"),
                subject=str(p.get("subject") or ""),
                text=a.content,
            )
        )
    report = payload.get("report")
    return ReviewOut(
        id=review.id,
        ts=review.ts,
        generation_id=review.generation_id,
        run_date=gen.run_date if gen is not None else None,
        source=str(payload.get("source") or "template"),
        degraded_reason=payload.get("degraded_reason"),
        model=payload.get("model"),
        explanation=review.content,
        llm_call_id=review.llm_call_id,
        cost_usd=cost,
        anomalies=anomalies,
        report=report if isinstance(report, dict) else {},
    )


def _hypotheses_out(db: Session, rows: list[ArenaHypothesis]) -> list[HypothesisOut]:
    ids = [h.id for h in rows]
    props: dict[int, list[ArenaAiReview]] = {i: [] for i in ids}
    if ids:
        for r in db.execute(
            select(ArenaAiReview)
            .where(
                ArenaAiReview.kind == KIND_PROPOSAL,
                ArenaAiReview.subject_type == SUBJECT_HYPOTHESIS,
                ArenaAiReview.subject_id.in_(ids),
            )
            .order_by(ArenaAiReview.id)
        ).scalars():
            if r.subject_id is not None:
                props.setdefault(r.subject_id, []).append(r)
    genome_ids = {
        int(gid)
        for rs in props.values()
        for r in rs
        if isinstance(gid := _dict(r.payload_json).get("genome_id"), int)
    }
    genomes: dict[int, ArenaGenome] = {}
    if genome_ids:
        q = select(ArenaGenome).where(ArenaGenome.id.in_(genome_ids))
        genomes = {g.id: g for g in db.execute(q).scalars()}
    latest: dict[int, ArenaResult] = {}
    if genome_ids:
        for row in db.execute(
            select(ArenaResult)
            .where(ArenaResult.genome_id.in_(genome_ids))
            .order_by(ArenaResult.generation_id)
        ).scalars():
            latest[row.genome_id] = row
    out: list[HypothesisOut] = []
    for h in rows:
        result = _dict(h.result_json)
        items: list[ProposedGenomeOut] = []
        for r in props.get(h.id, []):
            p = _dict(r.payload_json)
            gid = p.get("genome_id") if isinstance(p.get("genome_id"), int) else None
            g = genomes.get(gid) if gid is not None else None
            res = latest.get(gid) if gid is not None else None
            state = "queued" if r.accepted is None else ("in_arena" if r.accepted else "rejected")
            reasons = p.get("reasons")
            ghash = p.get("genome_hash")
            consumed = p.get("consumed_generation_id")
            items.append(
                ProposedGenomeOut(
                    index=int(p.get("index") or 0),
                    genome_hash=ghash if isinstance(ghash, str) else None,
                    state=state,
                    summary_fr=r.content,
                    reasons=[str(x) for x in reasons] if isinstance(reasons, list) else [],
                    genome_id=gid,
                    genome_status=g.status if g is not None else None,
                    verdict=res.verdict if res is not None else None,
                    score=res.score if res is not None else None,
                    generation_id=consumed if isinstance(consumed, int) else None,
                )
            )
        best = result.get("best")
        out.append(
            HypothesisOut(
                id=h.id,
                created_at=h.created_at,
                statement=h.statement,
                rationale=h.rationale,
                status=h.status,
                generation_id=h.generation_id,
                lesson=h.lesson,
                lesson_source=result.get("lesson_source"),
                closed_at=h.closed_at,
                llm_call_id=h.llm_call_id,
                descendants=int(result.get("descendants") or 0),
                best=best if isinstance(best, dict) else None,
                genomes=items,
            )
        )
    return out


def _nightly_running() -> bool:
    try:
        from app.arena import nightly
    except ImportError:
        return False
    return nightly.is_running()


@router.get("/ai-engine", response_model=AiEngineOut)
def ai_engine(db: Session = Depends(get_db)) -> AiEngineOut:
    settings = get_settings()
    llm = get_llm()
    review = db.execute(
        select(ArenaAiReview)
        .where(ArenaAiReview.kind == KIND_EXPLANATION)
        .order_by(ArenaAiReview.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    counts = {
        str(s): int(n)
        for s, n in db.execute(
            select(ArenaHypothesis.status, func.count()).group_by(ArenaHypothesis.status)
        ).all()
    }
    pending = int(
        db.execute(
            select(func.count()).where(
                ArenaAiReview.kind == KIND_PROPOSAL, ArenaAiReview.accepted.is_(None)
            )
        ).scalar_one()
    )
    recent = list(
        db.execute(select(ArenaHypothesis).order_by(ArenaHypothesis.id.desc()).limit(20)).scalars()
    )
    learned = db.execute(
        select(ArenaHypothesis)
        .where(
            ArenaHypothesis.status.in_(engine.CLOSED_STATUSES), ArenaHypothesis.lesson.is_not(None)
        )
        .order_by(ArenaHypothesis.closed_at.desc(), ArenaHypothesis.id.desc())
        .limit(20)
    ).scalars()
    return AiEngineOut(
        llm=LlmStatusOut(
            available=llm.available,
            provider=llm.provider,
            model=llm.model,
            budget_daily_usd=float(llm.budget),
            spent_today_all_agents_usd=spent_today(db),
        ),
        running=engine.is_running(),
        max_hypotheses=int(settings.arena_engine_max_hypotheses),
        last_review=_review_out(db, review) if review is not None else None,
        status_counts=counts,
        queue_pending=pending,
        hypotheses=_hypotheses_out(db, recent),
        lessons=[
            LessonItemOut(
                hypothesis_id=h.id,
                status=h.status,
                statement=h.statement,
                lesson=h.lesson or "",
                closed_at=h.closed_at,
            )
            for h in learned
        ],
        cost=CostOut.model_validate(engine.llm_costs(db)),
        contribution=ContributionOut.model_validate(engine.ai_contribution(db)),
    )


@router.get("/ai-engine/hypotheses", response_model=HypothesesPageOut)
def ai_engine_hypotheses(
    db: Session = Depends(get_db),
    status: str | None = Query(None, pattern="^(open|confirmed|refuted|rejected|withdrawn)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> HypothesesPageOut:
    """Memoire de l'AI-Engine, de la plus recente a la plus ancienne."""
    base = select(ArenaHypothesis)
    if status is not None:
        base = base.where(ArenaHypothesis.status == status)
    total = int(db.execute(select(func.count()).select_from(base.subquery())).scalar_one())
    rows = list(
        db.execute(base.order_by(ArenaHypothesis.id.desc()).limit(limit).offset(offset)).scalars()
    )
    return HypothesesPageOut(
        total=total, limit=limit, offset=offset, items=_hypotheses_out(db, rows)
    )


@router.post("/ai-engine/run", response_model=AiEngineRunOut, status_code=202)
def run_ai_engine(db: Session = Depends(get_db)) -> AiEngineRunOut:
    """Relance l'AI-Engine sur la derniere generation terminee, en arriere-plan. Ses propositions
    encore en file pour cette generation sont remplacees si le LLM en produit de nouvelles."""
    if _nightly_running():
        raise HTTPException(409, "un run nocturne de l'arene est en cours")
    gen = engine.latest_done_generation(db)
    if gen is None:
        raise HTTPException(409, "aucune generation terminee a analyser")
    if engine.start_in_background(gen.id) is None:
        raise HTTPException(409, "l'AI-Engine tourne deja")
    return AiEngineRunOut(started=True, generation_id=gen.id)
