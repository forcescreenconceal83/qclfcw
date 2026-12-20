# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Convictions IA d'AutoCryptoBot : stockees, limitees a l'univers fourni, journalisees."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.autobot_outlook import run_outlook
from app.agents.base import LlmClient, RawResponse
from app.core.config import Settings
from app.models import AutobotAiView, LlmCall, RevolutXSnapshot

NOW = datetime(2026, 9, 14, 12, tzinfo=UTC)
S = Settings(_env_file=None, anthropic_api_key="k")


class Transport:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.users: list[str] = []

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        self.users.append(user)
        return RawResponse(text=json.dumps(self.payload), input_tokens=1500, output_tokens=400)


def test_outlook_stores_views_for_universe_only(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.engines import registry

    monkeypatch.setattr(registry, "load_universe", lambda s: [{"base": "BTC"}, {"base": "ETH"}])
    session.add(
        RevolutXSnapshot(
            ts=NOW,
            total_value_usd=1.0,
            cash_usd=0.0,
            invested_usd=1.0,
            n_recommendations=0,
            params_version=1,
            payload_json=json.dumps(
                {
                    "market": [{"asset": "BTC", "score": 0.8, "stance": "buy"}],
                    "opportunities": {
                        "candidates": [
                            {"asset": "FET", "filters_passed": True, "total_score": 40},
                            {"asset": "HYPE", "filters_passed": False},
                        ]
                    },
                }
            ),
        )
    )
    session.commit()
    t = Transport(
        {
            "views": [
                {
                    "asset": "BTC",
                    "conviction": 80,
                    "horizon": "semaines",
                    "thesis": "tendance",
                    "facts": [],
                },
                {"asset": "FET", "conviction": 65, "thesis": "listing"},
                {"asset": "DOGE", "conviction": 99, "thesis": "invente"},
            ]
        }
    )
    report = run_outlook(session, llm=LlmClient(S, transport=t), now=NOW)
    assert report == {"views": 2}
    sent = json.loads(t.users[0])
    assert {a["asset"] for a in sent["actifs"]} == {"BTC", "FET"}
    views = {v.asset: v for v in session.execute(select(AutobotAiView)).scalars()}
    assert set(views) == {"BTC", "FET"} and views["BTC"].horizon == "semaines"
    call = session.execute(select(LlmCall).where(LlmCall.agent == "autobot_outlook")).scalar_one()
    assert views["BTC"].llm_call_id == call.id
    # moins de 4 h : pas de nouvel appel
    assert run_outlook(session, llm=LlmClient(S, transport=t), now=NOW + timedelta(hours=1)) == {
        "skipped": "recent"
    }
