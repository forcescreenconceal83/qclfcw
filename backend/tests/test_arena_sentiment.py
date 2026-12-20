# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Sentiment historique CryptoBERT : rattachement aux actifs, stockage par actif, reprise,
lecture datee sans fuite, lecture seule de la table news. Faux modele uniquement."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.arena.models.base import SentimentModel, TrainingCutoff, utc
from app.arena.sentiment import (
    ASSET_NAMES,
    MARKET,
    NewsRow,
    article_assets,
    article_text,
    load_news,
    read_sentiment,
    readonly_session,
    run_sentiment_job,
    score_news,
    window_mean,
)
from app.arena.signals import SignalStore
from app.arena.universe import ARENA_BASES
from app.models import Base, News

H = 3_600_000
T0 = int(datetime(2026, 5, 1, tzinfo=UTC).timestamp() * 1000)


class WordModel(SentimentModel):
    """+1 si le texte contient 'surge', -1 s'il contient 'crash', 0 sinon."""

    key = "cryptobert"
    family = "fake"
    version = "word@1"

    def __init__(self, cutoff: TrainingCutoff | None = None) -> None:
        self.cutoff = cutoff or TrainingCutoff(utc(2022, 6, 17), "test", "documented")
        self.calls = 0

    def score(self, texts: Sequence[str]) -> list[float]:
        self.calls += len(texts)
        return [1.0 if "surge" in t else -1.0 if "crash" in t else 0.0 for t in texts]


NEWS = [
    NewsRow(1, T0, "Bitcoin price surge", "<p>BTC up</p>"),
    NewsRow(2, T0 + H, "Solana network crash", ""),
    NewsRow(3, T0 + 2 * H, "SOL and ETH surge together", None or ""),
    NewsRow(4, T0 + 3 * H, "Fed meeting today", "macro"),
]


def test_asset_names_cover_universe() -> None:
    assert set(ASSET_NAMES) == set(ARENA_BASES)


def test_article_text_and_assets() -> None:
    assert article_text("Title", "<b>Hello</b>  world") == "Title. Hello world"
    assert article_text("Title", None) == "Title"
    assert article_assets("Bitcoin price surge", "") == {"BTC"}
    assert article_assets("SOL and ETH surge together", "") == {"SOL", "ETH"}
    assert article_assets("solution for the link", "") == set()  # ni ticker ni nom


def test_score_news_stores_per_asset_and_market(tmp_path: Path) -> None:
    store = SignalStore(tmp_path)
    model = WordModel()
    run = score_news(model, NEWS, store)
    assert run.scored == 4 and model.calls == 4
    market = read_sentiment(store, MARKET)
    assert market.news_id.tolist() == [1, 2, 3, 4]
    assert market.value.tolist() == [1.0, -1.0, 1.0, 0.0]
    sol = read_sentiment(store, "SOL")
    assert sol.ts.tolist() == [T0 + H, T0 + 2 * H] and sol.value.tolist() == [-1.0, 1.0]
    assert read_sentiment(store, "BTC").news_id.tolist() == [1]
    assert (store.model_dir("cryptobert") / "ETH.npz").exists()
    # reprise : rien a rescorer, un nouvel article seulement
    again = score_news(model, [*NEWS, NewsRow(5, T0 + 4 * H, "ETH crash", "")], store)
    assert again.scored == 1 and model.calls == 5
    assert read_sentiment(store, "ETH").value.tolist() == [1.0, -1.0]
    assert store.stats("cryptobert")[0] == 5 + 2 + 1 + 2  # MARKET, SOL, BTC, ETH


def test_articles_before_cutoff_are_not_scored(tmp_path: Path) -> None:
    store = SignalStore(tmp_path)
    model = WordModel(
        TrainingCutoff(datetime.fromtimestamp((T0 + H) / 1000, UTC), "t", "documented")
    )
    run = score_news(model, NEWS, store)
    assert run.scored == 2
    assert read_sentiment(store, MARKET).news_id.tolist() == [3, 4]
    unknown = WordModel(TrainingCutoff.unknown())
    assert score_news(unknown, NEWS, SignalStore(tmp_path / "u")).scored == 0


def test_window_mean_ignores_future_articles(tmp_path: Path) -> None:
    store = SignalStore(tmp_path)
    score_news(WordModel(), NEWS, store)
    market = read_sentiment(store, MARKET)
    times = np.array([T0 - 1, T0, T0 + H + 1, T0 + 10 * H], dtype=np.int64)
    mean, count = window_mean(market, times, window_ms=2 * H)
    assert count.tolist() == [0, 1, 2, 0]
    assert np.isnan(mean[0]) and mean[1] == 1.0 and mean[2] == 0.0 and np.isnan(mean[3])


def test_news_read_through_readonly_session(tmp_path: Path) -> None:
    db = tmp_path / "platform.db"
    engine = create_engine(f"sqlite:///{db}")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        for i, (title, h) in enumerate([("A", 0), ("B", 1)], start=1):
            s.add(
                News(
                    source="x",
                    url=f"u{i}",
                    title=title,
                    summary=None,
                    published_at=datetime.fromtimestamp((T0 + h * H) / 1000, UTC),
                    hash=f"h{i}",
                )
            )
        s.commit()
    with readonly_session(db) as ro:
        rows = load_news(ro)
        assert [(r.id, r.published_ms, r.summary) for r in rows] == [(1, T0, ""), (2, T0 + H, "")]
        assert [r.id for r in load_news(ro, after_id=1)] == [2]
        ro.add(News(source="x", url="u3", title="C", published_at=datetime.now(UTC), hash="h3"))
        with pytest.raises(OperationalError):
            ro.commit()
    with Session(engine) as s:
        assert s.execute(select(func.count()).select_from(News)).scalar_one() == 2


def test_sentiment_job_scores_only_new_articles(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for i in range(1, 4):
        session.add(
            News(
                source="x",
                url=f"u{i}",
                title="Bitcoin surge" if i < 3 else "Solana crash",
                published_at=datetime.fromtimestamp((T0 + i * H) / 1000, UTC),
                hash=f"h{i}",
            )
        )
    session.commit()
    model = WordModel()
    monkeypatch.setattr("app.arena.models.registry.weights_ready", lambda info, d: True)
    first = run_sentiment_job(session, tmp_path, loader=lambda d: model)
    second = run_sentiment_job(session, tmp_path, loader=lambda d: model)
    assert first["scored"] == 3 and second == {"scored": 0}
    store = SignalStore(tmp_path / "arena")
    assert read_sentiment(store, "SOL").value.tolist() == [-1.0]
    assert read_sentiment(store, "BTC").news_id.tolist() == [1, 2]


def test_sentiment_job_is_registered() -> None:
    from app.core.scheduler import build_scheduler

    assert "arena_sentiment" in {j.id for j in build_scheduler().get_jobs()}


def test_sentiment_job_sleeps_when_model_retired(session: Session, tmp_path: Path) -> None:
    from app.arena.models.registry import sync_registry
    from app.models import ArenaModel

    sync_registry(session)
    row = session.execute(select(ArenaModel).where(ArenaModel.key == "cryptobert")).scalar_one()
    row.status = "retired"
    session.commit()
    assert run_sentiment_job(session, tmp_path) == {"status": "retired"}
