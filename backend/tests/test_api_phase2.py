# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.engines import registry
from app.models import Position
from tests.fakes import FakeMarketData


def _patch_market(monkeypatch: object) -> None:
    fake = FakeMarketData({}, {"BTC/USDT": 100.0})
    registry._market_data.cache_clear()
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    monkeypatch.setattr(registry, "_market_data", lambda: fake)


def test_portfolio_and_engines(client: TestClient, session: Session, monkeypatch: object) -> None:
    _patch_market(monkeypatch)
    r = client.get("/portfolio")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "paper"
    assert body["kill_switch_active"] is False
    names = [e["name"] for e in body["engines"]]
    assert "core_paper" in names
    core = next(e for e in body["engines"] if e["name"] == "core_paper")
    assert core["initial_capital_usd"] == 9000.0
    r = client.get("/engines")
    assert r.status_code == 200 and any(e["name"] == "core_paper" for e in r.json())


def test_positions_list_and_detail(
    client: TestClient, session: Session, monkeypatch: object
) -> None:
    _patch_market(monkeypatch)
    session.add(
        Position(
            engine="core_paper",
            strategy="funding_arb",
            pair="BTC/USDT:USDT",
            qty=0.01,
            entry_price=100.0,
            notional_usd=1.0,
            inputs_json='{"rule": "x", "metrics": {"a": 1}}',
            opened_at=datetime.now(UTC),
        )
    )
    session.commit()
    r = client.get("/positions", params={"engine": "core_paper", "status": "open"})
    assert r.status_code == 200 and len(r.json()) == 1
    pid = r.json()[0]["id"]
    d = client.get(f"/positions/{pid}").json()
    assert d["inputs"]["rule"] == "x"
    assert d["timeline"][0]["kind"] == "open"
    assert client.get("/positions/9999").status_code == 404


def test_engine_start_stop(client: TestClient, monkeypatch: object) -> None:
    _patch_market(monkeypatch)
    assert client.post("/engines/core_paper/stop").json() == {"status": "stopped"}
    assert client.get("/engines").json()[0]["status"] == "stopped"
    assert client.post("/engines/core_paper/start").json() == {"status": "running"}
    assert client.post("/engines/nope/start").status_code == 404
