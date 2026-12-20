# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Conviction IA pour AutoCryptoBot (ADR-028). Propose ou aller, jamais un ordre ni un montant.

Pour chaque actif de l'univers du bot : conviction 0-100, horizon, these et faits cites, a partir
du dernier calcul Revolut X (signaux de tendance), des opportunites etudiees, du sentiment news et
du resume IA des news (ADR-027). Sortie JSON validee, journalisee dans `llm_calls`, stockee dans
`autobot_ai_views`. Le moteur lit ces vues en base : le LLM n'est jamais appele dans la boucle.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.core.logging import get_logger
from app.models import AutobotAiView, AutobotPosition, LlmCall

log = get_logger(__name__)

REFRESH_HOURS = 4.0
MANUAL_COOLDOWN_H = 1.0


class OutlookFact(BaseModel):
    text: str
    source: str = ""


class AssetOutlook(BaseModel):
    asset: str
    conviction: float = Field(ge=0.0, le=100.0)
    horizon: Literal["jours", "semaines"] = "jours"
    thesis: str = ""
    facts: list[OutlookFact] = Field(default_factory=list)


class OutlookReport(BaseModel):
    views: list[AssetOutlook] = Field(default_factory=list)


SYSTEM = """Tu es l'analyste d'un bot de trading crypto a regles quantitatives. On te donne, pour
chaque actif, ses signaux de tendance, son score d'opportunite, son sentiment news et le resume IA
des news du jour. Donne pour chaque actif fourni une conviction entre 0 et 100 sur son potentiel
a court terme (50 = neutre, au-dessus = potentiel haussier, en dessous = a eviter), un horizon
(jours ou semaines), une these courte en francais et les faits sur lesquels tu t'appuies avec leur
source. Regles strictes :
- n'utilise que les donnees fournies ; n'invente aucun fait, chiffre ou partenariat ;
- les reseaux sociaux ne sont jamais des faits ;
- tu n'indiques jamais d'acheter ou de vendre ni aucun montant : tu donnes une conviction."""


def outlook_universe(session: Session, payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Contexte par actif : majeures cotees, candidats filtres OK, positions du bot."""
    from app.core.config import get_settings
    from app.engines.registry import load_universe

    majors = {str(u["base"]) for u in load_universe(get_settings())}
    market = {str(m["asset"]): m for m in payload.get("market") or []}
    ctx: dict[str, dict[str, Any]] = {}
    for a in majors & set(market):
        m = market[a]
        ctx[a] = {
            "type": "majeure",
            "score_tendance": m.get("score"),
            "avis_regles": m.get("stance"),
            "signaux": m.get("components"),
            "variation_1j": m.get("change_1d"),
        }
    for c in (payload.get("opportunities") or {}).get("candidates") or []:
        if not c.get("filters_passed"):
            continue
        ctx[str(c["asset"])] = {
            "type": "opportunite",
            "nom": c.get("name"),
            "potentiel": c.get("total_score"),
            "part_quantitative": c.get("quant_score"),
            "these_etude": c.get("thesis"),
            "catalyseurs": [x.get("fact") for x in c.get("catalysts") or []][:5],
            "risques": (c.get("risks") or [])[:5],
        }
    for asset in session.execute(select(AutobotPosition.asset).distinct()).scalars():
        ctx.setdefault(str(asset), {"type": "position du bot"})
    return ctx


def run_outlook(
    session: Session,
    llm: LlmClient | None = None,
    now: datetime | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    from app.agents.news_digest import latest_digest
    from app.agents.revolutx_news import latest_sentiments
    from app.engines.autobot import latest_payload

    now = now or datetime.now(UTC)
    last = session.execute(
        select(AutobotAiView.ts).order_by(AutobotAiView.ts.desc()).limit(1)
    ).scalar()
    if not force and last is not None and now - last < timedelta(hours=REFRESH_HOURS):
        return {"skipped": "recent"}
    payload = latest_payload(session)
    universe = outlook_universe(session, payload)
    if not universe:
        return {"skipped": "empty_universe"}
    client = llm or get_llm()
    if not client.available:
        return {"skipped": "llm_unavailable"}
    sentiments = latest_sentiments(session, now)
    digest = latest_digest(session)
    digest_data = json.loads(digest.output_json) if digest and digest.mode == "llm" else {}
    by_asset = {str(x.get("asset")): x for x in digest_data.get("by_asset") or []}
    user = {
        "contexte_marche": {
            "fear_greed": (payload.get("market_context") or {}).get("fear_greed"),
            "resume_news": digest_data.get("headline"),
            "themes": [t.get("title") for t in digest_data.get("themes") or []],
        },
        "actifs": [
            {
                "asset": a,
                **info,
                "sentiment_news": sentiments[a].score if a in sentiments else None,
                "faits_news": json.loads(sentiments[a].facts_json) if a in sentiments else [],
                "resume_news_actif": (by_asset.get(a) or {}).get("summary"),
            }
            for a, info in sorted(universe.items())
        ],
    }
    try:
        report = client.call_json(
            session,
            "autobot_outlook",
            SYSTEM,
            json.dumps(user, ensure_ascii=False, default=str),
            OutlookReport,
            max_tokens=3000,
        )
    except LlmUnavailableError as exc:
        log.info("autobot_outlook_skipped", reason=str(exc))
        return {"skipped": "llm_unavailable"}
    except Exception as exc:  # noqa: BLE001
        log.warning("autobot_outlook_failed", error=str(exc)[:200])
        return {"skipped": "failed"}
    call_id = (
        session.execute(
            select(LlmCall.id).where(LlmCall.agent == "autobot_outlook").order_by(LlmCall.id.desc())
        )
        .scalars()
        .first()
    )
    stored = 0
    for v in report.views:
        asset = v.asset.upper()
        if asset not in universe:
            continue  # actif non fourni : ignore
        session.add(
            AutobotAiView(
                ts=now,
                asset=asset,
                conviction=v.conviction,
                horizon=v.horizon,
                thesis=v.thesis[:2000],
                facts_json=json.dumps([f.model_dump() for f in v.facts[:8]], ensure_ascii=False),
                llm_call_id=call_id,
            )
        )
        stored += 1
    session.flush()
    log.info("autobot_outlook_done", views=stored)
    return {"views": stored}
