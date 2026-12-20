# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Sources de donnees (ADR-023) : DefiLlama, CoinGecko, DexScreener. Faux clients uniquement."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.research import coingecko, defillama, dexscreener
from app.research.http import Throttle, pct_to_fraction, to_float

NOW = datetime(2026, 9, 13, 12, tzinfo=UTC)
SETTINGS = Settings(
    _env_file=None,
    coingecko_api_url="http://cg",
    coingecko_api_key="",
    dexscreener_api_url="http://dex",
)
DAY = 86400.0


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[float] = []

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s

    def clock(self) -> float:
        return self.t


def test_throttle_spaces_calls() -> None:
    fc = FakeClock()
    th = Throttle(2.0, sleep=fc.sleep, clock=fc.clock)
    th.wait()
    th.wait()
    fc.t += 5.0
    th.wait()
    assert fc.slept == [2.0]


def test_number_helpers() -> None:
    assert to_float("1.5") == 1.5 and to_float(True) is None and to_float("x") is None
    assert to_float(float("nan")) is None and pct_to_fraction(12.5) == 0.125


# --- DefiLlama ---------------------------------------------------------------------------------

PROTOCOLS: list[dict[str, Any]] = [
    {
        "id": "1",
        "name": "Foo V2",
        "symbol": "FOO",
        "category": "Dexs",
        "parentProtocol": "parent#foo",
        "tvl": 100.0,
        "change_1d": 0.0,
        "change_7d": 25.0,  # 80 -> 100
        "gecko_id": None,
        "mcap": None,
    },
    {
        "id": "2",
        "name": "Foo V3",
        "symbol": "FOO",
        "category": "Dexs",
        "parentProtocol": "parent#foo",
        "tvl": 300.0,
        "change_1d": None,
        "change_7d": 0.0,  # 300 -> 300
        "gecko_id": None,
        "mcap": None,
    },
    # Collision de symbole : autre projet, TVL plus faible, ecarte
    {"id": "3", "name": "Fake Foo", "symbol": "FOO", "category": "Yield", "tvl": 10.0},
    {"id": "4", "name": "Binance CEX", "symbol": "BNB", "category": "CEX", "tvl": 1e11},
    {"id": "5", "name": "No symbol", "symbol": "-", "tvl": 5.0},
    {"id": "6", "name": "Bar", "symbol": "bar", "category": "Lending", "tvl": "50", "mcap": 7e6},
]
LITE = {
    "protocols": [
        {"defillamaId": "1", "tvlPrevMonth": 50.0},
        {"defillamaId": "2", "tvlPrevMonth": 150.0},
    ],
    "parentProtocols": [
        {"id": "parent#foo", "name": "Foo", "gecko_id": "foo-coin", "mcap": 9e8},
    ],
}


def test_aggregate_protocols_groups_by_parent() -> None:
    out = defillama.aggregate_protocols(PROTOCOLS, LITE)
    assert set(out) == {"FOO", "BAR"}  # CEX et symbole vide exclus
    foo = out["FOO"]
    assert foo["tvl_usd"] == 400.0 and foo["group"] == "parent#foo"
    assert foo["protocol_ids"] == ["1", "2"]
    assert foo["name"] == "Foo" and foo["gecko_id"] == "foo-coin" and foo["mcap"] == 9e8
    assert foo["tvl_change_7d"] == pytest.approx(400 / 380 - 1)
    assert foo["tvl_change_1d"] == pytest.approx(0.0)
    assert foo["tvl_change_30d"] == pytest.approx(1.0)  # 200 -> 400
    bar = out["BAR"]
    assert bar["tvl_usd"] == 50.0 and bar["tvl_change_30d"] is None and bar["mcap"] == 7e6
    assert defillama.aggregate_protocols(PROTOCOLS)["FOO"]["tvl_change_30d"] is None


def test_aggregate_fees_maps_to_chosen_group() -> None:
    fees = {
        "protocols": [
            {"defillamaId": "1", "name": "Foo V2", "total30d": 10.0, "total60dto30d": 5.0},
            {"defillamaId": "2", "name": "Foo V3", "total30d": 20.0, "total60dto30d": 15.0},
            {"defillamaId": "3", "name": "Fake Foo", "total30d": 1e9, "total60dto30d": 1.0},
            {"defillamaId": "6", "name": "Bar", "total30d": 3.0, "total60dto30d": None},
            {"defillamaId": "99", "name": "Ethereum", "protocolType": "chain", "total30d": 1.0},
        ]
    }
    out = defillama.aggregate_fees(fees, PROTOCOLS)
    assert out["FOO"]["fees_30d_usd"] == 30.0 and out["FOO"]["fees_prev_30d_usd"] == 20.0
    assert out["FOO"]["fees_change_30d"] == pytest.approx(0.5)
    assert out["BAR"]["fees_change_30d"] is None and out["BAR"]["fees_prev_30d_usd"] is None
    assert defillama.aggregate_fees({"protocols": None}, PROTOCOLS) == {}


def test_unlocked_between_cliff_and_linear() -> None:
    start = NOW.timestamp()
    events = [
        # debit lineaire de 700 jetons / semaine actif avant la fenetre
        {"timestamp": start - 10 * DAY, "summary": {"netChangeInWeeklyRate": 700}},
        # cliff dans la fenetre
        {"timestamp": start + 5 * DAY, "summary": {"totalTokensCliff": 1000}},
        # fin du lineaire au 14e jour
        {"timestamp": start + 14 * DAY, "summary": {"netChangeInWeeklyRate": -700}},
        # cliff hors fenetre
        {"timestamp": start + 40 * DAY, "summary": {"totalTokensCliff": 5000}},
        {"bad": True},
    ]
    assert defillama.unlocked_between(events, start, start + 30 * DAY) == pytest.approx(1000 + 1400)
    assert defillama.unlocked_between(None, start, start + DAY) == 0.0


def test_aggregate_unlocks_share_and_collisions() -> None:
    start = NOW.timestamp()
    payload = {
        "data": [
            {
                "name": "Arbitrum",
                "gecko_id": "arbitrum",
                "circSupply": 10_000.0,
                "mcap": 1e9,
                "tokenPrice": [{"symbol": "arb", "price": 0.5}],
                "unlockEvents": [
                    {"timestamp": start + DAY, "summary": {"totalTokensCliff": 300}},
                ],
            },
            {
                "name": "Arb scam",
                "gecko_id": "arb-scam",
                "circSupply": 1.0,
                "mcap": 10.0,
                "tokenPrice": [{"symbol": "ARB"}],
                "unlockEvents": [],
            },
            {"name": "No price", "circSupply": 5.0, "unlockEvents": []},
            {
                "name": "Zero",
                "tokenPrice": [{"symbol": "ZRO"}],
                "circSupply": 0,
                "unlockEvents": [],
            },
        ]
    }
    out = defillama.aggregate_unlocks(payload, NOW)
    assert set(out) == {"ARB", "ZRO"}
    assert out["ARB"]["gecko_id"] == "arbitrum"
    assert out["ARB"]["unlock_next_30d_pct"] == pytest.approx(0.03)
    assert out["ZRO"]["unlock_next_30d_pct"] is None
    assert defillama.UNLOCKS_AVAILABLE is True


def test_defillama_fetchers_use_injected_client() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/protocols":
            return httpx.Response(200, json=PROTOCOLS)
        if request.url.path.startswith("/lite/"):
            return httpx.Response(500)
        if request.url.path == "/overview/fees":
            assert request.url.params["excludeTotalDataChart"] == "true"
            return httpx.Response(200, json={"protocols": []})
        if request.url.path == "/emissionsIndex":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    prot = defillama.fetch_protocols(http)
    assert prot["FOO"]["tvl_usd"] == 400.0 and prot["FOO"]["tvl_change_30d"] is None
    assert defillama.fetch_fees(http, PROTOCOLS) == {}
    assert defillama.fetch_unlocks(http, NOW) == {}
    assert any("defillama-datasets.llama.fi" in c for c in calls)


# --- CoinGecko ---------------------------------------------------------------------------------

MARKETS = [
    {
        "id": "pepe",
        "symbol": "pepe",
        "name": "Pepe",
        "market_cap": 1.4e9,
        "market_cap_rank": 58,
        "price_change_percentage_30d_in_currency": 29.6,
    },
    {
        "id": "based-pepe",
        "symbol": "pepe",
        "name": "Based Pepe",
        "market_cap": 1.5e6,
        "market_cap_rank": 2509,
        "price_change_percentage_30d_in_currency": 28.9,
    },
    {"id": "ondo-finance", "symbol": "ondo", "name": "Ondo", "market_cap": None},
    {"id": "other", "symbol": "zzz", "market_cap": 1.0},
]


def test_pick_markets_keeps_highest_market_cap() -> None:
    out = coingecko.pick_markets(MARKETS, ["PEPE", "ONDO"])
    assert set(out) == {"PEPE", "ONDO"}
    assert out["PEPE"]["id"] == "pepe" and out["PEPE"]["market_cap_rank"] == 58
    assert out["PEPE"]["price_change_30d"] == pytest.approx(0.296)
    assert out["ONDO"]["market_cap"] is None and out["ONDO"]["price_change_30d"] is None


def test_fetch_markets_batches_with_demo_key_and_throttle() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 2:
            return httpx.Response(429)
        return httpx.Response(200, json=MARKETS)

    fc = FakeClock()
    http = httpx.Client(transport=httpx.MockTransport(handler))
    s = Settings(_env_file=None, coingecko_api_url="http://cg", coingecko_api_key="demo")
    symbols = [f"T{i}" for i in range(31)] + ["pepe"]
    out = coingecko.fetch_markets(symbols, s, http, Throttle(2.0, fc.sleep, fc.clock))
    assert len(seen) == 2 and fc.slept == [2.0]
    assert seen[0].headers["x-cg-demo-api-key"] == "demo"
    assert seen[0].url.params["price_change_percentage"] == "30d"
    assert "pepe" in seen[0].url.params["symbols"].split(",")
    assert out["PEPE"]["id"] == "pepe"  # le lot en 429 est ignore
    assert coingecko.fetch_markets([], s, http) == {}


def test_developer_parse_and_fetch() -> None:
    coin = {
        "id": "ondo-finance",
        "developer_data": {"commit_count_4_weeks": 42},
        "platforms": {"ethereum": "0xabc", "": ""},
        "links": {"repos_url": {"github": ["https://github.com/ondo"]}},
    }
    parsed = coingecko.parse_developer(coin)
    assert parsed["commit_count_4_weeks"] == 42 and parsed["platforms"] == {"ethereum": "0xabc"}
    assert parsed["developer_data_available"] is True
    # Constat sans cle : pas de bloc developer_data
    bare = coingecko.parse_developer({"id": "x", "platforms": None})
    assert bare["commit_count_4_weeks"] is None and bare["developer_data_available"] is False

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/coins/ondo-finance"
        assert request.url.params["developer_data"] == "true"
        assert "x-cg-demo-api-key" not in request.headers
        return httpx.Response(200, json=coin)

    fc = FakeClock()
    http = httpx.Client(transport=httpx.MockTransport(handler))
    got = coingecko.fetch_developer("ondo-finance", SETTINGS, http, Throttle(2, fc.sleep, fc.clock))
    assert got["commit_count_4_weeks"] == 42
    failing = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert coingecko.fetch_developer("x", SETTINGS, failing, Throttle(0)) == {}


# --- DexScreener -------------------------------------------------------------------------------


def pair(symbol: str, addr: str, liq: float, vol: float, url: str = "u") -> dict[str, Any]:
    return {
        "chainId": "ethereum",
        "dexId": "uniswap",
        "url": url,
        "pairAddress": "0xpair",
        "baseToken": {"address": addr, "symbol": symbol},
        "liquidity": {"usd": liq},
        "volume": {"h24": vol},
    }


def test_best_pair_rejects_fake_pools() -> None:
    pairs = [
        pair("ONDO", "fake1", 3.3e9, 3.99),  # faux pool
        pair("ONDO", "fake2", 3.9e8, 2.0e5),  # rotation 0,05 % : rejete
        pair("ONDO", "0xreal", 7.4e5, 4.3e4, url="real"),
        pair("ONDOX", "0xother", 9e9, 9e9),  # autre symbole
        {"baseToken": None},
    ]
    best = dexscreener.best_pair(pairs, "ondo")
    assert best is not None and best["pair_url"] == "real" and best["liquidity_usd"] == 7.4e5
    by_contract = dexscreener.best_pair(
        pairs, "ONDO", addresses={"0xreal"}, min_volume=1000, min_turnover=0.001
    )
    assert by_contract is not None and by_contract["pair_url"] == "real"
    assert dexscreener.best_pair(None, "ONDO") is None


def test_fetch_liquidity_contract_then_search() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/tokens/v1/ethereum/0xReal":
            return httpx.Response(200, json=[pair("ONDO", "0xreal", 7.4e5, 4.3e4)])
        if request.url.path == "/tokens/v1/bsc/0xbsc":
            return httpx.Response(500)
        if request.url.path == "/latest/dex/search":
            q = request.url.params["q"]
            if q == "FOO":
                return httpx.Response(200, json={"pairs": [pair("FOO", "0xf", 2e5, 5e4)]})
            return httpx.Response(200, json={"pairs": [pair("BAR", "0xb", 3e9, 1.0)]})
        return httpx.Response(404)

    fc = FakeClock()
    http = httpx.Client(transport=httpx.MockTransport(handler))
    out = dexscreener.fetch_liquidity(
        ["ondo", "FOO", "BAR"],
        SETTINGS,
        http,
        contracts={"ONDO": {"ethereum": "0xReal", "binance-smart-chain": "0xbsc"}},
        throttle=Throttle(0.3, fc.sleep, fc.clock),
    )
    assert out["ONDO"]["method"] == "contract" and out["ONDO"]["liquidity_usd"] == 7.4e5
    assert out["FOO"]["method"] == "search"
    assert "BAR" not in out  # seul un faux pool
    assert "/tokens/v1/bsc/0xbsc" in paths  # plateforme CoinGecko normalisee
