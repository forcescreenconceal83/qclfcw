# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Resume IA des news qui nous concernent (ADR-027). Explique, ne decide jamais.

1. Profil d'interet construit sans LLM (wallet, recommandations, candidats, univers, termes).
2. Articles des dernieres 24 h classes par `research.relevance` (60 au plus).
3. Un appel LLM : themes, resume par actif, calendrier, points a surveiller. Chaque fait doit citer
   l'id d'un article fourni, sinon il est retire. Journal `llm_calls`, budget quotidien.
Sans cle ou budget epuise : resume "sans_llm" (articles classes seulement). Aucun effet sur les
regles du conseiller ni d'AutoCryptoBot autre que comme contexte d'un agent (ADR-028).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.models import Candidate, LlmCall, News, NewsDigest, RevolutXSnapshot
from app.research.interest_terms import all_terms
from app.research.relevance import ArticleView, InterestProfile, Relevance, rank_articles

log = get_logger(__name__)

DIGEST_HOURS = 24
MAX_ARTICLES = 60
MIN_AUTO_INTERVAL_H = 5.0
MANUAL_COOLDOWN_H = 1.0
RETENTION_DAYS = 90


class DigestFact(BaseModel):
    text: str
    article_id: int


class DigestTheme(BaseModel):
    title: str
    summary: str
    assets: list[str] = Field(default_factory=list)
    facts: list[DigestFact] = Field(default_factory=list)


class DigestAsset(BaseModel):
    asset: str
    summary: str
    tone: Literal["positive", "neutre", "negative"] = "neutre"
    facts: list[DigestFact] = Field(default_factory=list)


class DigestEvent(BaseModel):
    date: str
    event: str
    assets: list[str] = Field(default_factory=list)
    article_id: int


class NewsDigestOut(BaseModel):
    headline: str
    themes: list[DigestTheme] = Field(default_factory=list)
    by_asset: list[DigestAsset] = Field(default_factory=list)
    calendar: list[DigestEvent] = Field(default_factory=list)
    watch: list[str] = Field(default_factory=list)


SYSTEM = """Tu es l'analyste news d'une plateforme crypto a regles quantitatives. On te donne des
articles recents deja filtres pour leur pertinence (actifs detenus, suivis, termes des regles) et
le contexte du portefeuille. Produis en francais :
- headline : 3 a 5 phrases sur ce qui compte aujourd'hui pour ce portefeuille ;
- themes : 3 a 6 themes, chacun avec un resume et des faits ;
- by_asset : pour chaque actif detenu ou suivi cite dans les articles, un resume et une tonalite ;
- calendar : evenements dates a venir (unlocks, votes, lancements, listings) ;
- watch : points a surveiller, formules comme des questions.
Regles strictes :
- chaque fait et chaque evenement cite l'id exact de l'article fourni dont il est tire ;
- n'affirme rien qui ne soit pas dans un article fourni ; ne donne aucun chiffre invente ;
- les sources de niveau "social" ne fournissent que du sentiment, jamais un fait ;
- tu ne recommandes jamais d'acheter ni de vendre, et tu ne donnes aucun montant."""


def build_profile(session: Session, settings: Settings) -> InterestProfile:
    """Actifs detenus et suivis tires du dernier calcul Revolut X, univers, termes (sans LLM)."""
    from app.engines.registry import load_universe

    snap = session.execute(
        select(RevolutXSnapshot)
        .where(RevolutXSnapshot.payload_json != "{}")
        .order_by(RevolutXSnapshot.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    payload: dict[str, Any] = json.loads(snap.payload_json) if snap else {}
    names: dict[str, str] = payload.get("asset_names") or {}
    held = {str(w["asset"]): names.get(str(w["asset"]), "") for w in payload.get("wallet") or []}
    watched: dict[str, str] = {}
    for r in payload.get("recommendations") or []:
        watched[str(r["asset"])] = names.get(str(r["asset"]), "")
    for c in (payload.get("opportunities") or {}).get("candidates") or []:
        watched[str(c["asset"])] = str(c.get("name") or names.get(str(c["asset"]), ""))
    for token in session.execute(
        select(Candidate.token).where(Candidate.status.in_(("approved", "entered")))
    ).scalars():
        watched[str(token).upper()] = ""
    universe = {str(u["base"]): names.get(str(u["base"]), "") for u in load_universe(settings)}
    for a in held:
        watched.pop(a, None)
        universe.pop(a, None)
    for a in watched:
        universe.pop(a, None)
    return InterestProfile(
        held=held, watched=watched, universe=universe, terms=all_terms(settings.news_extra_keywords)
    )


def article_view(n: News) -> ArticleView:
    return ArticleView(
        id=n.id,
        title=n.title,
        summary=n.summary or "",
        source=n.source,
        tier=n.tier,
        published_at=n.published_at,
        url=n.url,
    )


def ranked_news(
    session: Session, profile: InterestProfile, now: datetime, hours: int = DIGEST_HOURS
) -> list[tuple[ArticleView, Relevance]]:
    rows = session.execute(
        select(News).where(News.published_at >= now - timedelta(hours=hours))
    ).scalars()
    return rank_articles([article_view(n) for n in rows], profile, now, limit=MAX_ARTICLES)


def sanitize(out: NewsDigestOut, allowed_ids: set[int]) -> NewsDigestOut:
    """Retire tout fait ou evenement qui ne cite pas un article fourni."""
    themes = [
        t.model_copy(update={"facts": [f for f in t.facts if f.article_id in allowed_ids]})
        for t in out.themes
    ]
    assets = [
        a.model_copy(update={"facts": [f for f in a.facts if f.article_id in allowed_ids]})
        for a in out.by_asset
    ]
    calendar = [e for e in out.calendar if e.article_id in allowed_ids]
    return out.model_copy(update={"themes": themes, "by_asset": assets, "calendar": calendar})


def latest_digest(session: Session) -> NewsDigest | None:
    return session.execute(
        select(NewsDigest).order_by(NewsDigest.ts.desc()).limit(1)
    ).scalar_one_or_none()


def run_digest(
    session: Session,
    llm: LlmClient | None = None,
    now: datetime | None = None,
    *,
    trigger: str = "auto",
    force: bool = False,
    settings: Settings | None = None,
) -> NewsDigest | None:
    s = settings or get_settings()
    now = now or datetime.now(UTC)
    last = latest_digest(session)
    if not force and last is not None and now - last.ts < timedelta(hours=MIN_AUTO_INTERVAL_H):
        return None
    profile = build_profile(session, s)
    ranked = ranked_news(session, profile, now)
    if not ranked:
        log.info("news_digest_empty")
        return None
    ids = [a.id for a, _r in ranked]
    digest = NewsDigest(
        ts=now,
        mode="sans_llm",
        trigger=trigger,
        n_articles=len(ids),
        article_ids_json=json.dumps(ids),
    )
    client = llm or get_llm()
    if client.available:
        user = {
            "portefeuille": {
                "detenus": sorted(profile.held),
                "suivis": sorted(profile.watched),
            },
            "articles": [
                {
                    "id": a.id,
                    "source": a.source,
                    "niveau": a.tier or "media",
                    "date": a.published_at.isoformat(),
                    "titre": a.title,
                    "resume": (a.summary or "")[:400],
                    "actifs": r.assets,
                }
                for a, r in ranked
            ],
        }
        try:
            out = client.call_json(
                session,
                "news_digest",
                SYSTEM,
                json.dumps(user, ensure_ascii=False),
                NewsDigestOut,
                max_tokens=3500,
            )
            clean = sanitize(out, set(ids))
            digest.mode = "llm"
            digest.model = client.model
            digest.output_json = clean.model_dump_json()
            call = session.execute(
                select(LlmCall.id)
                .where(LlmCall.agent == "news_digest")
                .order_by(LlmCall.id.desc())
                .limit(1)
            ).scalar_one_or_none()
            digest.llm_call_id = call
        except LlmUnavailableError as exc:
            log.info("news_digest_degraded", reason=str(exc))
        except Exception as exc:  # noqa: BLE001
            log.warning("news_digest_failed", error=str(exc)[:200])
    session.add(digest)
    _prune(session, now)
    session.flush()
    log.info("news_digest_done", mode=digest.mode, articles=digest.n_articles, trigger=trigger)
    return digest


def _prune(session: Session, now: datetime) -> None:
    cutoff = now - timedelta(days=RETENTION_DAYS)
    for row in session.execute(select(NewsDigest).where(NewsDigest.ts < cutoff)).scalars():
        session.delete(row)


def digest_notification(d: NewsDigest) -> Notification:
    data = json.loads(d.output_json or "{}")
    if d.mode != "llm" or not data:
        return Notification(
            category="resume",
            severity="info",
            title="News du matin",
            body=f"{d.n_articles} articles pertinents (resume IA indisponible : cle ou budget).",
            url=page_url("/news?onglet=articles"),
        )
    themes = data.get("themes") or []
    return Notification(
        category="resume",
        severity="info",
        title="Resume IA des news du matin",
        body=str(data.get("headline") or "")
        + "\nGenere par IA a partir des sources citees. Information, pas un conseil.",
        fields={str(t.get("title")): str(t.get("summary")) for t in themes[:3]},
        url=page_url("/news"),
    )


def morning_digest(session: Session, now: datetime | None = None) -> NewsDigest | None:
    """Resume du matin : toujours recalcule, puis envoye sur Discord."""
    d = run_digest(session, now=now, trigger="matin", force=True)
    if d is not None:
        publish(digest_notification(d))
    return d
