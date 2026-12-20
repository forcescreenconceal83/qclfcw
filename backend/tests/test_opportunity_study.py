# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Etude IA des opportunites : faits cites verifies, cadence, journal (ADR-023)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, RawResponse
from app.agents.opportunity_study import latest_studies, study_opportunities, to_ai_study
from app.core.config import Settings
from app.models import LlmCall, News
from app.research.types import AssetResearch

S = Settings(_env_file=None, llm_daily_budget_usd=5.0)
NOW = datetime(2026, 9, 13, 12, tzinfo=UTC)


class Transport:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload
        self.users: list[str] = []

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        self.users.append(user)
        return RawResponse(text=json.dumps(self.payload), input_tokens=500, output_tokens=300)


def news(session: Session, source: str, title: str, hours: float = 5) -> None:
    session.add(
        News(
            source=source,
            url=f"https://x/{title}",
            title=title,
            summary="",
            published_at=NOW - timedelta(hours=hours),
            hash=f"{source}{title}",
        )
    )
    session.flush()


CANDIDATES = [
    {
        "asset": "ONDO",
        "name": "Ondo",
        "research": AssetResearch(
            asset="ONDO", name="Ondo", market_cap_usd=900e6, tvl_change_30d=0.4
        ),
        "quant": {"quant_score": 72.0, "momentum_30d": 0.3},
    }
]


def test_study_keeps_only_verifiable_catalysts(session: Session) -> None:
    news(session, "binance", "Binance Will List Ondo (ONDO)")
    news(session, "coindesk", "Ondo tokenized treasuries hit record")
    t = Transport(
        {
            "assets": [
                {
                    "asset": "ONDO",
                    "potential": 82,
                    "confidence": 0.7,
                    "thesis": "Tokenisation en croissance",
                    "horizon": "mois",
                    "catalysts": [
                        {"fact": "Listing Binance annonce", "source": "binance"},
                        {"fact": "TVL +40 % sur 30 j", "source": "defillama"},
                        {"fact": "Un influenceur X adore ONDO", "source": "x"},
                        {"fact": "Partenariat invente", "source": "bloomberg"},
                    ],
                    "risks": ["concurrence"],
                },
                {
                    "asset": "FAKE",
                    "potential": 99,
                    "confidence": 1,
                    "thesis": "",
                    "catalysts": [],
                    "risks": [],
                },
            ]
        }
    )
    report = study_opportunities(session, CANDIDATES, llm=LlmClient(S, transport=t), now=NOW)
    assert report["studied"] == 1
    prompt = json.loads(t.users[0])
    item = prompt["assets"][0]
    assert [n["tier"] for n in item["news"]] == ["exchange", "media"]  # tries par priorite
    assert "defillama" in item["data_sources"]
    (study,) = latest_studies(session, now=NOW).values()
    sources = [c["source"] for c in json.loads(study.catalysts_json)]
    assert sources == ["binance", "defillama"]
    ai = to_ai_study(study)
    assert ai.potential == 82 and len(ai.catalysts) == 2
    assert all(tier in {"exchange", "data"} for _f, _s, tier in ai.catalysts)
    assert session.execute(select(LlmCall.agent)).scalar_one() == "opportunity_study"


def test_study_cadence_and_no_key(session: Session) -> None:
    news(session, "coindesk", "Ondo news")
    t = Transport(
        {
            "assets": [
                {
                    "asset": "ONDO",
                    "potential": 60,
                    "confidence": 0.6,
                    "thesis": "t",
                    "catalysts": [],
                    "risks": [],
                }
            ]
        }
    )
    study_opportunities(session, CANDIDATES, llm=LlmClient(S, transport=t), now=NOW)
    again = study_opportunities(
        session, CANDIDATES, llm=LlmClient(S, transport=t), now=NOW + timedelta(hours=2)
    )
    assert again["skipped"] is True and len(t.users) == 1
    no_key = LlmClient(Settings(_env_file=None, anthropic_api_key="", openai_api_key=""))
    later = study_opportunities(session, CANDIDATES, llm=no_key, now=NOW + timedelta(hours=20))
    assert later["studied"] == 0
    assert latest_studies(session, now=NOW + timedelta(hours=40)) == {}
