# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Resume IA des news (ADR-027) : faits relies aux articles, journal, mode degrade."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, RawResponse
from app.agents.news_digest import digest_notification, morning_digest, run_digest
from app.core import notify
from app.core.config import Settings
from app.models import LlmCall, News, NewsDigest, RevolutXSnapshot

NOW = datetime(2026, 9, 14, 5, tzinfo=UTC)
S = Settings(_env_file=None, anthropic_api_key="k", llm_daily_budget_usd=5.0)


class Transport:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.users: list[str] = []

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        self.users.append(user)
        return RawResponse(text=json.dumps(self.payload), input_tokens=2000, output_tokens=500)


def seed(session: Session) -> dict[str, int]:
    session.add(
        RevolutXSnapshot(
            ts=NOW,
            total_value_usd=1000.0,
            cash_usd=100.0,
            invested_usd=900.0,
            n_recommendations=0,
            params_version=1,
            payload_json=json.dumps(
                {
                    "asset_names": {"SOL": "Solana"},
                    "wallet": [{"asset": "SOL"}],
                    "recommendations": [],
                    "opportunities": {"candidates": [{"asset": "FET", "name": "Fetch.ai"}]},
                }
            ),
        )
    )
    ids: dict[str, int] = {}
    for key, title, hours in (
        ("sol", "Solana validators ship network upgrade", 2),
        ("fet", "Binance will list FET perpetuals", 3),
        ("noise", "A quiet day for markets", 1),
        ("old", "Solana outage last week", 40),
    ):
        n = News(
            source="coindesk",
            url=f"https://x/{key}",
            title=title,
            summary="",
            published_at=NOW - timedelta(hours=hours),
            hash=key,
            tier="media",
        )
        session.add(n)
        session.flush()
        ids[key] = n.id
    session.commit()
    return ids


def test_digest_keeps_only_cited_facts_and_logs_call(session: Session) -> None:
    ids = seed(session)
    t = Transport(
        {
            "headline": "Mise a jour Solana et listing FET.",
            "themes": [
                {
                    "title": "Solana",
                    "summary": "Mise a jour du reseau.",
                    "assets": ["SOL"],
                    "facts": [
                        {"text": "upgrade livre", "article_id": ids["sol"]},
                        {"text": "fait invente", "article_id": 99999},
                    ],
                }
            ],
            "by_asset": [{"asset": "FET", "summary": "Listing.", "tone": "positive", "facts": []}],
            "calendar": [
                {"date": "2026-09-20", "event": "listing", "article_id": ids["fet"]},
                {"date": "2026-09-21", "event": "invente", "article_id": 424242},
            ],
            "watch": ["Le volume FET suit-il ?"],
        }
    )
    d = run_digest(session, llm=LlmClient(S, transport=t), now=NOW, settings=S)
    assert d is not None and d.mode == "llm"
    sent = json.loads(t.users[0])
    sent_ids = {a["id"] for a in sent["articles"]}
    assert ids["sol"] in sent_ids and ids["fet"] in sent_ids
    assert ids["noise"] not in sent_ids and ids["old"] not in sent_ids
    out = json.loads(d.output_json)
    assert [f["article_id"] for f in out["themes"][0]["facts"]] == [ids["sol"]]
    assert [e["event"] for e in out["calendar"]] == ["listing"]
    call = session.execute(select(LlmCall).where(LlmCall.agent == "news_digest")).scalar_one()
    assert d.llm_call_id == call.id and call.ok
    # moins de 5 h apres : pas de nouveau resume automatique
    assert run_digest(session, llm=LlmClient(S, transport=t), now=NOW + timedelta(hours=1)) is None


def test_digest_without_llm_key_is_degraded(session: Session) -> None:
    seed(session)
    no_key = Settings(_env_file=None, anthropic_api_key="", openai_api_key="")
    d = run_digest(session, llm=LlmClient(no_key), now=NOW, settings=no_key)
    assert d is not None and d.mode == "sans_llm" and d.n_articles == 2
    n = digest_notification(d)
    assert "indisponible" in n.body


def test_morning_digest_is_published(session: Session) -> None:
    seed(session)
    sink = notify.NullNotifier()
    notify.set_notifier(sink)
    try:
        d = morning_digest(session, now=NOW)
        assert d is not None and d.trigger == "matin"
        assert sink.notifications[0].category == "resume"
    finally:
        notify.set_notifier(None)


def test_news_api(client: TestClient, session: Session) -> None:
    ids = seed(session)
    session.add(
        NewsDigest(
            ts=datetime.now(UTC),
            mode="llm",
            model="m",
            n_articles=2,
            article_ids_json=json.dumps([ids["sol"], ids["fet"]]),
            output_json=json.dumps({"headline": "h", "themes": [], "by_asset": [], "calendar": []}),
        )
    )
    session.commit()
    latest = client.get("/news/digest/latest").json()
    assert latest["digest"]["headline"] == "h"
    assert {a["id"] for a in latest["articles"]} == {ids["sol"], ids["fet"]}
    assert client.get("/news/digests").json()[0]["mode"] == "llm"
    # la route filtre par rapport a l'heure reelle : on recale les articles sur maintenant
    shift = datetime.now(UTC) - NOW
    for n in session.execute(select(News)).scalars():
        n.published_at = n.published_at.replace(tzinfo=UTC) + shift
    session.commit()
    listed = client.get("/news", params={"hours": 72, "relevant": True}).json()
    titles = {a["title"] for a in listed}
    assert "A quiet day for markets" not in titles
    assert any(a["assets"] == ["SOL"] for a in listed)
    terms = client.get("/news/terms").json()
    assert "catalyseurs" in terms
    # regeneration manuelle limitee a une par heure
    assert client.post("/news/digest/refresh").status_code == 429
