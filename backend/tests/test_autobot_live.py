# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AutoCryptoBot en reel (ADR-030) : ordres, reservations, executions, garde-fous. Faux client."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import notify
from app.engines import autobot as engine
from app.engines.autobot_live import live_pocket_holdings
from app.models import AutobotBook, AutobotOrder, AutobotPosition, Order
from app.revolutx.client import RevolutXError
from tests.autobot_support import NOW, FakeMarket


class FakeLive(FakeMarket):
    def __init__(self, usd_cash: float = 1000.0) -> None:
        super().__init__()
        self.cash = usd_cash
        self.holdings: dict[str, float] = {}
        self.placed: list[dict[str, Any]] = []
        self.orders: dict[str, dict[str, Any]] = {}
        self.cancelled: list[str] = []
        self.refuse = False

    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        rows = super().tickers(symbols)
        rows.append(
            {
                "symbol": "EUR/USD",
                "bid": "1.079",
                "ask": "1.081",
                "mid": "1.08",
                "last_price": "1.08",
                "quote_volume_24h": "1",
            }
        )
        return rows

    def balances(self) -> list[dict[str, Any]]:
        rows = [{"currency": "USD", "available": str(self.cash), "total": str(self.cash)}]
        rows += [
            {"currency": a, "available": str(q), "total": str(q)} for a, q in self.holdings.items()
        ]
        return rows

    def pairs(self) -> dict[str, dict[str, Any]]:
        rule = {
            "status": "active",
            "base_step": "0.000001",
            "quote_step": "0.01",
            "min_order_size": "0.000001",
            "min_order_size_quote": "1",
        }
        return {s.replace("/", "-"): dict(rule) for s in self.mids}

    def place_order(self, body: dict[str, Any]) -> dict[str, Any]:
        if self.refuse:
            raise RevolutXError(400, "insufficient balance")
        self.placed.append(body)
        vid = f"v{len(self.placed)}"
        self.orders[vid] = {"id": vid, "status": "new", "filled_quantity": "0", "body": body}
        return {"venue_order_id": vid, "client_order_id": body["client_order_id"], "state": "new"}

    def order(self, venue_order_id: str) -> dict[str, Any]:
        return dict(self.orders[venue_order_id])

    def cancel_order(self, venue_order_id: str) -> None:
        self.cancelled.append(venue_order_id)
        o = self.orders[venue_order_id]
        if o["status"] not in {"filled"}:
            o["status"] = "cancelled"

    def fill_all(self) -> None:
        for o in self.orders.values():
            if o["status"] != "new":
                continue
            body = o["body"]
            sym = body["symbol"].replace("-", "/")
            conf = next(iter(body["order_configuration"].values()))
            price = float(conf.get("price") or self.mids[sym])
            qty = (
                float(conf["base_size"])
                if "base_size" in conf
                else float(conf["quote_size"]) / price
            )
            o.update(
                {
                    "status": "filled",
                    "filled_quantity": str(qty),
                    "average_fill_price": str(price),
                    "total_fee": "0",
                }
            )


@pytest.fixture(autouse=True)
def quiet() -> Any:
    notify.set_notifier(notify.NullNotifier())
    yield
    notify.set_notifier(None)


def test_start_requires_cash_and_replaces_shadow_run(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    shadow = engine.start_run(session, 100.0, now=NOW)
    with pytest.raises(ValueError, match="cash disponible"):
        engine.start_live_run(session, FakeLive(usd_cash=50.0), 200.0, now=NOW)
    with pytest.raises(ValueError):
        engine.start_live_run(session, FakeLive(), 250.0, now=NOW)
    run = engine.start_live_run(session, FakeLive(), 200.0, now=NOW)
    assert run.mode == "live" and run.budget_usd == pytest.approx(216.0)
    assert shadow.status == "stopped"


def test_live_cycle_places_post_only_orders_and_tracks_fills(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    session.commit()
    report = engine.run_cycle(session, client, now=NOW)
    assert report["mode"] == "live" and report["signals"] == 3
    assert all("limit" in b["order_configuration"] for b in client.placed)
    assert all(
        b["order_configuration"]["limit"]["execution_instructions"] == ["post_only"]
        for b in client.placed
    )
    book = session.get(AutobotBook, (run.id, "ia"))
    assert book is not None
    reserved = sum(
        o.reserved_usd
        for o in session.execute(select(AutobotOrder).where(AutobotOrder.mode == "live")).scalars()
    )
    assert book.cash_usd == pytest.approx(216.0 - reserved)
    # rien n'est dans le livre tant que Revolut X n'a rien execute
    assert (
        session.execute(select(AutobotPosition).where(AutobotPosition.book == "ia")).first() is None
    )
    # livre contrefactuel toujours simule
    sans = (
        session.execute(select(AutobotOrder).where(AutobotOrder.book == "sans_ia")).scalars().all()
    )
    assert sans and all(o.mode != "live" for o in sans)
    assert session.execute(select(Order).where(Order.engine == "autobot")).scalars().all()

    client.fill_all()
    engine.run_cycle(session, client, now=NOW + timedelta(minutes=5), kind="stops")
    positions = {
        p.asset: p
        for p in session.execute(
            select(AutobotPosition).where(AutobotPosition.book == "ia")
        ).scalars()
    }
    assert set(positions) == {"BTC", "ETH", "XRP"}
    assert all(
        o.closed and o.status == "filled"
        for o in session.execute(select(AutobotOrder).where(AutobotOrder.mode == "live")).scalars()
    )
    qty, cash = live_pocket_holdings(session)
    assert set(qty) == {"BTC", "ETH", "XRP"} and cash == pytest.approx(book.cash_usd)


def test_stale_limit_order_is_cancelled_and_cash_refunded(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    engine.run_cycle(session, client, now=NOW)
    engine.run_cycle(session, client, now=NOW + timedelta(minutes=56), kind="stops")
    assert len(client.cancelled) == 3
    book = session.get(AutobotBook, (run.id, "ia"))
    assert book is not None and book.cash_usd == pytest.approx(216.0)


def test_refusals_pause_the_bot(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    client.refuse = True
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    engine.run_cycle(session, client, now=NOW)
    assert run.consecutive_refusals == 3
    rejected = (
        session.execute(select(AutobotOrder).where(AutobotOrder.status == "rejected"))
        .scalars()
        .all()
    )
    assert len(rejected) == 3
    book = session.get(AutobotBook, (run.id, "ia"))
    assert book is not None and book.cash_usd == pytest.approx(216.0)  # rien reserve
    report = engine.run_cycle(session, client, now=NOW + timedelta(hours=1))
    assert "refusals" in report["breakers"] and run.status == "paused"


def test_ledger_larger_than_account_pauses(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    session.add(
        AutobotPosition(run_id=run.id, book="ia", asset="BTC", qty=0.001, avg_cost_usd=60000.0)
    )
    session.commit()
    report = engine.run_cycle(session, client, now=NOW)
    assert "ledger" in report["breakers"] and run.status == "paused"


def test_never_sells_more_than_the_pocket(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    client.holdings = {"SOL": 50.0}  # avoirs personnels hors poche
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    session.add(AutobotPosition(run_id=run.id, book="ia", asset="SOL", qty=0.5, avg_cost_usd=100.0))
    session.commit()
    engine.run_cycle(session, client, now=NOW)  # SOL baissier : sortie
    sells = [b for b in client.placed if b["side"] == "sell"]
    assert len(sells) == 1
    conf = sells[0]["order_configuration"]["market"]
    assert float(conf["base_size"]) == pytest.approx(0.5)
    qty, _cash = live_pocket_holdings(session)
    assert qty["SOL"] == pytest.approx(0.5)  # reservee jusqu'a execution


def test_switch_off_cancels_open_orders(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    engine.run_cycle(session, client, now=NOW)
    engine.stop_live_run(session, client, now=NOW + timedelta(minutes=1))
    assert run.status == "stopped" and len(client.cancelled) == 3
    assert live_pocket_holdings(session) == ({}, 0.0)
    orders = (
        session.execute(select(AutobotOrder).where(AutobotOrder.mode == "live")).scalars().all()
    )
    assert all(o.closed for o in orders)
    assert json.loads(orders[0].inputs_json)["combined"] is not None


def test_open_orders_do_not_trigger_resells_or_rebuys(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    """Regression du 2026-09-15 : un second cycle avec des ordres ouverts ou partiellement
    executes ne doit ni revendre ce qui vient d'etre achete ni racheter la meme chose."""
    client = FakeLive()
    engine.start_live_run(session, client, 200.0, now=NOW)
    engine.run_cycle(session, client, now=NOW)
    first = len(client.placed)
    # un seul ordre execute, les autres encore ouverts
    vid = next(iter(client.orders))
    client.orders[vid]["status"] = "new"
    body = client.orders[vid]["body"]
    conf = body["order_configuration"]["limit"]
    client.orders[vid].update(
        {
            "status": "filled",
            "filled_quantity": str(float(conf["quote_size"]) / float(conf["price"])),
            "average_fill_price": conf["price"],
            "total_fee": "0",
        }
    )
    # le compte reel detient ce qui a ete achete (et des avoirs personnels)
    asset = body["symbol"].split("-")[0]
    client.holdings[asset] = float(conf["quote_size"]) / float(conf["price"]) + 1.0
    engine.run_cycle(session, client, now=NOW + timedelta(minutes=10), kind="manual")
    assert len(client.placed) == first
    assert not [b for b in client.placed if b["side"] == "sell"]


def test_buys_switch_quote_when_usd_cash_is_consumed(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    """Regression : cash USD consomme par les premiers ordres, puis paire EUR ou blocage, jamais
    d'ordre refuse par Revolut X pour solde insuffisant."""

    class Mixed(FakeLive):
        def __init__(self) -> None:
            super().__init__(usd_cash=100.0)
            self.eur = 150.0
            for sym in list(self.mids):
                base = sym.split("/")[0]
                self.mids[f"{base}/EUR"] = self.mids[sym] / 1.08
                self.trend[f"{base}/EUR"] = self.trend[sym]

        def balances(self) -> list[dict[str, Any]]:
            return super().balances() + [
                {"currency": "EUR", "available": str(self.eur), "total": str(self.eur)}
            ]

        def place_order(self, body: dict[str, Any]) -> dict[str, Any]:
            conf = next(iter(body["order_configuration"].values()))
            spend = float(conf.get("quote_size") or 0)
            if body["symbol"].endswith("-USD"):
                if spend > self.cash + 1e-9:
                    raise RevolutXError(422, "Insufficient balance")
                self.cash -= spend
            elif body["symbol"].endswith("-EUR"):
                if spend > self.eur + 1e-9:
                    raise RevolutXError(422, "Insufficient balance")
                self.eur -= spend
            return super().place_order(body)

    client = Mixed()
    engine.start_live_run(session, client, 200.0, now=NOW)
    engine.run_cycle(session, client, now=NOW)
    assert (
        session.execute(select(AutobotOrder).where(AutobotOrder.status == "rejected")).first()
        is None
    )
    assert any(b["symbol"].endswith("-EUR") for b in client.placed)


def test_unsellable_dust_leaves_the_book_instead_of_retrying(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    client.holdings = {"SOL": 50.0}
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    # reste sous le pas de la paire (0.000001) : la vente arrondie vaut 0
    session.add(
        AutobotPosition(run_id=run.id, book="ia", asset="SOL", qty=4e-7, avg_cost_usd=100.0)
    )
    session.commit()
    engine.run_cycle(session, client, now=NOW)  # SOL baissier : sortie
    assert not [b for b in client.placed if b["side"] == "sell"]
    assert session.get(AutobotPosition, (run.id, "ia", "SOL")) is None
    row = session.execute(
        select(AutobotOrder).where(AutobotOrder.asset == "SOL", AutobotOrder.action == "sell")
    ).scalar_one()
    assert row.status == "blocked" and row.rule == "dust"
    # passage suivant : plus de position, plus de tentative
    engine.run_cycle(session, client, now=NOW + timedelta(hours=1))
    n = session.execute(
        select(AutobotOrder).where(AutobotOrder.asset == "SOL", AutobotOrder.action == "sell")
    ).all()
    assert len(n) == 1


def test_blocked_orders_do_not_count_toward_runaway_guard(
    session: Session, market_snapshot: None, small_universe: None
) -> None:
    client = FakeLive()
    run = engine.start_live_run(session, client, 200.0, now=NOW)
    for i in range(90):
        session.add(
            AutobotOrder(
                run_id=run.id,
                book="ia",
                ts=NOW - timedelta(minutes=30, seconds=i),
                mode="live",
                action="sell",
                asset="NMR",
                qty=0.0,
                price_usd=10.0,
                amount_usd=0.0,
                rule="exit",
                status="blocked",
                error="Quantite 0.000000 NMR sous le minimum de la paire (0.000001)",
            )
        )
    session.commit()
    report = engine.run_cycle(session, client, now=NOW)
    assert "runaway_day" not in report["breakers"] and run.status == "running"
