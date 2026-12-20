# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Politique pure d'AutoCryptoBot (ADR-028). Tests avant code.

L'IA oriente et encourage (poids, repartition, prises de profit) sans veto ; aucune entree sans
signal quantitatif favorable (regle 1) ; frais inclus ; decisions idempotentes.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.strategies.autobot import (
    AssetView,
    AutobotParams,
    BotContext,
    Pocket,
    Position,
    apply_signals,
    decide,
    score_asset,
)
from app.strategies.spot_advisor import TrendSignals

P = AutobotParams()


def trend(up: bool = True, regime: int | None = None) -> TrendSignals:
    s = 1 if up else -1
    return TrendSignals(
        ema_trend=s,
        donchian=s,
        regime=s if regime is None else regime,
        close=100.0,
        history_days=200,
    )


def view(asset: str, **kw: object) -> AssetView:
    base: dict[str, object] = {
        "asset": asset,
        "price_usd": 100.0,
        "daily": trend(True),
        "hourly_trend": 1,
    }
    base.update(kw)
    return AssetView(**base)  # type: ignore[arg-type]


def empty(cash: float = 200.0) -> Pocket:
    return Pocket(cash_usd=cash, positions={})


def buys(decision: object) -> dict[str, float]:
    return {s.asset: s.amount_usd for s in decision.signals if s.action == "buy"}  # type: ignore[attr-defined]


def test_quant_and_ai_scores() -> None:
    s = score_asset(view("BTC", conviction=90.0, conviction_age_h=1.0), P, use_ai=True)
    assert s.quant == pytest.approx(1.0)
    assert s.ai == pytest.approx(0.8)
    assert s.combined == pytest.approx(0.6 * 1.0 + 0.4 * 0.8)
    assert s.eligible
    no_ai = score_asset(view("BTC", conviction=90.0, conviction_age_h=1.0), P, use_ai=False)
    assert no_ai.ai is None and no_ai.combined == pytest.approx(1.0)


def test_stale_conviction_is_neutral() -> None:
    s = score_asset(view("BTC", conviction=95.0, conviction_age_h=30.0), P, use_ai=True)
    assert s.ai is None and s.combined == pytest.approx(s.quant)


def test_high_conviction_encourages_weight() -> None:
    assets = {
        "BTC": view("BTC", conviction=95.0, conviction_age_h=1.0),
        "ETH": view("ETH", conviction=50.0, conviction_age_h=1.0),
    }
    d = decide(assets, empty(), BotContext(), P)
    b = buys(d)
    assert b["BTC"] > b["ETH"]
    assert d.targets["BTC"] <= P.max_asset_weight + 1e-9


def test_low_conviction_reorients_without_blocking() -> None:
    assets = {
        "BTC": view("BTC", conviction=10.0, conviction_age_h=1.0),
        "ETH": view("ETH", conviction=80.0, conviction_age_h=1.0),
    }
    with_ai = decide(assets, empty(), BotContext(), P)
    without = decide(assets, empty(), BotContext(use_ai=False), P)
    assert buys(with_ai)["ETH"] > buys(with_ai).get("BTC", 0.0)
    assert buys(without)["ETH"] == pytest.approx(buys(without)["BTC"])
    # le bot achete toujours : l'IA reoriente, ne freine pas l'ensemble
    assert sum(buys(with_ai).values()) > 0


def test_no_entry_without_quant_signal_even_with_max_conviction() -> None:
    assets = {
        "DOGE": view(
            "DOGE", daily=trend(False), hourly_trend=-1, conviction=100.0, conviction_age_h=1.0
        )
    }
    d = decide(assets, empty(), BotContext(), P)
    assert buys(d) == {}
    assert not d.scores["DOGE"].eligible


def test_hourly_uptrend_alone_is_a_quant_signal() -> None:
    mixed = TrendSignals(ema_trend=-1, donchian=1, regime=1, close=100.0, history_days=200)
    s = score_asset(view("SOL", daily=mixed, hourly_trend=1), P, use_ai=True)
    assert s.eligible and s.quant is not None and s.quant > 0


def test_opportunity_requires_filters_and_quant_floor() -> None:
    ok = view(
        "FET",
        major=False,
        opportunity=True,
        filters_passed=True,
        quant_score=40.0,
        daily=None,
        hourly_trend=1,
        conviction=85.0,
        conviction_age_h=2.0,
    )
    low = replace(ok, asset="PEPE", quant_score=20.0)
    rejected = replace(ok, asset="HYPE", filters_passed=False)
    assert score_asset(ok, P, use_ai=True).eligible
    assert not score_asset(low, P, use_ai=True).eligible
    assert not score_asset(rejected, P, use_ai=True).eligible


def test_speculative_share_follows_conviction_within_bounds() -> None:
    majors = {"BTC": view("BTC"), "ETH": view("ETH")}
    spec = view(
        "FET",
        major=False,
        opportunity=True,
        filters_passed=True,
        quant_score=70.0,
        daily=None,
        hourly_trend=1,
    )
    low = decide(
        {**majors, "FET": replace(spec, conviction=50.0, conviction_age_h=1.0)},
        empty(),
        BotContext(),
        P,
    )
    high = decide(
        {**majors, "FET": replace(spec, conviction=100.0, conviction_age_h=1.0)},
        empty(),
        BotContext(),
        P,
    )
    assert P.spec_min - 1e-9 <= low.spec_share <= high.spec_share <= P.spec_max + 1e-9
    assert high.targets["FET"] > low.targets["FET"]


def test_whole_budget_is_usable_and_buys_capped_by_cash() -> None:
    assets = {a: view(a) for a in ("BTC", "ETH", "SOL", "XRP")}
    d = decide(assets, empty(200.0), BotContext(), P)
    spent = sum(s.amount_usd + s.est_fee_usd for s in d.signals if s.action == "buy")
    assert 190.0 <= spent <= 200.0 + 1e-6


def test_buys_not_allowed_still_sells() -> None:
    pocket = Pocket(cash_usd=100.0, positions={"BTC": Position("BTC", 1.0, 200.0)})
    d = decide({"BTC": view("BTC"), "ETH": view("ETH")}, pocket, BotContext(buys_allowed=False), P)
    assert buys(d) == {}
    assert any(s.action == "sell" and s.rule == "hard_stop" for s in d.signals)  # -50 %


def test_stops_and_exit() -> None:
    pocket = Pocket(
        cash_usd=0.0,
        positions={
            "BTC": Position("BTC", 1.0, 170.0),  # -41 % : stop dur
            "ETH": Position("ETH", 1.0, 140.0),  # -28 %, tendance baissiere : stop loss
            "SOL": Position("SOL", 1.0, 100.0),  # tendance baissiere franche : sortie
        },
    )
    assets = {
        "BTC": view("BTC"),
        "ETH": view("ETH", daily=trend(False), hourly_trend=-1),
        "SOL": view("SOL", daily=trend(False), hourly_trend=-1),
    }
    rules = {s.asset: s.rule for s in decide(assets, pocket, BotContext(), P).signals}
    assert rules == {"BTC": "hard_stop", "ETH": "stop_loss", "SOL": "exit"}


def test_take_profit_partial_and_delayed_by_conviction() -> None:
    pocket = Pocket(cash_usd=0.0, positions={"BTC": Position("BTC", 3.0, 90.0)})  # +11 %
    plain = decide({"BTC": view("BTC")}, pocket, BotContext(), P)
    tp = [s for s in plain.signals if s.rule == "take_profit"]
    assert tp and tp[0].qty == pytest.approx(1.0)
    convinced = decide(
        {"BTC": view("BTC", conviction=90.0, conviction_age_h=1.0)}, pocket, BotContext(), P
    )
    assert not [s for s in convinced.signals if s.rule == "take_profit"]


def test_fees_included_and_idempotent() -> None:
    assets = {a: view(a) for a in ("BTC", "ETH", "SOL")}
    pocket = empty(200.0)
    d1 = decide(assets, pocket, BotContext(), P)
    assert all(s.est_fee_usd >= 0 and s.inputs["combined"] is not None for s in d1.signals)
    taker = P.model_copy(update={"use_limit_orders": False})
    d_taker = decide(assets, pocket, BotContext(), taker)
    assert all(s.est_fee_usd == pytest.approx(s.amount_usd * 0.0009) for s in d_taker.signals)
    after = apply_signals(pocket, d1.signals, {a: 100.0 for a in assets}, P)
    d2 = decide(assets, after, BotContext(), P)
    assert d2.signals == []


def test_counterfactual_without_ai_equals_neutral_views() -> None:
    assets = {
        "BTC": view("BTC", conviction=90.0, conviction_age_h=1.0, sentiment=0.5),
        "ETH": view("ETH", conviction=20.0, conviction_age_h=1.0),
    }
    neutral = {a: replace(v, conviction=None, sentiment=None) for a, v in assets.items()}
    a = decide(assets, empty(), BotContext(use_ai=False), P)
    b = decide(neutral, empty(), BotContext(), P)
    assert buys(a) == pytest.approx(buys(b))
