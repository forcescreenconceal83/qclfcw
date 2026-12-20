# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, RawResponse
from app.core import notify
from app.core.config import Settings
from app.models import Candidate, LlmCall, Order, Position
from app.risk import killswitch
from app.satellite.enrich import enrich_and_filter
from app.satellite.executor import SatelliteEngine, mark_pending
from app.satellite.rules import SatelliteParams
from app.satellite.scoring import score_candidate
from app.satellite.sourcing import (
    Http,
    TokenSheet,
    parse_symbols,
    run_sourcing,
    upsert_sheets,
)

NOW = datetime(2026, 9, 13, 12, tzinfo=UTC)
SETTINGS = Settings(
    _env_file=None,
    dexscreener_api_url="http://dex",
    goplus_api_url="http://gp",
    coingecko_api_url="http://cg",
    initial_capital_usd=10_000.0,
)


def dex_pair(
    addr: str, liq: float, vol: float, created_ms: int, price: float = 2.0
) -> dict[str, object]:
    return {
        "chainId": "base",
        "dexId": "uniswap",
        "url": f"https://dexscreener.com/base/{addr}",
        "pairAddress": "0xpair",
        "baseToken": {"address": addr, "symbol": "NEW", "name": "New Token"},
        "priceUsd": str(price),
        "liquidity": {"usd": liq},
        "volume": {"h24": vol},
        "fdv": 5_000_000,
        "pairCreatedAt": created_ms,
    }


def make_http(
    addr: str,
    *,
    liq: float = 800_000.0,
    vol: float = 300_000.0,
    age_days: int = 10,
    verified: str = "1",
    mintable: str = "0",
    top10: float = 30.0,
) -> Http:
    created = int((NOW - timedelta(days=age_days)).timestamp() * 1000)

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.startswith("http://dex/token-profiles/latest/v1"):
            return httpx.Response(200, json=[{"chainId": "base", "tokenAddress": addr}])
        if url.startswith("http://dex/token-boosts/latest/v1"):
            return httpx.Response(200, json=[])
        if url.startswith(f"http://dex/tokens/v1/base/{addr}"):
            return httpx.Response(200, json=[dex_pair(addr, liq, vol, created)])
        if url.startswith("http://cg/"):
            return httpx.Response(401, json={"error": "key"})
        if url.startswith("http://gp/token_security/8453"):
            return httpx.Response(
                200,
                json={
                    "result": {
                        addr.lower(): {
                            "is_open_source": verified,
                            "is_mintable": mintable,
                            "holders": [{"percent": str(top10 / 100 / 10)} for _ in range(10)],
                        }
                    }
                },
            )
        if "binance.com" in url:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "catalogs": [
                            {
                                "articles": [
                                    {
                                        "title": "Binance Will List New Token (NEW)",
                                        "code": "abc",
                                        "releaseDate": int(NOW.timestamp() * 1000) - 86_400_000,
                                    }
                                ]
                            }
                        ]
                    }
                },
            )
        if "okx.com" in url or "bybit.com" in url:
            return httpx.Response(500)
        return httpx.Response(404)

    return Http(httpx.Client(transport=httpx.MockTransport(handler)))


def test_parse_symbols() -> None:
    assert parse_symbols("Binance Will List Foo (FOO) and Bar (BAR) with USDT (USDT)") == (
        "FOO",
        "BAR",
    )


def test_sourcing_creates_candidate_with_cex_listing(session: Session) -> None:
    addr = "0xABC"
    report = run_sourcing(session, SETTINGS, make_http(addr))
    assert report["created"] == 1 and report["news"] == 1
    c = session.execute(select(Candidate)).scalar_one()
    assert c.token == "NEW" and c.chain == "base" and c.status == "sourced"
    market = json.loads(c.market_json)
    assert market["liquidity_usd"] == 800_000.0 and market["cex_listing"]["exchange"] == "binance"
    # idempotent : 2e passage = update, pas de doublon
    report = run_sourcing(session, SETTINGS, make_http(addr))
    assert report["created"] == 0 and report["updated"] == 1 and report["news"] == 0


def test_upsert_merges_sources(session: Session) -> None:
    s1 = TokenSheet("AAA", "A", "base", "0x1", "dexscreener", market={"liquidity_usd": 1.0})
    s2 = TokenSheet("AAA", "A", "base", "0x1", "coingecko", market={"fdv_usd": 2.0})
    upsert_sheets(session, [s1, s2], [])
    c = session.execute(select(Candidate)).scalar_one()
    assert json.loads(c.sources_json) == ["coingecko", "dexscreener"]
    assert json.loads(c.market_json) == {"liquidity_usd": 1.0, "fdv_usd": 2.0}


def test_enrich_and_filter_green_then_red(session: Session) -> None:
    addr = "0xABC"
    run_sourcing(session, SETTINGS, make_http(addr))
    c = session.execute(select(Candidate)).scalar_one()
    assert enrich_and_filter(session, c, make_http(addr), SETTINGS, now=NOW) is True
    assert c.status == "filtered" and c.filters_passed is True
    checks = json.loads(c.filters_json or "{}")["checks"]
    assert all(ch["passed"] for ch in checks)
    assert enrich_and_filter(session, c, make_http(addr, mintable="1"), SETTINGS, now=NOW) is False
    assert c.status == "rejected"
    failed = [ch["name"] for ch in json.loads(c.filters_json or "{}")["checks"] if not ch["passed"]]
    assert failed == ["contract"]


class FakeTransport:
    def __init__(self, text: str) -> None:
        self.text = text

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        return RawResponse(text=self.text, input_tokens=500, output_tokens=200, model=model)


GOOD_SCORE = json.dumps(
    {
        "score": 78,
        "summary": "Equipe connue, traction reelle.",
        "team": 80,
        "backers": 70,
        "utility": 75,
        "traction": 80,
        "news_coherence": 70,
        "shill_signals": 85,
        "comments": {"team": "ok"},
        "risks": ["concentration"],
    }
)


def _scored_candidate(session: Session, score_text: str = GOOD_SCORE) -> Candidate:
    addr = "0xABC"
    run_sourcing(session, SETTINGS, make_http(addr))
    c = session.execute(select(Candidate)).scalar_one()
    enrich_and_filter(session, c, make_http(addr), SETTINGS, now=NOW)
    llm = LlmClient(SETTINGS, transport=FakeTransport(score_text))
    score_candidate(session, c, llm)
    return c


def test_scoring_logs_llm_call_and_marks_pending(session: Session) -> None:
    c = _scored_candidate(session)
    assert c.llm_score == 78.0
    call = session.execute(select(LlmCall)).scalar_one()
    assert call.agent == "satellite_scoring" and call.ok and call.cost_usd > 0
    assert mark_pending(c, SatelliteParams(), NOW) is True
    assert c.status == "pending_approval"
    assert c.approval_expires_at == NOW + timedelta(hours=24)


def test_scoring_invalid_json_is_logged_and_not_applied(session: Session) -> None:
    c = _scored_candidate(session, "pas du json")
    assert c.llm_score is None
    call = session.execute(select(LlmCall)).scalar_one()
    assert call.ok is False and call.error


def test_low_score_stays_scored(session: Session) -> None:
    low = json.loads(GOOD_SCORE)
    low["score"] = 55
    c = _scored_candidate(session, json.dumps(low))
    assert mark_pending(c, SatelliteParams(), NOW) is False and c.status == "scored"


def test_no_llm_key_skips_scoring(session: Session) -> None:
    addr = "0xABC"
    run_sourcing(session, SETTINGS, make_http(addr))
    c = session.execute(select(Candidate)).scalar_one()
    assert score_candidate(session, c, LlmClient(SETTINGS)) is None
    assert session.execute(select(LlmCall)).scalar_one_or_none() is None


def _engine(session: Session) -> SatelliteEngine:
    return SatelliteEngine(SatelliteParams(), 10_000.0, 1_000.0).bind(session)


def test_kill_switch_blocks_satellite_entries(session: Session) -> None:
    c = _scored_candidate(session)
    mark_pending(c, SatelliteParams(), NOW)
    c.status = "approved"
    c.approved_at = NOW
    session.flush()
    killswitch.activate(session, "test")
    done = _engine(session).enter_approved(NOW)
    assert done == [{"candidate": c.id, "action": "skipped", "reason": "kill_switch"}]
    assert session.execute(select(Position)).scalar_one_or_none() is None
    assert c.status == "approved"


def test_approve_then_enter_then_exit_flow(session: Session, client: TestClient) -> None:
    notify.set_notifier(notify.NullNotifier())
    c = _scored_candidate(session)
    # l'API compare l'expiration a l'heure reelle : fenetre ouverte maintenant, pas a NOW
    mark_pending(c, SatelliteParams())
    session.commit()
    r = client.post(f"/candidates/{c.id}/approve", json={"by": "owner"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    eng = _engine(session)
    session.expire_all()
    done = eng.enter_approved(NOW)
    assert done[0]["action"] == "entered"
    pos = session.execute(select(Position).where(Position.engine == "satellite")).scalar_one()
    # 2 % de 10 000 = 200 USD, prix 2.0, slippage 200/800k
    assert abs(pos.qty * pos.entry_price - 200.0) < 0.5
    inputs = json.loads(pos.inputs_json)
    assert (
        inputs["rule"] == "satellite_entry"
        and inputs["score"] == 78.0
        and inputs["approved_by"] == "owner"
    )
    assert session.get(Candidate, c.id).status == "entered"  # type: ignore[union-attr]
    assert eng.cash() < 1_000.0 - 199.0
    # aucun signal a prix constant
    assert eng.tick_exits(NOW + timedelta(days=1)) == []
    # prix x2.1 -> TP partiel 50 %
    cand = session.get(Candidate, c.id)
    assert cand is not None
    m = json.loads(cand.market_json or "{}")
    m["price_usd"] = 4.2
    cand.market_json = json.dumps(m)
    done = eng.tick_exits(NOW + timedelta(days=2))
    assert done[0]["reason"] == "take_profit" and done[0]["action"] == "reduce"
    session.flush()
    st = json.loads(pos.state_json)
    assert st["tp_done"] is True and abs(pos.qty * pos.entry_price - 100.0) < 0.5
    # puis chute de 35 % depuis le plus haut -> trailing stop
    m["price_usd"] = 4.2 * 0.65
    cand.market_json = json.dumps(m)
    done = eng.tick_exits(NOW + timedelta(days=3))
    assert done[0]["reason"] == "trailing_stop"
    session.flush()
    assert pos.status == "closed" and pos.pnl_net > 100.0
    assert session.get(Candidate, c.id).status == "closed"  # type: ignore[union-attr]
    orders = list(session.execute(select(Order).where(Order.engine == "satellite")).scalars())
    assert [o.side for o in orders] == ["buy", "sell", "sell"]
    # detail de position via API
    d = client.get(f"/positions/{pos.id}").json()
    assert d["engine"] == "satellite" and d["exit_reason"] == "trailing_stop"
    notify.set_notifier(None)


def test_approval_expires_after_24h(session: Session, client: TestClient) -> None:
    c = _scored_candidate(session)
    mark_pending(c, SatelliteParams(), NOW)
    c.approval_expires_at = datetime.now(UTC) - timedelta(hours=1)
    session.commit()
    r = client.post(f"/candidates/{c.id}/approve", json={"by": "x"})
    assert r.status_code == 409
    assert client.get(f"/candidates/{c.id}").json()["status"] == "expired"


def test_stop_loss_and_filter_red(session: Session) -> None:
    notify.set_notifier(notify.NullNotifier())
    c = _scored_candidate(session)
    mark_pending(c, SatelliteParams(), NOW)
    c.status = "approved"
    c.approved_by = "x"
    c.approved_at = NOW
    eng = _engine(session)
    eng.enter_approved(NOW)
    m = json.loads(c.market_json or "{}")
    m["price_usd"] = 1.1
    c.market_json = json.dumps(m)
    done = eng.tick_exits(NOW + timedelta(days=1))
    assert done[0]["reason"] == "stop_loss"
    pos = session.execute(select(Position).where(Position.engine == "satellite")).scalar_one()
    assert pos.status == "closed" and -120.0 < pos.pnl_net < -85.0
    notify.set_notifier(None)


def test_candidates_api_list_and_stats(session: Session, client: TestClient) -> None:
    c = _scored_candidate(session)
    session.commit()
    rows = client.get("/candidates").json()
    assert rows[0]["token"] == "NEW" and rows[0]["llm_reasoning"]["score"] == 78
    assert rows[0]["filters"]["passed"] is True and len(rows[0]["filters"]["checks"]) == 6
    assert "security" not in rows[0]["market"]
    assert client.get("/candidates/stats").json()["counts"] == {"filtered": 1}
    r = client.post(f"/candidates/{c.id}/reject", json={"by": "x", "reason": "shill"})
    assert r.json()["status"] == "rejected"
    assert client.get("/candidates/999").status_code == 404
