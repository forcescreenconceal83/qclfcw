# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Agent de news Revolut X : score par actif et analyse d'un conseil (ADR-022)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, RawResponse
from app.agents.revolutx_news import explain_recommendation, latest_sentiments, score_assets
from app.core.config import Settings
from app.models import LlmCall, News

S = Settings(_env_file=None, llm_daily_budget_usd=5.0)
NOW = datetime(2026, 9, 13, 12, tzinfo=UTC)
NAMES = {"BTC": "Bitcoin", "SOL": "Solana", "TON": "Toncoin"}


class Transport:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload
        self.users: list[str] = []

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        self.users.append(user)
        return RawResponse(text=json.dumps(self.payload), input_tokens=1000, output_tokens=200)


def add_news(session: Session, title: str, hours_ago: float) -> None:
    session.add(
        News(
            source="coindesk",
            url=f"https://x/{title}",
            title=title,
            summary="",
            published_at=NOW - timedelta(hours=hours_ago),
            hash=title,
        )
    )
    session.flush()


def test_score_assets_only_for_assets_with_news_and_logs(session: Session) -> None:
    add_news(session, "Bitcoin ETF outflows accelerate", 3)
    add_news(session, "SOL network outage halts blocks", 5)
    add_news(session, "Old Toncoin story", 100)  # hors fenetre de 48 h
    t = Transport(
        {
            "assets": [
                {
                    "asset": "BTC",
                    "score": -0.3,
                    "confidence": 0.6,
                    "facts": ["ETF outflows"],
                    "rationale": "r",
                },
                {
                    "asset": "SOL",
                    "score": -0.7,
                    "confidence": 0.8,
                    "facts": ["outage"],
                    "rationale": "r",
                },
                {
                    "asset": "DOGE",
                    "score": 0.9,
                    "confidence": 1,
                    "facts": [],
                    "rationale": "invente",
                },
            ]
        }
    )
    report = score_assets(session, NAMES, llm=LlmClient(S, transport=t), now=NOW)
    assert report == {"scored": 2, "assets_with_news": 2, "skipped": False}
    sent = json.loads(t.users[0])
    assert {a["asset"] for a in sent["assets"]} == {"BTC", "SOL"}
    latest = latest_sentiments(session, now=NOW)
    assert set(latest) == {"BTC", "SOL"}  # DOGE non demande : ignore
    assert latest["SOL"].score == -0.7 and latest["SOL"].n_news == 1
    assert session.execute(select(LlmCall)).scalar_one().agent == "revolutx_news"
    # nouvel appel dans les 6 h : pas de nouvel appel LLM
    again = score_assets(
        session, NAMES, llm=LlmClient(S, transport=t), now=NOW + timedelta(hours=1)
    )
    assert again["skipped"] is True and len(t.users) == 1


def test_no_key_means_no_scores(session: Session) -> None:
    add_news(session, "Bitcoin rallies", 1)
    llm = LlmClient(Settings(_env_file=None, anthropic_api_key="", openai_api_key=""))
    report = score_assets(session, NAMES, llm=llm, now=NOW)
    assert report["scored"] == 0
    assert latest_sentiments(session, now=NOW) == {}


def test_old_scores_expire(session: Session) -> None:
    add_news(session, "Bitcoin rallies", 1)
    t = Transport(
        {
            "assets": [
                {"asset": "BTC", "score": 0.5, "confidence": 0.5, "facts": [], "rationale": ""}
            ]
        }
    )
    score_assets(session, NAMES, llm=LlmClient(S, transport=t), now=NOW)
    assert latest_sentiments(session, now=NOW + timedelta(hours=25)) == {}


def test_explain_recommendation_never_changes_the_order(session: Session) -> None:
    add_news(session, "SOL network outage halts blocks", 5)
    t = Transport(
        {
            "summary": "Vente coherente avec la tendance",
            "risks": ["rebond rapide"],
            "news_considered": ["SOL network outage halts blocks"],
            "coherence": "coherent",
            "why": "les signaux et les news vont dans le meme sens",
        }
    )
    rec = {
        "action": "sell",
        "asset": "SOL",
        "amount_usd": 120.0,
        "rule": "trend_exit",
        "reasons": ["x"],
        "inputs": {"score": -1},
    }
    out = explain_recommendation(session, rec, NAMES, llm=LlmClient(S, transport=t), now=NOW)
    assert out["coherence"] == "coherent" and out["risks"] == ["rebond rapide"]
    assert rec["amount_usd"] == 120.0 and "amount_usd" not in out
    prompt = json.loads(t.users[0])
    assert prompt["news"][0]["title"] == "SOL network outage halts blocks"
