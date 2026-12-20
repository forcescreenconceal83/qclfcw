# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Coupe-circuits d'AutoCryptoBot (ADR-028) : larges pour les pertes, stricts pour les anomalies."""

from __future__ import annotations

import pytest

from app.risk.autobot_limits import (
    AUTOBOT_MAX_BUDGET_EUR,
    AutobotLimits,
    BreakerInput,
    check_breakers,
    validate_budget,
)

L = AutobotLimits()


def state(**kw: object) -> BreakerInput:
    base: dict[str, object] = {
        "budget_usd": 216.0,
        "equity_usd": 216.0,
        "day_start_equity_usd": 216.0,
        "orders_today": 0,
        "max_orders_same_asset_10min": 0,
        "consecutive_refusals": 0,
        "kill_switch": False,
        "ledger_mismatch": False,
        "cash_missing": False,
        "daily_candle_age_h": 5.0,
        "hourly_candle_age_h": 0.5,
    }
    base.update(kw)
    return BreakerInput(**base)  # type: ignore[arg-type]


def actions(s: BreakerInput) -> set[str]:
    return {b.action for b in check_breakers(s, L)}


def test_budget_is_hard_capped_at_200_eur() -> None:
    assert AUTOBOT_MAX_BUDGET_EUR == 200.0
    assert validate_budget(150.0) == 150.0
    with pytest.raises(ValueError):
        validate_budget(200.01)
    with pytest.raises(ValueError):
        validate_budget(0.0)
    # une limite passee en parametre ne peut pas relever le plafond
    with pytest.raises(ValueError):
        validate_budget(500.0, AutobotLimits(max_budget_eur=1000.0))


def test_nothing_triggers_in_normal_conditions() -> None:
    assert check_breakers(state(), L) == []


def test_courageous_loss_thresholds() -> None:
    # -40 % depuis le debut du run, perte etalee sur plusieurs jours : on continue
    assert actions(state(equity_usd=216.0 * 0.6, day_start_equity_usd=216.0 * 0.62)) == set()
    assert actions(state(equity_usd=216.0 * 0.5)) == {"pause"}  # -50 % : pause des achats
    day = state(equity_usd=216.0 * 0.74, day_start_equity_usd=216.0)
    assert actions(day) == {"no_buy_today"}  # -26 % sur la journee


def test_no_automatic_liquidation_action_exists() -> None:
    worst = state(equity_usd=1.0, day_start_equity_usd=216.0)
    assert "liquidate" not in actions(worst)


def test_technical_guards() -> None:
    assert actions(state(kill_switch=True)) == {"no_buy"}
    assert actions(state(orders_today=81)) == {"pause"}
    assert actions(state(max_orders_same_asset_10min=4)) == {"pause"}
    assert actions(state(consecutive_refusals=3)) == {"pause"}
    assert actions(state(ledger_mismatch=True)) == {"pause"}
    assert actions(state(cash_missing=True)) == {"pause"}
    assert actions(state(daily_candle_age_h=40.0)) == {"skip_cycle"}
    assert actions(state(hourly_candle_age_h=3.0)) == {"skip_cycle"}


def test_breakers_carry_reasons() -> None:
    (b,) = check_breakers(state(equity_usd=100.0), L)
    assert b.kind == "equity_floor" and "50 %" in b.reason
