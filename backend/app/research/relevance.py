# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Pertinence d'un article pour le profil d'interet (ADR-027). Pur : aucune I/O, aucun LLM.

Score = (actifs cites ponderes selon leur role + termes des regles) x niveau de la source x
fraicheur (demi-vie 24 h). Un article sans actif ni terme suivi vaut 0 et sort du resume.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime

from app.agents.news_sources import match_assets

WEIGHT_HELD = 5.0
WEIGHT_WATCHED = 4.0
WEIGHT_UNIVERSE = 3.0
WEIGHT_TERM = 2.0
HALF_LIFE_H = 24.0
TIER_FACTOR = {
    "exchange": 1.5,
    "aggregator": 1.3,
    "data": 1.2,
    "media": 1.0,
    "newsletter": 0.9,
    "social": 0.5,
}


@dataclass(frozen=True)
class ArticleView:
    id: int
    title: str
    summary: str
    source: str
    tier: str | None
    published_at: datetime
    url: str = ""


@dataclass(frozen=True)
class InterestProfile:
    held: dict[str, str]  # ticker -> nom (wallet Revolut X, poche AutoCryptoBot)
    watched: dict[str, str]  # recommandations, candidats d'opportunite, satellite approuves
    universe: dict[str, str]  # majeures suivies
    terms: dict[str, tuple[str, ...]]  # groupe -> termes (interest_terms.all_terms)


@dataclass(frozen=True)
class Relevance:
    score: float
    assets: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def _term_hit(text: str, term: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def score_article(a: ArticleView, p: InterestProfile, now: datetime) -> Relevance:
    text = f"{a.title} {a.summary or ''}"
    lower = text.lower()
    base = 0.0
    reasons: list[str] = []
    assets: list[str] = []
    for label, names, weight in (
        ("detenu", p.held, WEIGHT_HELD),
        ("suivi", p.watched, WEIGHT_WATCHED),
        ("univers", p.universe, WEIGHT_UNIVERSE),
    ):
        hits = sorted(match_assets(text, names) - set(assets))
        if hits:
            base += weight * len(hits)
            assets += hits
            reasons.append(f"{label} : {', '.join(hits)}")
    for group, terms in p.terms.items():
        found = [t for t in terms if _term_hit(lower, t)]
        if found:
            base += WEIGHT_TERM
            reasons.append(f"{group} : {', '.join(found[:3])}")
    if base == 0:
        return Relevance(0.0)
    age_h = max(0.0, (now - a.published_at).total_seconds() / 3600)
    freshness = math.pow(0.5, age_h / HALF_LIFE_H)
    factor = TIER_FACTOR.get(a.tier or "media", 1.0)
    return Relevance(round(base * factor * freshness, 4), assets, reasons)


def rank_articles(
    items: list[ArticleView], p: InterestProfile, now: datetime, limit: int = 60
) -> list[tuple[ArticleView, Relevance]]:
    scored = [(a, score_article(a, p, now)) for a in items]
    kept = [x for x in scored if x[1].score > 0]
    kept.sort(key=lambda x: (-x[1].score, -x[0].published_at.timestamp()))
    return kept[:limit]
