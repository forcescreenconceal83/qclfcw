# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Etude IA des opportunites speculatives (ADR-023). Le LLM score et argumente, les regles decident.

Entree par candidat : donnees de marche et fondamentales (AssetResearch, part quantitative) et
news des 7 derniers jours triees par niveau de confiance de la source. Sortie validee : potentiel
0-100, confiance, these, catalyseurs, risques. Seuls les catalyseurs dont la source a bien ete
fournie et appartient a un niveau factuel sont conserves ; le niveau est recalcule cote serveur.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.agents.news_sources import match_assets
from app.core.logging import get_logger
from app.models import News
from app.models.revolutx import OpportunityStudy
from app.research.types import FACT_TIERS, TIER_PRIORITY, AssetResearch
from app.strategies.opportunities import AiStudy

log = get_logger(__name__)

NEWS_DAYS = 7
MAX_NEWS = 15
RESTUDY_HOURS = 12
MAX_AGE_HOURS = 36
MAX_CANDIDATES = 12
EXCHANGE_SOURCES = {"binance", "okx", "bybit", "coinbase", "kraken"}
DATA_SOURCES = {"defillama", "coingecko", "dexscreener"}


class Catalyst(BaseModel):
    fact: str
    source: str


class OpportunityView(BaseModel):
    asset: str
    potential: float = Field(ge=0.0, le=100.0)
    confidence: float = Field(ge=0.0, le=1.0)
    thesis: str = ""
    horizon: str = ""
    catalysts: list[Catalyst] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class OpportunityReport(BaseModel):
    assets: list[OpportunityView] = Field(default_factory=list)


SYSTEM = """Tu es analyste de recherche crypto pour un systeme a regles quantitatives. Pour chaque
actif peu connu fourni, estime son potentiel a quelques semaines ou mois (0 = aucun, 100 = tres
fort), ta confiance (0 a 1), une these courte en francais, les catalyseurs et les risques.
Regles strictes :
- un catalyseur est un fait tire UNIQUEMENT des news ou des donnees fournies ; indique la source
  exacte fournie (champ "source" d'une news, ou un nom de "data_sources") ;
- priorite de confiance : annonces d'exchanges > agregateur > donnees on-chain > medias >
  newsletters ; les reseaux sociaux ne sont jamais des faits ;
- n'invente aucun partenariat, listing ou chiffre ; sans fait fourni, le potentiel reste modere ;
- signale les risques (unlocks, dilution, concurrence, liquidite, regulation) ;
- tu ne recommandes jamais d'acheter ou de vendre ni aucun montant."""


def source_tier(source: str, tier: str | None = None) -> str:
    """Niveau de confiance d'une source (colonne `tier` si renseignee, sinon deduction)."""
    if tier in TIER_PRIORITY:
        return str(tier)
    s = source.lower()
    if s in EXCHANGE_SOURCES:
        return "exchange"
    if s == "cryptopanic":
        return "aggregator"
    if s in DATA_SOURCES:
        return "data"
    if s in {"x", "twitter", "telegram", "youtube", "reddit"}:
        return "social"
    return "media"


def _news_for(session: Session, asset: str, name: str, now: datetime) -> list[dict[str, str]]:
    rows = session.execute(
        select(News)
        .where(News.published_at >= now - timedelta(days=NEWS_DAYS), News.published_at <= now)
        .order_by(News.published_at.desc())
    ).scalars()
    items = []
    for n in rows:
        if not match_assets(f"{n.title} {n.summary or ''}", {asset: name}):
            continue
        tier = source_tier(n.source, getattr(n, "tier", None))
        items.append(
            {
                "source": n.source,
                "tier": tier,
                "title": n.title,
                "published_at": n.published_at.isoformat(),
            }
        )
    # lignes deja du plus recent au plus ancien : tri stable par niveau de confiance
    items.sort(key=lambda x: TIER_PRIORITY.get(x["tier"], 9))
    return items[:MAX_NEWS]


def _data_sources(r: AssetResearch | None) -> list[str]:
    if r is None:
        return []
    out = set(s.lower() for s in r.sources)
    if r.tvl_change_30d is not None or r.fees_change_30d is not None or r.unlock_known:
        out.add("defillama")
    if r.market_cap_usd is not None or r.dev_commits_4w is not None:
        out.add("coingecko")
    if r.dex_liquidity_usd is not None:
        out.add("dexscreener")
    return sorted(out & DATA_SOURCES)


def latest_studies(
    session: Session, now: datetime | None = None, max_age_hours: int = MAX_AGE_HOURS
) -> dict[str, OpportunityStudy]:
    now = now or datetime.now(UTC)
    rows = session.execute(
        select(OpportunityStudy)
        .where(
            OpportunityStudy.ts >= now - timedelta(hours=max_age_hours), OpportunityStudy.ts <= now
        )
        .order_by(OpportunityStudy.ts)
    ).scalars()
    return {r.asset: r for r in rows}


def to_ai_study(row: OpportunityStudy) -> AiStudy:
    cats = json.loads(row.catalysts_json or "[]")
    return AiStudy(
        potential=row.potential,
        confidence=row.confidence,
        thesis=row.thesis,
        catalysts=tuple((c["fact"], c["source"], c["tier"]) for c in cats),
        risks=tuple(json.loads(row.risks_json or "[]")),
    )


def study_opportunities(
    session: Session,
    candidates: list[dict[str, Any]],
    llm: LlmClient | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """`candidates` : [{asset, name, research: AssetResearch | None, quant: dict}], deja tries."""
    now = now or datetime.now(UTC)
    cands = candidates[:MAX_CANDIDATES]
    report: dict[str, Any] = {"studied": 0, "candidates": len(cands), "skipped": False}
    if not cands:
        return report
    recent = latest_studies(session, now, max_age_hours=RESTUDY_HOURS)
    if not force and {c["asset"] for c in cands} <= set(recent):
        report["skipped"] = True
        return report
    client = llm or get_llm()
    if not client.available:
        return report
    allowed: dict[str, dict[str, str]] = {}
    items = []
    for c in cands:
        asset = str(c["asset"]).upper()
        research: AssetResearch | None = c.get("research")
        news = _news_for(session, asset, str(c.get("name") or asset), now)
        data_sources = _data_sources(research)
        allowed[asset] = {n["source"].lower(): n["tier"] for n in news}
        allowed[asset].update({d: "data" for d in data_sources})
        items.append(
            {
                "asset": asset,
                "name": c.get("name") or asset,
                "market": {k: v for k, v in asdict(research).items() if k != "extra"}
                if research
                else {},
                "quant": c.get("quant") or {},
                "data_sources": data_sources,
                "news": news,
            }
        )
    try:
        result = client.call_json(
            session,
            "opportunity_study",
            SYSTEM,
            json.dumps({"assets": items}, ensure_ascii=False, default=str),
            OpportunityReport,
            max_tokens=3000,
        )
    except LlmUnavailableError as exc:
        log.info("opportunity_study_skipped", reason=str(exc))
        return report
    except Exception as exc:  # noqa: BLE001
        log.warning("opportunity_study_failed", error=str(exc)[:200])
        return report
    for view in result.assets:
        asset = view.asset.upper()
        if asset not in allowed:
            continue
        kept = []
        for cat in view.catalysts:
            src = cat.source.strip().lower()
            tier = allowed[asset].get(src)
            if tier is not None and tier in FACT_TIERS:
                kept.append({"fact": cat.fact[:300], "source": src, "tier": tier})
        session.add(
            OpportunityStudy(
                asset=asset,
                ts=now,
                potential=view.potential,
                confidence=view.confidence,
                thesis=view.thesis[:2000],
                horizon=view.horizon[:32],
                catalysts_json=json.dumps(kept, ensure_ascii=False),
                risks_json=json.dumps([r[:300] for r in view.risks[:8]], ensure_ascii=False),
            )
        )
        report["studied"] += 1
    session.flush()
    log.info("opportunity_study_done", **report)
    return report
