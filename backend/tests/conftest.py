# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["SECRETS_DIR"] = "/tmp/crypto-platform-test-secrets"
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import db as dbmod
from app.models import Base, RevolutXSnapshot

AUTOBOT_NOW = datetime(2026, 9, 14, 12, 2, tzinfo=UTC)


@pytest.fixture
def engine() -> Iterator[Engine]:
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(eng)
    dbmod.set_engine(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    s = factory()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as c:
        yield c


# --- AutoCryptoBot : snapshot Revolut X minimal et univers reduit -------------------


@pytest.fixture
def market_snapshot(session: Session) -> None:
    session.add(
        RevolutXSnapshot(
            ts=AUTOBOT_NOW,
            total_value_usd=1000.0,
            cash_usd=100.0,
            invested_usd=900.0,
            n_recommendations=0,
            params_version=1,
            payload_json=json.dumps(
                {
                    "rates_usd": {"USD": 1.0, "EUR": 1.08},
                    "opportunities": {"candidates": []},
                    "market": [],
                }
            ),
        )
    )
    session.commit()


@pytest.fixture
def small_universe(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.engines import registry

    monkeypatch.setattr(
        registry,
        "load_universe",
        lambda settings: [{"base": b} for b in ("BTC", "ETH", "SOL", "XRP")],
    )
