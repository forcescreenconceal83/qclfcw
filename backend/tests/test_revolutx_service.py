# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Service et routes Revolut X avec un faux compte (aucun appel reseau)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Candidate
from app.models.revolutx import RevolutXOrder
from app.revolutx import service
from app.revolutx.client import WEEK_MS

DAY = 86_400_000
NOW = int(datetime(2026, 9, 13, 12, tzinfo=UTC).timestamp() * 1000)


def daily(closes: list[float], end_ms: int) -> list[dict[str, Any]]:
    first = (end_ms // DAY) * DAY - DAY * len(closes)
    return [
        {
            "start": first + i * DAY,
            "open": str(c),
            "high": str(c * 1.001),
            "low": str(c * 0.999),
            "close": str(c),
            "volume": "1",
        }
        for i, c in enumerate(closes)
    ]


class FakeRevolutX:
    def __init__(self) -> None:
        self.order_calls: list[tuple[int, int]] = []
        self.detail_calls: list[str] = []
        self.candle_calls: list[tuple[str, int, int]] = []
        self.placed: list[dict[str, Any]] = []
        self.tx_calls: list[tuple[int, int]] = []
        self.transactions: list[dict[str, Any]] = [
            {
                "id": "t1",
                "type": "receive",
                "status": "completed",
                "created_date": NOW - 40 * DAY,
                "destination": {"amount": "2000", "currency": "EUR"},
            },
            {
                "id": "t2",
                "type": "send",
                "status": "completed",
                "created_date": NOW - 1 * DAY,
                "source": {"amount": "100", "currency": "USD"},
            },
            {
                "id": "t3",
                "type": "reward",
                "status": "completed",
                "created_date": NOW - 3 * DAY,
                "destination": {"amount": "0.5", "currency": "SOL"},
            },
        ]
        up = [100.0 * 1.01**i for i in range(200)]
        down = [300.0 * 0.99**i for i in range(200)]
        self.series = {
            "BTC/USD": up,
            "BTC/EUR": [c / 1.1 for c in up],
            "SOL/USD": down,
            "ETH/EUR": up,
        }
        self.orders: list[dict[str, Any]] = [
            {
                "id": "o1",
                "symbol": "SOL/USD",
                "side": "buy",
                "type": "market",
                "status": "filled",
                "filled_quantity": "10",
                "average_fill_price": "250",
                "filled_amount": "2500",
                "created_date": NOW - 30 * DAY,
                "updated_date": NOW - 30 * DAY,
            },
            {
                "id": "o2",
                "symbol": "SOL/USD",
                "side": "sell",
                "type": "limit",
                "status": "filled",
                "filled_quantity": "5",
                "average_fill_price": "200",
                "created_date": NOW - 2 * DAY,
                "updated_date": NOW - 2 * DAY,
            },
            {
                "id": "o3",
                "symbol": "BTC/USD",
                "side": "buy",
                "type": "limit",
                "status": "cancelled",
                "filled_quantity": "0",
                "created_date": NOW - 3 * DAY,
                "updated_date": NOW - 3 * DAY,
            },
        ]

    def balances(self) -> list[dict[str, Any]]:
        return [
            {"currency": "USD", "available": "1000", "reserved": "0", "total": "1000"},
            {"currency": "EUR", "available": "100", "reserved": "0", "total": "100"},
            {"currency": "SOL", "available": "5", "reserved": "0", "total": "5"},
            {"currency": "DOGE", "available": "10", "reserved": "0", "total": "10"},
        ]

    def pairs(self) -> dict[str, dict[str, Any]]:
        rule = {
            "status": "active",
            "base_step": "0.0001",
            "quote_step": "0.01",
            "min_order_size": "0.0001",
            "min_order_size_quote": "1",
        }
        return {s: dict(rule) for s in ("BTC/USD", "SOL/USD", "ETH/EUR", "BTC/EUR")}

    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        def t(sym: str, mid: float, qv: float) -> dict[str, Any]:
            return {
                "symbol": sym,
                "bid": str(mid * 0.999),
                "ask": str(mid * 1.001),
                "mid": str(mid),
                "last_price": str(mid),
                "quote_volume_24h": str(qv),
            }

        return [
            t("BTC/USD", self.series["BTC/USD"][-1], 5e6),
            t("BTC/EUR", self.series["BTC/USD"][-1] / 1.1, 1e6),
            t("SOL/USD", self.series["SOL/USD"][-1], 2e6),
            t("ETH/EUR", self.series["ETH/EUR"][-1], 1e6),
        ]

    def candles(self, symbol: str, interval: int, since: int, until: int) -> list[dict[str, Any]]:
        self.candle_calls.append((symbol, since, until))
        rows = daily(self.series.get(symbol, []), NOW)
        return [c for c in rows if since <= c["start"] <= until]

    def iter_transactions(self, start_date: int, end_date: int) -> Iterator[dict[str, Any]]:
        assert end_date - start_date <= 30 * DAY
        self.tx_calls.append((start_date, end_date))
        for t in self.transactions:
            if start_date <= int(t["created_date"]) < end_date:
                yield t

    def iter_historical_orders(self, start_date: int, end_date: int) -> Iterator[dict[str, Any]]:
        assert end_date - start_date <= WEEK_MS
        self.order_calls.append((start_date, end_date))
        for o in self.orders:
            if start_date <= int(o["updated_date"]) < end_date:
                yield o

    def currencies(self) -> dict[str, dict[str, Any]]:
        return {
            "BTC": {"name": "Bitcoin"},
            "SOL": {"name": "Solana"},
            "ETH": {"name": "Ethereum"},
        }

    def place_order(self, body: dict[str, Any]) -> dict[str, Any]:
        self.placed.append(body)
        return {
            "venue_order_id": f"v{len(self.placed)}",
            "client_order_id": body["client_order_id"],
            "state": "filled",
        }

    def close(self) -> None:
        return None

    def order(self, venue_order_id: str) -> dict[str, Any]:
        self.detail_calls.append(venue_order_id)
        return {"id": venue_order_id, "total_fee": "1.5", "fee_currency": "USD"}


def no_sleep(_: float) -> None:
    return None


def test_sync_orders_windows_backfill_and_fees(session: Session) -> None:
    fake = FakeRevolutX()
    report = service.sync_orders(session, fake, now=NOW, backfill_weeks=10, sleep=no_sleep)
    assert all(e - s <= WEEK_MS for s, e in fake.order_calls)
    assert report["backfill_weeks"] == 10
    ids = set(session.execute(select(RevolutXOrder.id)).scalars())
    assert ids == {"o1", "o2"}  # o3 sans execution ignore
    assert service.fetch_fees(session, fake, sleep=no_sleep) == 2
    assert service.fetch_fees(session, fake, sleep=no_sleep) == 0
    # passage suivant : incremental seulement depuis la derniere synchro
    fake.order_calls.clear()
    service.sync_orders(session, fake, now=NOW + DAY, backfill_weeks=0, sleep=no_sleep)
    assert fake.order_calls == [(NOW - DAY, NOW + DAY)]


def test_backfill_stops_at_earliest(session: Session) -> None:
    fake = FakeRevolutX()
    service.sync_orders(session, fake, now=NOW, backfill_weeks=None, sleep=no_sleep)
    st = service.sync_state(session)
    assert st.backfill_done and st.backfill_from_ms == service.EARLIEST_MS


def test_compute_snapshot_end_to_end(session: Session) -> None:
    fake = FakeRevolutX()
    service.sync_orders(session, fake, now=NOW, backfill_weeks=5, sleep=no_sleep)
    service.fetch_fees(session, fake, sleep=no_sleep)
    session.add(
        Candidate(token="ETH", chain="eth", contract="0x1", source="test", status="approved")
    )
    session.flush()
    snap = service.compute_snapshot(
        session,
        fake,
        get_settings(),
        now=NOW,
        funding_fn=lambda assets: {},
        sentiment={},
        fear_greed_fn=lambda: None,
    )
    payload = json.loads(snap.payload_json)
    assert payload["advice_only"] is True
    rates = payload["rates_usd"]
    assert rates["EUR"] == pytest.approx(1.1)

    wallet = {w["asset"]: w for w in payload["wallet"]}
    sol_price = fake.series["SOL/USD"][-1]
    assert wallet["SOL"]["value_usd"] == pytest.approx(5 * sol_price)
    assert wallet["SOL"]["avg_cost_usd"] == pytest.approx(250.0 + 1.5 / 10)
    assert "DOGE" in payload["unpriced_balances"]

    recs = {(r["action"], r["asset"]): r for r in payload["recommendations"]}
    # SOL en tendance baissiere et en perte : vente
    assert ("sell", "SOL") in recs
    assert recs[("sell", "SOL")]["rule"] in {"hard_stop", "stop_loss", "trend_exit"}
    # BTC haussier : achat, avec inputs stockes
    assert ("buy", "BTC") in recs
    assert recs[("buy", "BTC")]["inputs"]["score"] == pytest.approx(1.0)

    stats = payload["stats"]
    assert stats["n_trades"] == 2 and stats["losses"] == 1
    assert stats["realized_pnl_usd"] == pytest.approx(5 * 200 - 1.5 - 5 * 250.15)
    assert snap.total_value_usd == pytest.approx(1000 + 110 + 5 * sol_price)
    engines = {e["id"] for e in payload["engines"]}
    assert {"spot_advisor", "core", "veille", "satellite", "risk", "freqtrade"} <= engines


def test_kill_switch_blocks_buys_in_snapshot(session: Session) -> None:
    from app.risk.killswitch import activate

    activate(session, "test")
    session.flush()
    fake = FakeRevolutX()
    snap = service.compute_snapshot(
        session,
        fake,
        get_settings(),
        now=NOW,
        funding_fn=lambda assets: {},
        sentiment={},
        fear_greed_fn=lambda: None,
    )
    payload = json.loads(snap.payload_json)
    assert all(r["action"] == "sell" for r in payload["recommendations"])


def test_routes_overview_refresh_trades(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = get_settings()
    body = client.get("/revolutx/overview").json()
    assert body["configured"] is False and body["payload"] is None
    assert client.post("/revolutx/refresh").status_code == 409

    fake = FakeRevolutX()
    monkeypatch.setattr(s, "revolutx_api_key", "k")
    monkeypatch.setattr(s, "revolutx_private_key", "p")
    monkeypatch.setattr(service, "build_client", lambda settings=None: fake)
    monkeypatch.setattr(service, "start_full_sync_thread", lambda: True)
    monkeypatch.setattr(service, "bybit_funding", lambda assets: {})
    monkeypatch.setattr(service, "latest_fear_greed", lambda: None)
    # horloge figee sur la date des donnees factices (le test ne depend pas du jour)
    monkeypatch.setattr(service, "now_ms", lambda: NOW)
    res = client.post("/revolutx/refresh")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["configured"] is True and body["payload"]["recommendations"]
    trades = client.get("/revolutx/trades").json()
    assert [t["id"] for t in trades][:1] == ["o2"]
    # rafraichissement rapide : semaine courante seulement, l'achat d'origine n'est pas encore
    # importe (remontee en arriere-plan), la vente est donc sans prix de revient
    assert trades[0]["realized_pnl_usd"] is None and trades[0]["unmatched_qty"] == 5
    assert len(client.get("/revolutx/equity").json()) == 1
    assert client.get("/revolutx/status").json()["configured"] is True


def test_sync_transactions_windows_and_backfill(session: Session) -> None:
    fake = FakeRevolutX()
    service.sync_transactions(session, fake, now=NOW, backfill_windows=None, sleep=no_sleep)
    st = service.sync_state(session)
    assert st.tx_backfill_done and st.tx_backfill_from_ms == service.TX_EARLIEST_MS
    assert all(e - s <= 30 * DAY for s, e in fake.tx_calls)
    assert {t["id"] for t in service.transaction_dicts(session)} == {"t1", "t2", "t3"}
    fake.tx_calls.clear()
    service.sync_transactions(session, fake, now=NOW + DAY, backfill_windows=0, sleep=no_sleep)
    assert fake.tx_calls == [(NOW - DAY, NOW + DAY)]


def test_candle_store_fetches_only_missing_days(session: Session) -> None:
    fake = FakeRevolutX()
    first = service.daily_candles(session, fake, "BTC/USD", NOW)
    assert len(first) == 200 and fake.candle_calls
    fake.candle_calls.clear()
    again = service.daily_candles(session, fake, "BTC/USD", NOW)
    assert again == first and fake.candle_calls == []
    # le lendemain : une seule lecture de la journee cloturee manquante
    service.daily_candles(session, fake, "BTC/USD", NOW + DAY)
    assert len(fake.candle_calls) == 1 and fake.candle_calls[0][1] == (NOW // DAY) * DAY


def test_profit_block_excludes_transfers(session: Session) -> None:
    fake = FakeRevolutX()
    service.sync_orders(session, fake, now=NOW, backfill_weeks=6, sleep=no_sleep)
    service.sync_transactions(session, fake, now=NOW, backfill_windows=2, sleep=no_sleep)
    service.fetch_fees(session, fake, sleep=no_sleep)
    snap = service.compute_snapshot(
        session,
        fake,
        get_settings(),
        now=NOW,
        funding_fn=lambda assets: {},
        sentiment={},
        fear_greed_fn=lambda: None,
    )
    profit = json.loads(snap.payload_json)["profit"]
    kpi = profit["kpi"]
    rates = json.loads(snap.payload_json)["rates_usd"]
    assert kpi["money_in_by_currency"] == {
        "EUR": pytest.approx(2000.0),
        "USD": pytest.approx(-100.0),
    }
    assert kpi["money_in_usd"] == pytest.approx(2000 * 1.1 - 100)
    assert kpi["spot_value_usd"] == pytest.approx(snap.total_value_usd)
    assert kpi["profit_usd"] == pytest.approx(snap.total_value_usd - kpi["money_in_usd"])
    parts = kpi["trading_profit_usd"] + kpi["staking_value_usd"] + kpi["other_usd"]
    assert parts == pytest.approx(kpi["profit_usd"])
    series = profit["series"]
    assert series[0]["date"] == "2026-08-14"  # jour du premier ordre, pas du premier transfert
    # trading pur : cumul = realise + latent des lots achetes (independant des transferts)
    stats = json.loads(snap.payload_json)["stats"]
    sol_now = fake.series["SOL/USD"][-1]
    lot_unrealized = 5 * (sol_now - 250.15)
    assert series[-1]["cumulative_usd"] == pytest.approx(stats["realized_pnl_usd"] + lot_unrealized)
    assert kpi["staking_value_usd"] == pytest.approx(0.5 * sol_now)
    assert rates["EUR"] == pytest.approx(1.1)


def _configured_app(monkeypatch: pytest.MonkeyPatch, fake: FakeRevolutX) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "revolutx_api_key", "k")
    monkeypatch.setattr(s, "revolutx_private_key", "p")
    monkeypatch.setattr(service, "build_client", lambda settings=None: fake)
    monkeypatch.setattr(service, "start_full_sync_thread", lambda: True)
    monkeypatch.setattr(service, "bybit_funding", lambda assets: {})
    monkeypatch.setattr(service, "latest_fear_greed", lambda: None)


def test_execute_preview_blocks_until_enabled_then_sends_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.models import Order, RiskEvent
    from app.models.revolutx import RevolutXExecution

    fake = FakeRevolutX()
    _configured_app(monkeypatch, fake)
    s = get_settings()
    monkeypatch.setattr(s, "revolutx_execution_enabled", False)
    overview = client.post("/revolutx/refresh").json()
    snap_id = overview["snapshot_id"]
    sell = next(r for r in overview["payload"]["recommendations"] if r["action"] == "sell")
    req = {"snapshot_id": snap_id, "action": "sell", "asset": sell["asset"]}

    preview = client.post("/revolutx/execute/preview", json=req).json()
    assert preview["allowed"] is False
    assert any("Configuration" in b for b in preview["blockers"])
    assert preview["symbol"] == "SOL/USD" and preview["base_size"] == "5.0000"
    refused = client.post(
        "/revolutx/execute", json={**req, "confirm_amount_usd": sell["amount_usd"]}
    )
    assert refused.status_code == 409 and fake.placed == []

    monkeypatch.setattr(s, "revolutx_execution_enabled", True)
    assert client.post("/revolutx/execute", json=req).status_code == 400  # sans confirmation
    ok = client.post("/revolutx/execute", json={**req, "confirm_amount_usd": sell["amount_usd"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["state"] == "filled"
    (body,) = fake.placed
    assert body["symbol"] == "SOL-USD" and body["side"] == "sell"
    again = client.post("/revolutx/execute", json={**req, "confirm_amount_usd": sell["amount_usd"]})
    assert again.status_code == 409 and len(fake.placed) == 1
    assert client.post("/revolutx/execute/preview", json=req).json()["already_sent"] is True

    from app.core.db import session_scope

    with session_scope() as db:
        row = db.execute(select(RevolutXExecution)).scalar_one()
        assert row.venue_order_id == "v1" and json.loads(row.inputs_json)
        order = db.execute(select(Order).where(Order.engine == "revolutx")).scalar_one()
        assert json.loads(order.details_json)["recommendation"]["asset"] == "SOL"
        types = set(db.execute(select(RiskEvent.type)).scalars())
        assert "revolutx_order_sent" in types
    listed = client.get("/revolutx/executions").json()
    assert listed[0]["status"] == "filled"


def test_execute_rejects_stale_snapshot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeRevolutX()
    _configured_app(monkeypatch, fake)
    monkeypatch.setattr(get_settings(), "revolutx_execution_enabled", True)
    first = client.post("/revolutx/refresh").json()
    client.post("/revolutx/refresh")
    rec = first["payload"]["recommendations"][0]
    res = client.post(
        "/revolutx/execute",
        json={
            "snapshot_id": first["snapshot_id"],
            "action": rec["action"],
            "asset": rec["asset"],
            "confirm_amount_usd": rec["amount_usd"],
        },
    )
    assert res.status_code == 409 and "dernier" in res.json()["detail"]
    assert fake.placed == []


def test_explain_route_caches_and_leaves_recommendation_unchanged(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import base as agents_base
    from app.agents.base import LlmClient, RawResponse
    from app.core.config import Settings

    class T:
        calls = 0

        def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
            T.calls += 1
            body = {
                "summary": "Sortie coherente",
                "risks": ["rebond"],
                "news_considered": ["titre invente"],
                "coherence": "prudence",
                "why": "w",
            }
            return RawResponse(text=json.dumps(body), input_tokens=10, output_tokens=10)

    fake = FakeRevolutX()
    _configured_app(monkeypatch, fake)
    overview = client.post("/revolutx/refresh").json()
    rec = overview["payload"]["recommendations"][0]
    req = {"snapshot_id": overview["snapshot_id"], "action": rec["action"], "asset": rec["asset"]}

    agents_base.set_llm(LlmClient(Settings(_env_file=None, openai_api_key=""), transport=None))
    assert client.post("/revolutx/explain", json=req).status_code == 409  # sans cle

    agents_base.set_llm(LlmClient(Settings(_env_file=None, llm_daily_budget_usd=5), transport=T()))
    try:
        first = client.post("/revolutx/explain", json=req).json()
        assert first["coherence"] == "prudence" and first["cached"] is False
        assert first["news_considered"] == []  # titre non fourni : filtre
        second = client.post("/revolutx/explain", json=req).json()
        assert second["cached"] is True and T.calls == 1
        after = client.get("/revolutx/overview").json()["payload"]["recommendations"][0]
        assert after["amount_usd"] == rec["amount_usd"]
    finally:
        agents_base.set_llm(None)


def test_execute_partial_percentage(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeRevolutX()
    _configured_app(monkeypatch, fake)
    monkeypatch.setattr(get_settings(), "revolutx_execution_enabled", True)
    overview = client.post("/revolutx/refresh").json()
    sell = next(r for r in overview["payload"]["recommendations"] if r["action"] == "sell")
    req = {
        "snapshot_id": overview["snapshot_id"],
        "action": "sell",
        "asset": "SOL",
        "fraction": 0.5,
    }
    preview = client.post("/revolutx/execute/preview", json=req).json()
    assert preview["fraction"] == 0.5 and preview["base_size"] == "2.5000"
    half = round(sell["amount_usd"] * 0.5, 2)
    wrong = client.post("/revolutx/execute", json={**req, "confirm_amount_usd": sell["amount_usd"]})
    assert wrong.status_code == 409 and fake.placed == []
    ok = client.post("/revolutx/execute", json={**req, "confirm_amount_usd": half})
    assert ok.status_code == 200, ok.text
    assert fake.placed[0]["order_configuration"] == {"market": {"base_size": "2.5000"}}
    assert client.get("/revolutx/executions").json()[0]["fraction"] == 0.5


def test_candle_volume_is_stored_and_backfilled_once(session: Session) -> None:
    from app.models.revolutx import RevolutXCandle

    fake = FakeRevolutX()
    service.daily_candles(session, fake, "BTC/USD", NOW)
    # simule des bougies anciennes sans volume
    for row in session.execute(select(RevolutXCandle)).scalars():
        row.volume = None
    session.flush()
    fake.candle_calls.clear()
    service.daily_candles(session, fake, "BTC/USD", NOW)
    assert len(fake.candle_calls) == 1  # relecture des 31 derniers jours
    vols = service.daily_volumes(session, "BTC/USD", (NOW // DAY) * DAY - 31 * DAY)
    assert vols and all(v == 1.0 for _, v in vols)
    fake.candle_calls.clear()
    service.daily_candles(session, fake, "BTC/USD", NOW)
    assert fake.candle_calls == []


class OpportunityFake(FakeRevolutX):
    def __init__(self) -> None:
        super().__init__()
        self.series["PENDLE/USD"] = [2.0 * 1.02**i for i in range(200)]

    def pairs(self) -> dict[str, dict[str, Any]]:
        out = super().pairs()
        out["PENDLE/USD"] = dict(out["BTC/USD"])
        return out

    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        mid = self.series["PENDLE/USD"][-1]
        extra = {
            "symbol": "PENDLE/USD",
            "bid": str(mid * 0.999),
            "ask": str(mid * 1.001),
            "mid": str(mid),
            "last_price": str(mid),
            "quote_volume_24h": "900000",
        }
        return [*super().tickers(symbols), extra]


def test_opportunity_selected_recommended_and_studied(session: Session) -> None:
    from app.agents import base as agents_base
    from app.agents.base import LlmClient, RawResponse
    from app.core.config import Settings
    from app.models.revolutx import OpportunityStudy
    from app.research.types import AssetResearch

    fake = OpportunityFake()
    session.add(
        OpportunityStudy(
            asset="PENDLE",
            ts=service._ms_to_dt(NOW - 3_600_000),
            potential=80.0,
            confidence=0.8,
            thesis="Rendements tokenises en hausse",
            catalysts_json=json.dumps(
                [{"fact": "Listing Coinbase", "source": "coinbase", "tier": "exchange"}]
            ),
            risks_json=json.dumps(["unlocks"]),
        )
    )
    session.flush()
    research = {
        "PENDLE": AssetResearch(
            asset="PENDLE",
            name="Pendle",
            market_cap_usd=900e6,
            market_cap_rank=120,
            tvl_change_30d=0.3,
            fees_change_30d=0.2,
            dev_commits_4w=60,
            unlock_known=True,
            unlock_next_30d_pct=0.0,
            listings_30d=("coinbase",),
        )
    }
    snap = service.compute_snapshot(
        session,
        fake,
        get_settings(),
        now=NOW,
        funding_fn=lambda assets: {},
        sentiment={},
        fear_greed_fn=lambda: None,
        research_fn=lambda s, assets, now: research,
    )
    payload = json.loads(snap.payload_json)
    opp = payload["opportunities"]
    top = opp["candidates"][0]
    assert top["asset"] == "PENDLE" and top["selected"] and top["filters_passed"]
    assert top["catalysts"][0]["source"] == "coinbase" and top["recommended"]
    rec = next(r for r in payload["recommendations"] if r["asset"] == "PENDLE")
    assert rec["rule"] == "opportunity_buy"
    assert 0 < rec["amount_usd"] <= 0.02 * snap.total_value_usd + 0.01
    assert "PENDLE" in payload["asset_names"]
    ids = {s["id"]: s for s in opp["sources"]}
    assert ids["cryptopanic"]["status"] == "missing_key"
    assert ids["social"]["status"] == "unavailable"

    class T:
        users: list[str] = []

        def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
            T.users.append(user)
            return RawResponse(text=json.dumps({"assets": []}), input_tokens=1, output_tokens=1)

    monkey_research = {"PENDLE": research["PENDLE"]}
    agents_base.set_llm(LlmClient(Settings(_env_file=None, llm_daily_budget_usd=5), transport=T()))
    try:
        orig = service.asset_research
        service.asset_research = lambda s, a, n: monkey_research  # type: ignore[assignment]
        # etude recente (moins de 12 h) : pas de nouvel appel
        report = service.opportunity_study_pass(session, now=service._ms_to_dt(NOW))
        assert report["skipped"] is True and T.users == []
        later = service.opportunity_study_pass(session, now=service._ms_to_dt(NOW + 13 * 3_600_000))
        assert later["skipped"] is False and len(T.users) == 1
        sent = json.loads(T.users[0])["assets"][0]
        assert sent["asset"] == "PENDLE" and sent["market"]["market_cap_usd"] == 900e6
    finally:
        service.asset_research = orig  # type: ignore[assignment]
        agents_base.set_llm(None)


def test_manual_opportunity_buy_and_sell(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-026 : achat hors conseil d'un candidat qui passe les filtres, jamais d'un rejete."""
    from app.core.db import session_scope
    from app.models import RevolutXSnapshot
    from app.models.revolutx import RevolutXExecution

    fake = FakeRevolutX()
    _configured_app(monkeypatch, fake)
    s = get_settings()
    monkeypatch.setattr(s, "revolutx_execution_enabled", True)
    sol = next(float(t["mid"]) for t in fake.tickers() if t["symbol"] == "SOL/USD")
    payload = {
        "summary": {"total_value_usd": 2000.0},
        "recommendations": [],
        "wallet": [{"asset": "SOL", "qty": 5.0, "value_usd": 5 * sol, "price_usd": sol}],
        "opportunities": {
            "candidates": [
                {
                    "asset": "SOL",
                    "price_usd": sol,
                    "filters_passed": True,
                    "recommended": False,
                    "total_score": 12.0,
                    "checks": [],
                },
                {
                    "asset": "BTC",
                    "price_usd": 60000.0,
                    "filters_passed": False,
                    "recommended": False,
                    "total_score": 5.0,
                    "checks": [{"name": "market_cap", "passed": False}],
                },
            ],
            "pocket": {"held_alt_weight": 0.05, "pocket_max": 0.06, "weight": 0.02, "max_picks": 3},
            "params": {},
        },
    }
    with session_scope() as db:
        snap = RevolutXSnapshot(
            ts=datetime.now(UTC),
            total_value_usd=2000.0,
            cash_usd=1000.0,
            invested_usd=1000.0,
            n_recommendations=0,
            params_version=1,
            payload_json=json.dumps(payload),
        )
        db.add(snap)
        db.flush()
        snap_id = snap.id

    base = {"snapshot_id": snap_id, "source": "manual_opportunity"}
    buy = {**base, "action": "buy", "asset": "SOL", "amount_usd": 30.0, "intent_id": "i-1"}
    preview = client.post("/revolutx/execute/preview", json=buy).json()
    assert preview["allowed"] is True, preview["blockers"]
    assert any("Hors conseil" in w for w in preview["warnings"])
    assert any("poche" in w for w in preview["warnings"])
    assert preview["source"] == "manual_opportunity"

    rejected = client.post(
        "/revolutx/execute/preview",
        json={**base, "action": "buy", "asset": "BTC", "amount_usd": 30.0, "intent_id": "i-2"},
    ).json()
    assert rejected["allowed"] is False and "filtre dur" in rejected["blockers"][0]

    no_ticker = client.post("/revolutx/execute", json={**buy, "confirm_amount_usd": 30.0})
    assert no_ticker.status_code == 400 and fake.placed == []
    ok = client.post(
        "/revolutx/execute", json={**buy, "confirm_amount_usd": 30.0, "confirm_asset": "sol"}
    )
    assert ok.status_code == 200, ok.text
    replay = client.post(
        "/revolutx/execute", json={**buy, "confirm_amount_usd": 30.0, "confirm_asset": "SOL"}
    )
    assert replay.status_code == 409 and len(fake.placed) == 1
    second = client.post(
        "/revolutx/execute",
        json={**buy, "intent_id": "i-3", "confirm_amount_usd": 30.0, "confirm_asset": "SOL"},
    )
    assert second.status_code == 200 and len(fake.placed) == 2
    assert fake.placed[0]["client_order_id"] != fake.placed[1]["client_order_id"]

    sell = {**base, "action": "sell", "asset": "SOL", "intent_id": "i-4", "fraction": 0.5}
    plan = client.post("/revolutx/execute/preview", json=sell).json()
    assert plan["allowed"] is True and plan["base_size"] == "2.5000"

    with session_scope() as db:
        rows = list(db.execute(select(RevolutXExecution)).scalars())
        assert {r.source for r in rows} == {"manual_opportunity"}
        assert json.loads(rows[0].inputs_json)["decided_by"] == "human"
