# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Stockage, assemblage AssetResearch et orchestration des collecteurs (ADR-023)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.news_sources import news_hash
from app.core.config import Settings
from app.models import ExchangeMarketSeen, News, ResearchAssetData
from app.research.http import Throttle
from app.research.jobs import collect_news, refresh_asset_data, snapshot_assets
from app.research.store import (
    SRC_COINGECKO_DEVELOPER,
    SRC_COINGECKO_MARKETS,
    SRC_DEFILLAMA_FEES,
    SRC_DEFILLAMA_PROTOCOLS,
    SRC_DEFILLAMA_UNLOCKS,
    SRC_DEXSCREENER,
    SourceRow,
    latest_asset_research,
    merge_asset_research,
    save_source_data,
)
from app.research.types import AssetResearch

NOW = datetime(2026, 9, 13, 12, tzinfo=UTC)
T1 = NOW - timedelta(hours=3)
SETTINGS = Settings(
    _env_file=None,
    coingecko_api_url="http://cg",
    coingecko_api_key="",
    dexscreener_api_url="http://dex",
    cryptopanic_api_key="",
)


def test_save_source_data_upserts(session: Session) -> None:
    assert save_source_data(session, SRC_DEXSCREENER, {"ondo": {"liquidity_usd": 1.0}}, T1) == 1
    assert save_source_data(session, SRC_DEXSCREENER, {"ONDO": {"liquidity_usd": 2.0}}, NOW) == 1
    assert save_source_data(session, SRC_DEXSCREENER, {}, NOW) == 0
    (row,) = session.execute(select(ResearchAssetData)).scalars()
    assert row.asset == "ONDO" and row.ts == NOW
    assert json.loads(row.data_json) == {"liquidity_usd": 2.0}


def rows_full() -> dict[str, SourceRow]:
    return {
        SRC_COINGECKO_MARKETS: SourceRow(
            T1,
            {
                "id": "ondo-finance",
                "name": "Ondo",
                "market_cap": 1.7e9,
                "market_cap_rank": 51,
                "price_change_30d": 0.084,
            },
        ),
        SRC_COINGECKO_DEVELOPER: SourceRow(
            T1,
            {
                "id": "ondo-finance",
                "commit_count_4_weeks": 12,
                "developer_data_available": True,
                "platforms": {"ethereum": "0x1"},
            },
        ),
        SRC_DEFILLAMA_PROTOCOLS: SourceRow(
            NOW,
            {
                "gecko_id": "ondo-finance",
                "name": "Ondo Finance",
                "tvl_usd": 3.5e9,
                "tvl_change_30d": 0.005,
                "tvl_change_7d": 0.001,
                "category": "RWA",
            },
        ),
        SRC_DEFILLAMA_FEES: SourceRow(
            NOW, {"fees_30d_usd": 7.4e6, "fees_change_30d": 0.23, "gecko_id": None}
        ),
        SRC_DEFILLAMA_UNLOCKS: SourceRow(
            NOW, {"gecko_id": "ondo-finance", "unlock_next_30d_pct": 0.0003}
        ),
        SRC_DEXSCREENER: SourceRow(
            T1, {"liquidity_usd": 7.4e5, "volume_24h_usd": 4.3e4, "method": "contract"}
        ),
    }


def test_merge_fills_every_field() -> None:
    r = merge_asset_research("ondo", rows_full(), ("binance", "kraken"), (5, 2, 3))
    assert isinstance(r, AssetResearch)
    assert r.asset == "ONDO" and r.name == "Ondo" and r.coingecko_id == "ondo-finance"
    assert r.market_cap_usd == 1.7e9 and r.market_cap_rank == 51 and r.price_change_30d == 0.084
    assert r.tvl_usd == 3.5e9 and r.tvl_change_30d == 0.005
    assert r.fees_30d_usd == 7.4e6 and r.fees_change_30d == 0.23
    assert r.dev_commits_4w == 12
    assert r.unlock_known is True and r.unlock_next_30d_pct == 0.0003
    assert r.listings_30d == ("binance", "kraken")
    assert (r.cryptopanic_bullish, r.cryptopanic_bearish) == (5, 2)
    assert r.dex_liquidity_usd == 7.4e5
    assert r.sources == (
        SRC_COINGECKO_MARKETS,
        SRC_DEFILLAMA_PROTOCOLS,
        SRC_DEFILLAMA_FEES,
        SRC_DEFILLAMA_UNLOCKS,
        SRC_COINGECKO_DEVELOPER,
        SRC_DEXSCREENER,
        "exchange_announcements",
        "cryptopanic",
    )
    assert r.updated_at == NOW
    assert r.extra["tvl_change_7d"] == 0.001 and r.extra["dex_method"] == "contract"
    assert r.extra[f"{SRC_DEFILLAMA_PROTOCOLS}_match"] == "gecko_id"
    assert r.extra["cryptopanic_posts_48h"] == 3


def test_merge_rejects_defillama_symbol_collision() -> None:
    rows = rows_full()
    rows[SRC_DEFILLAMA_PROTOCOLS] = SourceRow(NOW, {"gecko_id": "other-ondo", "tvl_usd": 1.0})
    rows[SRC_DEFILLAMA_UNLOCKS] = SourceRow(NOW, {"gecko_id": "other", "unlock_next_30d_pct": 0.5})
    r = merge_asset_research("ONDO", rows)
    assert r.tvl_usd is None and r.fees_30d_usd is None
    assert r.unlock_known is False and r.unlock_next_30d_pct is None
    assert r.extra["rejected"] == [
        SRC_DEFILLAMA_FEES,
        SRC_DEFILLAMA_PROTOCOLS,
        SRC_DEFILLAMA_UNLOCKS,
    ]


def test_merge_empty_and_symbol_only() -> None:
    empty = merge_asset_research("xyz", {})
    assert empty == AssetResearch(asset="XYZ", extra={"source_ts": {}})
    only = merge_asset_research(
        "FOO", {SRC_DEFILLAMA_PROTOCOLS: SourceRow(NOW, {"tvl_usd": 5.0, "gecko_id": "foo"})}
    )
    assert only.tvl_usd == 5.0 and only.coingecko_id == "foo"
    assert only.extra[f"{SRC_DEFILLAMA_PROTOCOLS}_match"] == "symbol"


def add_news(
    session: Session,
    source: str,
    tier: str | None,
    published: datetime,
    currencies: list[str],
    votes: dict[str, int] | None = None,
) -> None:
    title = f"{source} {published.isoformat()} {currencies}"
    session.add(
        News(
            source=source,
            url=f"https://x/{title}",
            title=title,
            published_at=published,
            hash=news_hash("u", title),
            tier=tier,
            currencies_json=json.dumps(currencies),
            votes_json=json.dumps(votes) if votes is not None else None,
        )
    )


def test_latest_asset_research_reads_news_and_rows(session: Session) -> None:
    save_source_data(session, SRC_COINGECKO_MARKETS, {"ONDO": {"id": "ondo-finance"}}, T1)
    add_news(session, "binance", "exchange", NOW - timedelta(days=2), ["ONDO", "FOO"])
    add_news(session, "coinbase", "exchange", NOW - timedelta(days=29), ["ONDO"])
    add_news(session, "okx", "exchange", NOW - timedelta(days=31), ["ONDO"])  # trop ancien
    add_news(session, "bybit", None, NOW - timedelta(days=1), ["ONDO"])  # sans niveau
    add_news(
        session,
        "cryptopanic",
        "aggregator",
        NOW - timedelta(hours=10),
        ["ONDO"],
        {
            "bullish": 3,
            "bearish": 1,
        },
    )
    add_news(
        session,
        "cryptopanic",
        "aggregator",
        NOW - timedelta(hours=47),
        ["ONDO", "BTC"],
        {
            "bullish": 1,
            "bearish": 4,
            "important": 1,
        },
    )
    add_news(
        session,
        "cryptopanic",
        "aggregator",
        NOW - timedelta(hours=49),
        ["ONDO"],
        {
            "bullish": 100,
        },
    )
    session.flush()
    out = latest_asset_research(session, ["ondo", "FOO", "NONE"], NOW)
    assert set(out) == {"ONDO", "FOO", "NONE"}
    ondo = out["ONDO"]
    assert ondo.listings_30d == ("binance", "coinbase")
    assert (ondo.cryptopanic_bullish, ondo.cryptopanic_bearish) == (4, 5)
    assert ondo.coingecko_id == "ondo-finance"
    assert out["FOO"].listings_30d == ("binance",) and out["NONE"].sources == ()


def test_scheduler_registers_research_jobs() -> None:
    from app.core.scheduler import build_scheduler

    jobs = {j.id: j for j in build_scheduler().get_jobs()}
    assert {"news", "research_assets"} <= set(jobs)
    assert jobs["research_assets"].trigger.interval == timedelta(hours=12)
    assert jobs["news"].trigger.interval == timedelta(hours=1)


def test_migration_adds_news_tier_columns() -> None:
    from sqlalchemy import create_engine, inspect, text

    from app.core.migrate import add_missing_columns

    eng = create_engine("sqlite+pysqlite:///:memory:")
    with eng.begin() as c:
        c.execute(
            text(
                "CREATE TABLE news (id INTEGER PRIMARY KEY, source VARCHAR(32), url VARCHAR(512),"
                " title VARCHAR(512), summary TEXT, published_at DATETIME, hash VARCHAR(64))"
            )
        )
    added = add_missing_columns(eng)
    assert {"news.tier", "news.priority", "news.currencies_json", "news.votes_json"} <= set(added)
    assert "tier" in {c["name"] for c in inspect(eng).get_columns("news")}


def test_snapshot_assets() -> None:
    payload = {
        "asset_names": {"BTC": "Bitcoin", "ondo": "Ondo"},
        "market": [{"asset": "SOL"}, {"asset": None}, "bad"],
    }
    assert snapshot_assets(json.dumps(payload)) == ["BTC", "ONDO", "SOL"]
    assert snapshot_assets("not json") == [] and snapshot_assets("[]") == []


RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>X</title>
<item><title>{title}</title><link>https://news/{slug}</link>
<pubDate>Sun, 13 Sep 2026 10:00:00 +0000</pubDate></item></channel></rss>"""


def news_handler(state: dict[str, Any]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        state.setdefault("hosts", []).append(host)
        if host == "www.binance.com":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "catalogs": [
                            {
                                "articles": [
                                    {
                                        "title": "Binance Will List Foo (FOO)",
                                        "code": "abc",
                                        "releaseDate": int(NOW.timestamp() * 1000),
                                    }
                                ]
                            }
                        ]
                    }
                },
            )
        if host == "www.okx.com":
            raise httpx.ConnectError("okx en panne")
        if host == "api.bybit.com":
            return httpx.Response(200, json={"result": {"list": []}})
        if host == "blog.kraken.com":
            return httpx.Response(
                200, text=RSS.format(title="TCS is available for trading!", slug="k")
            )
        if host == "api.exchange.coinbase.com":
            products = [
                {
                    "id": "BTC-USD",
                    "base_currency": "BTC",
                    "quote_currency": "USD",
                    "status": "online",
                }
            ]
            if state.get("round", 0) > 0:
                products.append({"id": "NEW-USD", "base_currency": "NEW", "quote_currency": "USD"})
            return httpx.Response(200, json=products)
        if host == "api.kraken.com":
            return httpx.Response(500)
        if "cryptopanic" in host:
            raise AssertionError("pas de cle : aucun appel CryptoPanic")
        if host == "www.bankless.com":
            return httpx.Response(200, text=RSS.format(title="Bankless weekly", slug="b"))
        if host == "www.coindesk.com":
            return httpx.Response(200, text=RSS.format(title="Coindesk story", slug="c"))
        return httpx.Response(404, text=path)

    return handler


def test_collect_news_orders_tiers_and_isolates_failures(session: Session) -> None:
    state: dict[str, Any] = {}
    http = httpx.Client(transport=httpx.MockTransport(news_handler(state)))
    report = collect_news(session, SETTINGS, http, NOW)
    assert report["fetched"]["exchange_announcements"] == 1
    assert report["fetched"]["exchange_feeds"] == 1
    assert report["fetched"]["exchange_new_markets"] == 0  # amorcage Coinbase
    assert report["fetched"]["media"] == 1 and report["fetched"]["newsletter"] == 1
    assert report["fetched"]["cryptopanic"] == 0
    assert report["stored"] == 4
    rows = {r.source: r for r in session.execute(select(News)).scalars()}
    assert rows["binance"].tier == "exchange" and rows["kraken"].tier == "exchange"
    assert rows["coindesk"].tier == "media" and rows["bankless"].tier == "newsletter"
    assert json.loads(rows["binance"].currencies_json or "") == ["FOO"]
    assert session.execute(select(ExchangeMarketSeen)).scalar_one().exchange == "coinbase"

    state["round"] = 1
    report = collect_news(session, SETTINGS, http, NOW + timedelta(hours=1))
    assert report["fetched"]["exchange_new_markets"] == 1 and report["stored"] == 1
    listing = session.execute(select(News).where(News.source == "coinbase")).scalar_one()
    assert listing.title == "Coinbase liste NEW (nouveau marche NEW-USD)"
    research = latest_asset_research(session, ["NEW", "FOO"], NOW + timedelta(hours=2))
    assert research["NEW"].listings_30d == ("coinbase",)
    assert research["FOO"].listings_30d == ("binance",)


def asset_handler(calls: list[str]) -> Any:
    now_s = NOW.timestamp()

    def handler(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        calls.append(f"{host}{path}")
        if host == "api.llama.fi" and path == "/protocols":
            return httpx.Response(
                200,
                json=[{"id": "1", "name": "Ondo", "symbol": "ONDO", "tvl": 10.0, "gecko_id": None}],
            )
        if host == "api.llama.fi" and path.startswith("/lite/"):
            return httpx.Response(
                200, json={"protocols": [{"defillamaId": "1", "tvlPrevMonth": 5}]}
            )
        if host == "api.llama.fi" and path == "/overview/fees":
            raise httpx.ReadTimeout("fees en panne")
        if host == "defillama-datasets.llama.fi":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "name": "Ondo",
                            "gecko_id": "ondo-finance",
                            "circSupply": 100.0,
                            "tokenPrice": [{"symbol": "ondo"}],
                            "unlockEvents": [
                                {"timestamp": now_s + 3600, "summary": {"totalTokensCliff": 1}}
                            ],
                        }
                    ]
                },
            )
        if host == "cg" and path == "/coins/markets":
            return httpx.Response(
                200,
                json=[{"id": "ondo-finance", "symbol": "ondo", "name": "Ondo", "market_cap": 5.0}],
            )
        if host == "cg" and path == "/coins/ondo-finance":
            return httpx.Response(
                200,
                json={
                    "id": "ondo-finance",
                    "developer_data": {"commit_count_4_weeks": 7},
                    "platforms": {"ethereum": "0xondo"},
                },
            )
        if host == "dex" and path == "/tokens/v1/ethereum/0xondo":
            return httpx.Response(
                200,
                json=[
                    {
                        "baseToken": {"address": "0xondo", "symbol": "ONDO"},
                        "liquidity": {"usd": 1e5},
                        "volume": {"h24": 1e4},
                    }
                ],
            )
        if host == "dex" and path == "/latest/dex/search":
            return httpx.Response(200, json={"pairs": []})
        return httpx.Response(404)

    return handler


def test_refresh_asset_data_end_to_end(session: Session) -> None:
    calls: list[str] = []
    http = httpx.Client(transport=httpx.MockTransport(asset_handler(calls)))
    report = refresh_asset_data(
        session,
        SETTINGS,
        ["ondo", "zzz"],
        http,
        NOW,
        coingecko_throttle=Throttle(0),
        dex_throttle=Throttle(0),
    )
    assert report["errors"] == {SRC_DEFILLAMA_FEES: "ReadTimeout"}
    assert report["saved"] == {
        SRC_DEFILLAMA_PROTOCOLS: 1,
        SRC_DEFILLAMA_UNLOCKS: 1,
        SRC_COINGECKO_MARKETS: 1,
        SRC_COINGECKO_DEVELOPER: 1,
        SRC_DEXSCREENER: 1,
    }
    assert "cg/coins/zzz" not in calls  # pas d'id CoinGecko, pas de fiche developpeur
    r = latest_asset_research(session, ["ONDO"], NOW)["ONDO"]
    assert r.tvl_usd == 10.0 and r.tvl_change_30d == 1.0
    assert r.coingecko_id == "ondo-finance" and r.market_cap_usd == 5.0
    assert r.dev_commits_4w == 7 and r.dex_liquidity_usd == 1e5
    assert r.unlock_known and r.unlock_next_30d_pct == 0.01
    assert r.fees_30d_usd is None


def test_refresh_rotation_limits_developer_calls(session: Session, monkeypatch: Any) -> None:
    from app.research import jobs

    monkeypatch.setattr(jobs, "MAX_DEVELOPER_PER_RUN", 1)
    monkeypatch.setattr(jobs, "MAX_DEX_PER_RUN", 1)
    old = NOW - timedelta(days=1)
    save_source_data(session, SRC_COINGECKO_DEVELOPER, {"AAA": {"id": "aaa"}}, old)
    save_source_data(
        session, SRC_COINGECKO_MARKETS, {"AAA": {"id": "aaa"}, "BBB": {"id": "bbb"}}, old
    )
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.host == "cg" and request.url.path.startswith("/coins/"):
            if request.url.path == "/coins/markets":
                return httpx.Response(500)
            return httpx.Response(200, json={"id": request.url.path.rsplit("/", 1)[1]})
        return httpx.Response(503)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    report = refresh_asset_data(
        session, SETTINGS, ["AAA", "BBB"], http, NOW, Throttle(0), Throttle(0)
    )
    dev_calls = [c for c in calls if c.startswith("/coins/") and c != "/coins/markets"]
    assert dev_calls == ["/coins/bbb"]  # jamais rafraichi : prioritaire
    assert len([c for c in calls if c == "/latest/dex/search"]) == 1
    assert SRC_DEFILLAMA_PROTOCOLS in report["errors"]
