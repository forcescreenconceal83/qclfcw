# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Moteur AutoCryptoBot en mode ombre (ADR-028) : livres, contrefactuel, coupe-circuits, API."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import notify
from app.engines import autobot as engine
from app.models import (
    AutobotAiView,
    AutobotBook,
    AutobotDecision,
    AutobotOrder,
    AutobotRun,
)
from tests.autobot_support import NOW, FakeMarket


def test_budget_cap_and_single_active_run(session: Session, market_snapshot: None) -> None:
    with pytest.raises(ValueError):
        engine.start_run(session, 250.0)
    run = engine.start_run(session, 200.0, now=NOW)
    assert run.mode == "shadow" and run.budget_usd == pytest.approx(216.0)
    books = session.execute(select(AutobotBook)).scalars().all()
    assert {b.book for b in books} == {"ia", "sans_ia"}
    with pytest.raises(ValueError):
        engine.start_run(session, 100.0)


def test_shadow_cycle_trades_both_books_without_real_orders(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    sink = notify.NullNotifier()
    notify.set_notifier(sink)
    try:
        run = engine.start_run(session, 200.0, now=NOW)
        session.add(AutobotAiView(ts=NOW - timedelta(hours=1), asset="ETH", conviction=95.0))
        session.commit()
        market = FakeMarket()
        report = engine.run_cycle(session, market, now=NOW)
        assert report["signals"] > 0 and not market.orders_sent
        ia = {
            o.asset: o
            for o in session.execute(
                select(AutobotOrder).where(AutobotOrder.book == "ia")
            ).scalars()
        }
        sans = {
            o.asset: o
            for o in session.execute(
                select(AutobotOrder).where(AutobotOrder.book == "sans_ia")
            ).scalars()
        }
        assert set(ia) == {"BTC", "ETH", "XRP"} and "SOL" not in ia  # SOL baissier : aucune entree
        assert ia["ETH"].amount_usd > sans["ETH"].amount_usd  # conviction : l'IA encourage
        assert all(o.mode == "shadow" and o.status == "simulated" for o in ia.values())
        assert json.loads(ia["BTC"].inputs_json)["combined"] is not None
        d = session.execute(select(AutobotDecision)).scalar_one()
        body = json.loads(d.payload_json)
        assert body["books"]["ia"]["scores"]["SOL"]["eligible"] is False
        assert any(
            n.category == "autobot" and n.title.startswith("OMBRE") for n in sink.notifications
        )
        # idempotence : un second cycle au meme prix ne produit plus d'ordre
        assert (
            engine.run_cycle(session, market, now=NOW + timedelta(minutes=5), kind="stops")[
                "signals"
            ]
            == 0
        )
        assert engine.run_cycle(session, market, now=NOW + timedelta(hours=1))["signals"] == 0
        assert run.status == "running"
    finally:
        notify.set_notifier(None)


def test_equity_floor_pauses_buys_but_keeps_run(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    run = engine.start_run(session, 200.0, now=NOW)
    for b in session.execute(select(AutobotBook)).scalars():
        b.cash_usd = 100.0  # moins de 50 % du budget
    session.commit()
    report = engine.run_cycle(session, FakeMarket(), now=NOW)
    assert "equity_floor" in report["breakers"]
    assert run.status == "paused" and "50 %" in (run.pause_reason or "")
    assert session.execute(select(AutobotOrder).where(AutobotOrder.action == "buy")).first() is None


def test_stale_data_skips_cycle(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    engine.start_run(session, 200.0, now=NOW)
    session.commit()

    class Stale(FakeMarket):
        def candles(
            self, symbol: str, interval: int, since: int, until: int
        ) -> list[dict[str, Any]]:
            rows = super().candles(symbol, interval, since, until)
            return (
                [r for r in rows if r["start"] < until - 5 * interval * 60_000]
                if interval == 60
                else rows
            )

    report = engine.run_cycle(session, Stale(), now=NOW)
    assert report["skipped"] == "stale_data"
    assert session.execute(select(AutobotOrder)).first() is None


def test_autobot_api(client: TestClient, session: Session, market_snapshot: None) -> None:
    assert client.get("/autobot/status").json()["run"] is None
    assert client.post("/autobot/runs", json={"budget_eur": 500}).status_code == 400
    started = client.post("/autobot/runs", json={"budget_eur": 150}).json()
    assert started["mode"] == "shadow" and started["status"] == "running"
    status = client.get("/autobot/status").json()
    assert status["max_budget_eur"] == 200.0
    assert {b["book"] for b in status["books"]} == {"ia", "sans_ia"}
    assert status["live_gate"]["implemented"] is True
    assert client.post("/autobot/pause").json()["status"] == "paused"
    assert client.post("/autobot/resume").json()["status"] == "running"
    assert client.get("/autobot/method").json()["params"]["ai_weight"] == 0.4
    assert client.post("/autobot/stop").json()["status"] == "stopped"
    assert client.post("/autobot/pause").status_code == 404
    runs = session.execute(select(AutobotRun)).scalars().all()
    assert len(runs) == 1
