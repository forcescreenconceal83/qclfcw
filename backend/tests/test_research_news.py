# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""News hierarchisees (ADR-023) : niveaux, annonces d'exchanges, nouveaux marches, CryptoPanic."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.news_sources import (
    FEED_TIERS,
    FEEDS,
    NewsItem,
    collect_rss,
    feeds_for_tier,
    news_hash,
    store_news,
    with_tier,
)
from app.core.config import Settings
from app.models import ExchangeMarketSeen, News
from app.research import cryptopanic
from app.research.cryptopanic import collect_cryptopanic_news, normalize_votes, parse_posts
from app.research.exchanges import (
    Market,
    announcement_to_item,
    coinbase_markets,
    collect_exchange_feeds,
    detect_new_markets,
    diff_markets,
    extract_symbols,
    kraken_markets,
)
from app.satellite.sourcing import ListingAnnouncement

NOW = datetime(2026, 9, 13, 12, tzinfo=UTC)

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>K</title>
<item><title>TCS is available for trading!</title><link>https://blog.kraken.com/tcs</link>
<pubDate>Wed, 09 Sep 2026 21:17:41 +0000</pubDate></item>
</channel></rss>"""


def test_media_and_newsletter_tiers() -> None:
    for name in ("coindesk", "theblock", "cointelegraph", "decrypt", "bitcoinmagazine"):
        assert FEED_TIERS[name] == "media"
    assert FEED_TIERS["thedefiant"] == "media" and FEED_TIERS["cryptopotato"] == "media"
    assert set(FEEDS) == set(FEED_TIERS)
    assert feeds_for_tier("newsletter") == {"bankless": FEEDS["bankless"]}
    item = with_tier(NewsItem("x", "t", "u", NOW), "media")
    assert item.tier == "media" and item.priority == 4


def test_collect_rss_marks_tier() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=RSS)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    items = collect_rss(http, feeds={"bankless": "http://feed"})
    assert len(items) == 1 and items[0].tier == "newsletter" and items[0].priority == 5


def test_store_news_persists_tier_and_backfills(session: Session) -> None:
    # Annonce deja stockee par le sourcing satellite, sans niveau
    session.add(
        News(
            source="binance",
            url="https://b/1",
            title="Binance Will List Foo (FOO)",
            published_at=NOW,
            hash=news_hash("https://b/1", "Binance Will List Foo (FOO)"),
        )
    )
    session.flush()
    items = [
        with_tier(
            NewsItem(
                "binance", "Binance Will List Foo (FOO)", "https://b/1", NOW, currencies=("FOO",)
            ),
            "exchange",
        ),
        with_tier(
            NewsItem(
                "cryptopanic",
                "Bar pumps",
                "https://c/1",
                NOW,
                currencies=("bar", "BAZ"),
                votes={"bullish": 3, "bearish": 1, "important": 0},
            ),
            "aggregator",
        ),
    ]
    assert store_news(session, items) == 1
    rows = {r.source: r for r in session.execute(select(News)).scalars()}
    assert rows["binance"].tier == "exchange" and rows["binance"].priority == 1
    assert json.loads(rows["binance"].currencies_json or "") == ["FOO"]
    cp = rows["cryptopanic"]
    assert cp.tier == "aggregator" and json.loads(cp.currencies_json or "") == ["BAR", "BAZ"]
    assert json.loads(cp.votes_json or "") == {"bearish": 1, "bullish": 3, "important": 0}
    # Les votes evoluent : mis a jour sans nouvelle ligne
    updated = [
        NewsItem("cryptopanic", "Bar pumps", "https://c/1", NOW, votes={"bullish": 5, "bearish": 1})
    ]
    assert store_news(session, updated) == 0
    assert json.loads(cp.votes_json or "")["bullish"] == 5


def test_extract_symbols() -> None:
    assert extract_symbols("Binance Will List Ondo (ONDO)") == ("ONDO",)
    assert extract_symbols("OKX to list SLX/USDT (Solstice) for spot trading") == ("SLX",)
    assert extract_symbols("New listing: HORIZONUSDT Perpetual") == ("HORIZON",)
    assert extract_symbols("TCS is available for trading!") == ("TCS",)
    assert extract_symbols("Binance Will Delist FOO (FOO)") == ()
    assert extract_symbols("New listing: MEITUUSDT TradFi Perpetual Contract") == ()
    assert extract_symbols("Binance Adds 2 bStocks (CRMB) Tokenized Securities") == ()


def test_announcement_to_item() -> None:
    ann = ListingAnnouncement("okx", "OKX to list SLX/USDT", "https://okx/a", NOW, ())
    item = announcement_to_item(ann)
    assert item.tier == "exchange" and item.currencies == ("SLX",) and item.source == "okx"


def test_kraken_feed_items() -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=RSS)))
    (item,) = collect_exchange_feeds(http)
    assert item.source == "kraken" and item.tier == "exchange" and item.currencies == ("TCS",)


def test_exchange_feed_failure_is_isolated() -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403)))
    assert collect_exchange_feeds(http) == []


def test_market_parsers() -> None:
    cb = coinbase_markets(
        [
            {"id": "XYZ-USD", "base_currency": "XYZ", "quote_currency": "USD", "status": "online"},
            {
                "id": "OLD-EUR",
                "base_currency": "OLD",
                "quote_currency": "EUR",
                "status": "delisted",
            },
            "garbage",
        ]
    )
    assert cb == [Market("XYZ/USD", "XYZ", "XYZ-USD")]
    kr = kraken_markets(
        {
            "error": [],
            "result": {
                "XXBTZUSD": {"wsname": "XBT/USD", "base": "XXBT"},
                "0GEUR": {"wsname": "0G/EUR"},
                "BAD": {"altname": "BAD"},
            },
        }
    )
    assert {m.symbol for m in kr} == {"BTC/USD", "0G/EUR"}


def test_diff_markets_one_item_per_new_base() -> None:
    markets = [
        Market("BTC/USD", "BTC", "BTC-USD"),
        Market("BTC/INR", "BTC", "BTC-INR"),  # nouvelle paire d'un actif deja cote
        Market("XYZ/USD", "XYZ", "XYZ-USD"),
        Market("XYZ/EUR", "XYZ", "XYZ-EUR"),
    ]
    items, new = diff_markets("coinbase", markets, {"BTC/USD"}, NOW)
    assert {m.symbol for m in new} == {"BTC/INR", "XYZ/USD", "XYZ/EUR"}
    (item,) = items
    assert item.title == "Coinbase liste XYZ (nouveau marche XYZ-EUR, XYZ-USD)"
    assert item.currencies == ("XYZ",) and item.tier == "exchange" and item.published_at == NOW


def test_detect_new_markets_seeds_then_announces(session: Session) -> None:
    first = {"kraken": [Market("BTC/USD", "BTC", "XBT/USD")]}
    assert detect_new_markets(session, first, NOW) == []  # amorcage sans annonce
    assert session.execute(select(ExchangeMarketSeen)).scalar_one().symbol == "BTC/USD"
    second = {"kraken": [Market("BTC/USD", "BTC", "XBT/USD"), Market("NEW/USD", "NEW", "NEW/USD")]}
    (item,) = detect_new_markets(session, second, NOW)
    assert item.title == "Kraken liste NEW (nouveau marche NEW/USD)" and item.source == "kraken"
    assert detect_new_markets(session, second, NOW) == []  # deja vu


V2 = {
    "next": None,
    "results": [
        {
            "id": 1,
            "title": "Ondo expands RWA",
            "description": "desc",
            "published_at": "2026-09-13T10:00:00Z",
            "kind": "news",
            "original_url": "https://news.example/ondo",
            "url": "https://cryptopanic.com/news/1/",
            "instruments": [{"code": "ONDO", "title": "Ondo"}, {"code": "eth"}],
            "votes": {"positive": 4, "negative": 1, "important": 2, "liked": 9, "toxic": 0},
        },
        {"id": 2, "title": "", "published_at": "2026-09-13T10:00:00Z", "url": "x"},
    ],
}
V1 = {
    "results": [
        {
            "title": "Legacy post",
            "published_at": "2026-09-12T08:00:00Z",
            "url": "https://cryptopanic.com/news/2/",
            "domain": "example.com",
            "currencies": [{"code": "SOL", "title": "Solana"}],
            "votes": {"negative": 3, "positive": 0, "important": 1},
        }
    ]
}


def test_parse_posts_v2_and_v1() -> None:
    (a,) = parse_posts(V2)
    assert a.url == "https://news.example/ondo" and a.currencies == ("ONDO", "ETH")
    assert a.votes == {"bullish": 4, "bearish": 1, "important": 2}
    assert a.tier == "aggregator" and a.priority == 2
    assert a.published_at == datetime(2026, 9, 13, 10, tzinfo=UTC)
    (b,) = parse_posts(V1)
    assert b.currencies == ("SOL",) and b.votes == {"bullish": 0, "bearish": 3, "important": 1}
    assert parse_posts({"results": "nope"}) == [] and parse_posts(None) == []
    assert normalize_votes({"bullish": "2", "bearish": -1}) == {
        "bullish": 2,
        "bearish": 0,
        "important": 0,
    }


def test_cryptopanic_without_key_does_not_call() -> None:
    cryptopanic._state["warned_no_key"] = False

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("aucun appel sans cle")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    s = Settings(_env_file=None, cryptopanic_api_key="")
    assert collect_cryptopanic_news(s, http) == []
    assert collect_cryptopanic_news(s, http) == []
    assert cryptopanic._state["warned_no_key"] is True


def test_cryptopanic_falls_back_to_v1_and_filters_currencies() -> None:
    seen: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        if "/v2/" in request.url.path:
            return httpx.Response(404, text="<html>")
        return httpx.Response(200, json=V1)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    s = Settings(_env_file=None, cryptopanic_api_key="k")
    items = collect_cryptopanic_news(s, http, currencies=["sol", "ondo"])
    assert [i.title for i in items] == ["Legacy post"]
    assert len(seen) == 2 and seen[1].params["currencies"] == "ONDO,SOL"
    assert seen[1].params["public"] == "true"


def test_cryptopanic_server_error_returns_empty() -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    s = Settings(_env_file=None, cryptopanic_api_key="k")
    assert collect_cryptopanic_news(s, http) == []
