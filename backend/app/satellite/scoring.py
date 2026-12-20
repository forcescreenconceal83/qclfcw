# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Scoring LLM 0-100 des survivants des filtres. Le score est un input des regles, pas une
decision. Reponse JSON validee, journalisee dans llm_calls.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.core.logging import get_logger
from app.models import Candidate, utcnow

log = get_logger(__name__)


class SubScores(BaseModel):
    team: int = Field(ge=0, le=100)
    backers: int = Field(ge=0, le=100)
    utility: int = Field(ge=0, le=100)
    traction: int = Field(ge=0, le=100)
    news_coherence: int = Field(ge=0, le=100)
    shill_signals: int = Field(ge=0, le=100, description="100 = aucun signal de shill")


class ScoreComments(BaseModel):
    team: str = ""
    backers: str = ""
    utility: str = ""
    traction: str = ""
    news_coherence: str = ""
    shill_signals: str = ""


class TokenScore(BaseModel):
    score: int = Field(ge=0, le=100)
    summary: str
    team: int = Field(ge=0, le=100)
    backers: int = Field(ge=0, le=100)
    utility: int = Field(ge=0, le=100)
    traction: int = Field(ge=0, le=100)
    news_coherence: int = Field(ge=0, le=100)
    shill_signals: int = Field(ge=0, le=100)
    comments: ScoreComments = Field(default_factory=ScoreComments)
    risks: list[str] = Field(default_factory=list)


SYSTEM = """Tu es un analyste crypto sceptique. On te donne la fiche d'un token qui a passe des
filtres quantitatifs (liquidite, contrat, holders, age, volume, listing CEX). Tu notes de 0 a 100
la qualite fondamentale sur six axes : credibilite de l'equipe, backers, utilite reelle, traction
mesurable (utilisateurs, TVL, revenus), coherence des news, absence de signaux de shill (100 =
aucun signal). Le score global est ta synthese, pas une moyenne. Tu n'as pas acces au web : si une
information manque, dis-le dans le commentaire et note bas. Ne recommande jamais d'acheter ou de
vendre : le score est un input pour des regles mecaniques. Reponds en francais."""


def candidate_brief(c: Candidate) -> str:
    market = json.loads(c.market_json or "{}")
    filters = json.loads(c.filters_json or "{}")
    brief = {
        "symbol": c.token,
        "name": c.name,
        "chain": c.chain,
        "contract": c.contract,
        "sources": json.loads(c.sources_json or "[]"),
        "first_seen": c.first_seen.isoformat() if c.first_seen else None,
        "launched_at": c.launched_at.isoformat() if c.launched_at else None,
        "market": {k: v for k, v in market.items() if k != "security"},
        "security": market.get("security", {}).get("raw", {}),
        "filters": [
            {"name": ch["name"], "value": ch["value"], "passed": ch["passed"]}
            for ch in filters.get("checks", [])
        ],
    }
    return json.dumps(brief, ensure_ascii=False, default=str)


def score_candidate(
    session: Session, c: Candidate, llm: LlmClient | None = None
) -> TokenScore | None:
    client = llm or get_llm()
    try:
        result = client.call_json(
            session,
            agent="satellite_scoring",
            system=SYSTEM,
            user=f"Fiche token :\n{candidate_brief(c)}",
            schema=TokenScore,
            max_tokens=1500,
        )
    except LlmUnavailableError as exc:
        log.info("scoring_skipped", candidate=c.id, reason=str(exc))
        return None
    except Exception as exc:  # noqa: BLE001
        log.warning("scoring_failed", candidate=c.id, error=str(exc)[:200])
        return None
    c.llm_score = float(result.score)
    c.llm_reasoning = result.model_dump_json()
    c.scored_at = utcnow()
    return result


def reasoning_dict(c: Candidate) -> dict[str, Any] | None:
    if not c.llm_reasoning:
        return None
    data: dict[str, Any] = json.loads(c.llm_reasoning)
    return data
