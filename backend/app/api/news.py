# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Page News (ADR-027) : resume IA, articles classes par pertinence, historique. Lecture seule."""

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
from app.models import News, NewsDigest
from app.research.interest_terms import all_terms

router = APIRouter(prefix="/news", tags=["news"])


class ArticleOut(BaseModel):
    id: int
    title: str
    summary: str
    url: str
    source: str
    tier: str | None
    published_at: datetime
    score: float
    assets: list[str]
    reasons: list[str]


class DigestHeadOut(BaseModel):
    id: int
    ts: datetime
    mode: str
    model: str
    trigger: str
    n_articles: int


class DigestOut(DigestHeadOut):
    headline: str | None
    themes: list[dict[str, Any]]
    by_asset: list[dict[str, Any]]
    calendar: list[dict[str, Any]]
    watch: list[str]


class LatestOut(BaseModel):
    digest: DigestOut | None
    articles: list[ArticleOut]


def _head(d: NewsDigest) -> DigestHeadOut:
    return DigestHeadOut(
        id=d.id, ts=d.ts, mode=d.mode, model=d.model, trigger=d.trigger, n_articles=d.n_articles
    )


def _digest_out(d: NewsDigest) -> DigestOut:
    data = json.loads(d.output_json or "{}")
    return DigestOut(
        **_head(d).model_dump(),
        headline=data.get("headline"),
        themes=data.get("themes") or [],
        by_asset=data.get("by_asset") or [],
        calendar=data.get("calendar") or [],
        watch=data.get("watch") or [],
    )


def _articles(
    session: Session, rows: list[News], settings: Settings, now: datetime
) -> list[ArticleOut]:
    from app.agents.news_digest import article_view, build_profile
    from app.research.relevance import score_article

    profile = build_profile(session, settings)
    out = []
    for n in rows:
        r = score_article(article_view(n), profile, now)
        out.append(
            ArticleOut(
                id=n.id,
                title=n.title,
                summary=n.summary or "",
                url=n.url,
                source=n.source,
                tier=n.tier,
                published_at=n.published_at,
                score=r.score,
                assets=r.assets,
                reasons=r.reasons,
            )
        )
    return out


def _with_digest(session: Session, d: NewsDigest | None, settings: Settings) -> LatestOut:
    if d is None:
        return LatestOut(digest=None, articles=[])
    ids = json.loads(d.article_ids_json or "[]")
    rows = list(session.execute(select(News).where(News.id.in_(ids))).scalars())
    order = {i: k for k, i in enumerate(ids)}
    rows.sort(key=lambda n: order.get(n.id, 0))
    return LatestOut(digest=_digest_out(d), articles=_articles(session, rows, settings, d.ts))


@router.get("/digest/latest", response_model=LatestOut)
def digest_latest(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> LatestOut:
    from app.agents.news_digest import latest_digest

    return _with_digest(db, latest_digest(db), settings)


@router.get("/digests", response_model=list[DigestHeadOut])
def digests(
    limit: int = Query(30, ge=1, le=200), db: Session = Depends(get_db)
) -> list[DigestHeadOut]:
    rows = db.execute(select(NewsDigest).order_by(NewsDigest.ts.desc()).limit(limit)).scalars()
    return [_head(d) for d in rows]


@router.get("/digests/{digest_id}", response_model=LatestOut)
def digest_by_id(
    digest_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> LatestOut:
    d = db.get(NewsDigest, digest_id)
    if d is None:
        raise HTTPException(404, "resume inconnu")
    return _with_digest(db, d, settings)


@router.post("/digest/refresh", response_model=LatestOut)
def digest_refresh(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> LatestOut:
    """Regenere le resume a la demande : un appel par heure au plus (budget LLM)."""
    from app.agents.news_digest import MANUAL_COOLDOWN_H, latest_digest, run_digest

    last = latest_digest(db)
    now = datetime.now(UTC)
    if last is not None and now - last.ts < timedelta(hours=MANUAL_COOLDOWN_H):
        wait = int((timedelta(hours=MANUAL_COOLDOWN_H) - (now - last.ts)).total_seconds() // 60)
        raise HTTPException(429, f"resume recent : nouvel essai possible dans {wait + 1} min")
    d = run_digest(db, now=now, trigger="manuel", force=True, settings=settings)
    db.commit()
    if d is None:
        raise HTTPException(409, "aucun article pertinent sur les dernieres 24 h")
    return _with_digest(db, d, settings)


@router.get("", response_model=list[ArticleOut])
def articles(
    hours: int = Query(72, ge=1, le=24 * 30),
    asset: str | None = None,
    tier: str | None = None,
    q: str | None = None,
    relevant: bool = False,
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[ArticleOut]:
    now = datetime.now(UTC)
    stmt = select(News).where(News.published_at >= now - timedelta(hours=hours))
    if tier:
        stmt = stmt.where(News.tier == tier)
    if q:
        stmt = stmt.where(News.title.ilike(f"%{q}%"))
    rows = list(db.execute(stmt.order_by(News.published_at.desc()).limit(2000)).scalars())
    out = _articles(db, rows, settings, now)
    if asset:
        out = [a for a in out if asset.upper() in a.assets]
    if relevant:
        out = [a for a in out if a.score > 0]
        out.sort(key=lambda a: -a.score)
    return out[:limit]


@router.get("/terms")
def terms(settings: Settings = Depends(get_settings)) -> dict[str, list[str]]:
    return {k: list(v) for k, v in all_terms(settings.news_extra_keywords).items()}
