# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Agent news du conseiller Revolut X (ADR-022). Score et explique, ne decide jamais.

- `score_assets` : un appel LLM toutes les 6 h au plus pour les actifs ayant des news recentes,
  sortie JSON validee, journalisee dans `llm_calls`, stockee dans `asset_sentiment`. Le
  conseiller n'utilise ce score que pour etre plus prudent (`sentiment_mode = risk_only`).
- `explain_recommendation` : analyse lisible d'un conseil ; ne renvoie aucun montant.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.agents.news_sources import match_assets
from app.core.logging import get_logger
from app.models import News
from app.models.revolutx import AssetSentiment

log = get_logger(__name__)

NEWS_HOURS = 48
RESCORE_HOURS = 6
MAX_AGE_HOURS = 24
MAX_NEWS_PER_ASSET = 12


class AssetNewsScore(BaseModel):
    asset: str
    score: float = Field(ge=-1.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    facts: list[str] = Field(default_factory=list)
    rationale: str = ""


class AssetNewsReport(BaseModel):
    assets: list[AssetNewsScore] = Field(default_factory=list)


class RecommendationAnalysis(BaseModel):
    summary: str
    risks: list[str] = Field(default_factory=list)
    news_considered: list[str] = Field(default_factory=list)
    coherence: Literal["coherent", "prudence", "contradiction"]
    why: str = ""


SCORE_SYSTEM = """Tu analyses des titres de news crypto pour un systeme de trading quantitatif.
Pour chaque actif fourni, donne un score de sentiment entre -1 (tres negatif pour le prix a court
terme) et +1 (tres positif), 0 si les news sont neutres ou sans lien reel avec l'actif, une
confiance entre 0 et 1, les faits precis tires des titres fournis et une justification courte en
francais. N'invente aucun fait absent des titres. Ne note que les actifs fournis. Tu ne
recommandes jamais d'acheter ou de vendre."""

EXPLAIN_SYSTEM = """Tu es l'analyste d'un conseiller crypto a regles quantitatives. On te donne une
recommandation deja calculee par des regles (montant, regle, signaux) et les titres de news
recents sur l'actif. Explique en francais, en 3 phrases maximum, ce que dit la recommandation,
liste les risques, cite les news prises en compte (titres exacts fournis uniquement) et indique si
les news sont coherentes avec la recommandation, appellent a la prudence ou la contredisent. Tu ne
proposes jamais d'autre montant ni d'autre action : la decision appartient aux regles et a
l'humain."""


def _news_by_asset(
    session: Session, names: dict[str, str], now: datetime, hours: int = NEWS_HOURS
) -> dict[str, list[News]]:
    since = now - timedelta(hours=hours)
    rows = session.execute(
        select(News)
        .where(News.published_at >= since, News.published_at <= now)
        .order_by(News.published_at.desc())
    ).scalars()
    out: dict[str, list[News]] = {}
    for n in rows:
        for asset in match_assets(f"{n.title} {n.summary or ''}", names):
            bucket = out.setdefault(asset, [])
            if len(bucket) < MAX_NEWS_PER_ASSET:
                bucket.append(n)
    return out


def latest_sentiments(
    session: Session, now: datetime | None = None, max_age_hours: int = MAX_AGE_HOURS
) -> dict[str, AssetSentiment]:
    now = now or datetime.now(UTC)
    rows = session.execute(
        select(AssetSentiment)
        .where(AssetSentiment.ts >= now - timedelta(hours=max_age_hours), AssetSentiment.ts <= now)
        .order_by(AssetSentiment.ts)
    ).scalars()
    return {r.asset: r for r in rows}


def score_assets(
    session: Session,
    names: dict[str, str],
    llm: LlmClient | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    news = _news_by_asset(session, names, now)
    report: dict[str, Any] = {"scored": 0, "assets_with_news": len(news), "skipped": False}
    if not news:
        return report
    recent = latest_sentiments(session, now, max_age_hours=RESCORE_HOURS)
    if not force and set(news) <= set(recent):
        report["skipped"] = True
        return report
    client = llm or get_llm()
    if not client.available:
        return report
    payload = {
        "assets": [
            {
                "asset": a,
                "name": names.get(a, a),
                "news": [
                    {
                        "source": n.source,
                        "title": n.title,
                        "published_at": n.published_at.isoformat(),
                    }
                    for n in items
                ],
            }
            for a, items in sorted(news.items())
        ]
    }
    try:
        result = client.call_json(
            session,
            "revolutx_news",
            SCORE_SYSTEM,
            json.dumps(payload, ensure_ascii=False),
            AssetNewsReport,
            max_tokens=2500,
        )
    except LlmUnavailableError as exc:
        log.info("revolutx_news_skipped", reason=str(exc))
        return report
    except Exception as exc:  # noqa: BLE001
        log.warning("revolutx_news_failed", error=str(exc)[:200])
        return report
    for s in result.assets:
        asset = s.asset.upper()
        if asset not in news:
            continue
        session.add(
            AssetSentiment(
                asset=asset,
                ts=now,
                score=s.score,
                confidence=s.confidence,
                n_news=len(news[asset]),
                rationale=s.rationale[:2000],
                facts_json=json.dumps(s.facts[:10], ensure_ascii=False),
            )
        )
        report["scored"] += 1
    session.flush()
    log.info("revolutx_news_scored", **report)
    return report


def explain_recommendation(
    session: Session,
    rec: dict[str, Any],
    names: dict[str, str],
    llm: LlmClient | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Analyse LLM d'un conseil. Leve LlmUnavailableError sans cle ou budget."""
    now = now or datetime.now(UTC)
    asset = str(rec["asset"])
    news = _news_by_asset(session, {asset: names.get(asset, asset)}, now).get(asset, [])
    payload = {
        "recommendation": {
            k: rec.get(k)
            for k in ("action", "asset", "amount_usd", "rule", "headline", "reasons", "inputs")
        },
        "news": [
            {"title": n.title, "source": n.source, "published_at": n.published_at.isoformat()}
            for n in news
        ],
    }
    client = llm or get_llm()
    out = client.call_json(
        session,
        "revolutx_explain",
        EXPLAIN_SYSTEM,
        json.dumps(payload, ensure_ascii=False, default=str),
        RecommendationAnalysis,
        max_tokens=1200,
    )
    known = {n.title for n in news}
    data = out.model_dump()
    # seules les news reellement fournies peuvent etre citees
    data["news_considered"] = [t for t in out.news_considered if t in known]
    data["model"] = client.model
    data["n_news"] = len(news)
    return data
