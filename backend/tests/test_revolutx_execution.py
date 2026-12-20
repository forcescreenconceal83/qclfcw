# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Planification d'un ordre Revolut X depuis une recommandation (ADR-021). Tests avant code."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from app.revolutx.execution import (
    ExecutionGate,
    ExecutionLimits,
    MarketQuote,
    PairRule,
    plan_order,
)

OPEN_GATE = ExecutionGate(enabled=True, entries_allowed=True)
LIMITS = ExecutionLimits(max_order_usd=500.0, daily_max_usd=2000.0)
RATES = {"USD": 1.0, "EUR": 1.1}


def pair(symbol: str, base_step: str = "0.0001", quote_step: str = "0.01") -> PairRule:
    base, quote = symbol.split("/")
    return PairRule(
        symbol=symbol,
        base=base,
        quote=quote,
        base_step=Decimal(base_step),
        quote_step=Decimal(quote_step),
        min_base=Decimal("0.001"),
        min_quote=Decimal("1"),
        active=True,
    )


PAIRS = {p.symbol: p for p in (pair("SOL/USD"), pair("BTC/USD", "0.00000001"), pair("BTC/EUR"))}
TICKERS = {
    "SOL/USD": MarketQuote(bid=99.9, ask=100.1, mid=100.0),
    "BTC/USD": MarketQuote(bid=59_990.0, ask=60_010.0, mid=60_000.0),
    "BTC/EUR": MarketQuote(bid=54_540.0, ask=54_560.0, mid=54_545.45),
}


def rec(
    action: str, asset: str, amount: float, qty: float, price: float, **kw: Any
) -> dict[str, Any]:
    return {
        "action": action,
        "asset": asset,
        "amount_usd": amount,
        "qty": qty,
        "price_usd": price,
        "fraction_of_holding": kw.get("fraction"),
        "rule": kw.get("rule", "trend_exit" if action == "sell" else "trend_buy"),
        "inputs": {"score": 1.0},
    }


def plan(r: dict[str, Any], **kw: Any):  # type: ignore[no-untyped-def]
    args: dict[str, Any] = {
        "order_type": "market",
        "confirm_amount_usd": r["amount_usd"],
        "gate": OPEN_GATE,
        "limits": LIMITS,
        "snapshot_id": 7,
        "snapshot_age_s": 60.0,
        "executed_today_usd": 0.0,
        "available": {"SOL": 4.56789, "USD": 1000.0, "EUR": 0.0},
        "pairs": PAIRS,
        "tickers": TICKERS,
        "rates": RATES,
    }
    args.update(kw)
    return plan_order(r, **args)


def test_market_sell_rounds_down_to_step_and_sells_available() -> None:
    p = plan(rec("sell", "SOL", 456.78, 4.56789, 100.0, fraction=1.0))
    assert p.allowed, p.blockers
    assert p.symbol == "SOL/USD" and p.side == "sell"
    assert p.body is not None
    assert p.body["symbol"] == "SOL-USD"
    assert p.body["order_configuration"] == {"market": {"base_size": "4.5678"}}
    assert p.est_amount_usd == pytest.approx(456.78)
    assert p.est_fee_usd == pytest.approx(456.78 * 0.0009)


def test_gates_block_but_plan_is_still_shown() -> None:
    p = plan(
        rec("sell", "SOL", 100.0, 1.0, 100.0),
        gate=ExecutionGate(enabled=False, entries_allowed=True),
    )
    assert not p.allowed
    assert not any("live" in b.lower() for b in p.blockers)  # compte reel, hors mode live
    assert any("configuration" in b.lower() for b in p.blockers)
    assert p.symbol == "SOL/USD" and p.body is not None


def test_kill_switch_blocks_buys_only() -> None:
    gate = ExecutionGate(enabled=True, entries_allowed=False)
    buy = plan(rec("buy", "BTC", 300.0, 0.005, 60_000.0), gate=gate)
    sell = plan(rec("sell", "SOL", 100.0, 1.0, 100.0), gate=gate)
    assert not buy.allowed and any("kill switch" in b.lower() for b in buy.blockers)
    assert sell.allowed


def test_buy_uses_quote_with_enough_cash_and_converts() -> None:
    p = plan(
        rec("buy", "BTC", 300.0, 0.005, 60_000.0),
        available={"USD": 50.0, "EUR": 400.0},
    )
    assert p.allowed, p.blockers
    assert p.symbol == "BTC/EUR"
    assert p.body is not None
    assert p.body["order_configuration"] == {"market": {"quote_size": "272.72"}}


def test_buy_without_cash_is_blocked() -> None:
    p = plan(rec("buy", "BTC", 300.0, 0.005, 60_000.0), available={"USD": 10.0, "EUR": 5.0})
    assert not p.allowed and any("cash" in b.lower() for b in p.blockers)


def test_stale_snapshot_and_price_drift() -> None:
    stale = plan(rec("sell", "SOL", 100.0, 1.0, 100.0), snapshot_age_s=3600.0)
    assert not stale.allowed and any("minutes" in b for b in stale.blockers)
    drift = plan(rec("sell", "SOL", 100.0, 1.0, 95.0))
    assert not drift.allowed and any("prix" in b.lower() for b in drift.blockers)


def test_order_and_daily_caps() -> None:
    big = plan(
        rec("buy", "BTC", 600.0, 0.01, 60_000.0),
        available={"USD": 5000.0},
    )
    assert not big.allowed and any("par ordre" in b for b in big.blockers)
    daily = plan(rec("sell", "SOL", 400.0, 4.0, 100.0), executed_today_usd=1800.0)
    assert not daily.allowed and any("jour" in b for b in daily.blockers)


def test_minimum_size_and_confirmation() -> None:
    tiny = plan(rec("sell", "SOL", 0.05, 0.0005, 100.0))
    assert not tiny.allowed and any("minimum" in b for b in tiny.blockers)
    wrong = plan(rec("sell", "SOL", 100.0, 1.0, 100.0), confirm_amount_usd=90.0)
    assert not wrong.allowed and any("confirm" in b.lower() for b in wrong.blockers)
    preview = plan(rec("sell", "SOL", 100.0, 1.0, 100.0), confirm_amount_usd=None)
    assert preview.allowed  # previsualisation : pas encore de confirmation demandee


def test_limit_post_only_at_best_price_without_fee() -> None:
    buy = plan(rec("buy", "BTC", 300.0, 0.005, 60_000.0), order_type="limit")
    assert buy.body is not None
    cfg = buy.body["order_configuration"]["limit"]
    assert cfg["price"] == "59990.00" and cfg["quote_size"] == "300.00"
    assert cfg["execution_instructions"] == ["post_only"]
    assert buy.est_fee_usd == 0.0
    sell = plan(rec("sell", "SOL", 100.0, 1.0, 100.0), order_type="limit")
    assert sell.body is not None
    assert sell.body["order_configuration"]["limit"]["price"] == "100.10"


def test_client_order_id_is_deterministic() -> None:
    r = rec("sell", "SOL", 100.0, 1.0, 100.0)
    a, b = plan(r), plan(r)
    c = plan(r, snapshot_id=8)
    assert a.client_order_id == b.client_order_id != c.client_order_id
    assert a.body is not None and a.body["client_order_id"] == a.client_order_id


# ---------------------------------------------------------------------------
# Pourcentage d'execution


def test_sell_fraction_scales_quantity_and_confirmation() -> None:
    r = rec("sell", "SOL", 400.0, 4.0, 100.0)
    p = plan(r, fraction=0.5, confirm_amount_usd=200.0)
    assert p.allowed, p.blockers
    assert p.fraction == 0.5
    assert p.body is not None
    assert p.body["order_configuration"] == {"market": {"base_size": "2.0000"}}
    assert p.est_amount_usd == pytest.approx(200.0)
    # le montant confirme doit etre celui du pourcentage, pas celui du conseil complet
    full = plan(r, fraction=0.5, confirm_amount_usd=400.0)
    assert not full.allowed and any("confirm" in b.lower() for b in full.blockers)


def test_full_position_sell_fraction_uses_available_quantity() -> None:
    r = rec("sell", "SOL", 456.78, 4.56789, 100.0, fraction=1.0)
    p = plan(r, fraction=0.5, confirm_amount_usd=228.39)
    assert p.allowed, p.blockers
    assert p.body is not None
    assert p.body["order_configuration"] == {"market": {"base_size": "2.2839"}}


def test_buy_fraction_scales_quote_size_and_cash_check() -> None:
    r = rec("buy", "BTC", 600.0, 0.01, 60_000.0)
    p = plan(r, fraction=0.5, confirm_amount_usd=300.0, available={"USD": 350.0})
    assert p.allowed, p.blockers  # 300 $ sous le plafond de 500 $ et couvert par le cash
    assert p.body is not None
    assert p.body["order_configuration"] == {"market": {"quote_size": "300.00"}}


def test_fraction_lets_a_large_order_fit_under_the_cap() -> None:
    r = rec("sell", "SOL", 1000.0, 10.0, 100.0)
    over = plan(r, available={"SOL": 10.0})
    assert not over.allowed and any("par ordre" in b for b in over.blockers)
    under = plan(r, fraction=0.45, confirm_amount_usd=450.0, available={"SOL": 10.0})
    assert under.allowed, under.blockers


def test_invalid_fraction_is_blocked() -> None:
    r = rec("sell", "SOL", 100.0, 1.0, 100.0)
    for bad in (0.0, -0.1, 1.5):
        p = plan(r, fraction=bad, confirm_amount_usd=None)
        assert not p.allowed and any("pourcentage" in b.lower() for b in p.blockers)
