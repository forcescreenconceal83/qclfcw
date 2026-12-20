# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Coupe-circuits et regles de l'etage 3 de l'arene (ADR-041). Fonctions pures."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.risk.arena_live_limits import (
    ARENA_LIVE_MAX_BUDGET_EUR,
    ArenaLiveLimits,
    LiveBreakerInput,
    agent_allocation,
    can_promote,
    check_breakers,
    demotion_reason,
    validate_budget,
)

L = ArenaLiveLimits()
NOW = datetime(2026, 11, 9, 3, 0, tzinfo=UTC)


def _input(**kw: object) -> LiveBreakerInput:
    base: dict[str, object] = {
        "sent_orders_today": 0,
        "max_sent_same_pair_10min": 0,
        "consecutive_refusals": 0,
        "kill_switch": False,
        "ledger_mismatch": False,
        "cash_missing": False,
        "candle_age_min": 2.0,
    }
    base.update(kw)
    return LiveBreakerInput(**base)  # type: ignore[arg-type]


def test_budget_is_capped_at_200_eur() -> None:
    assert ARENA_LIVE_MAX_BUDGET_EUR == 200.0
    assert validate_budget(150.0) == 150.0
    assert validate_budget(200.0) == 200.0
    with pytest.raises(ValueError, match="200"):
        validate_budget(200.01)
    with pytest.raises(ValueError):
        validate_budget(0.0)
    with pytest.raises(ValueError):
        validate_budget(-5.0)


def test_allocation_splits_budget_over_three_agents() -> None:
    assert agent_allocation(231.0, L) == pytest.approx(77.0)


def test_no_breaker_when_everything_is_fine() -> None:
    assert check_breakers(_input(), L) == []


def test_kill_switch_blocks_buys_only() -> None:
    kinds = {(b.kind, b.action) for b in check_breakers(_input(kill_switch=True), L)}
    assert kinds == {("kill_switch", "no_buy")}


def test_runaway_counts_sent_orders_only() -> None:
    assert check_breakers(_input(sent_orders_today=L.max_orders_per_day), L) == []
    b = check_breakers(_input(sent_orders_today=L.max_orders_per_day + 1), L)
    assert [(x.kind, x.action) for x in b] == [("runaway_day", "pause")]
    b = check_breakers(_input(max_sent_same_pair_10min=L.max_orders_same_pair_10min + 1), L)
    assert [(x.kind, x.action) for x in b] == [("runaway_pair", "pause")]


def test_refusals_ledger_and_cash_pause() -> None:
    b = check_breakers(_input(consecutive_refusals=L.max_consecutive_refusals), L)
    assert [x.kind for x in b] == ["refusals"]
    b = check_breakers(_input(ledger_mismatch=True, cash_missing=True), L)
    assert {x.kind for x in b} == {"ledger", "cash"}
    assert all(x.action == "pause" for x in b)


def test_stale_or_missing_candles_skip_the_cycle() -> None:
    for age in (None, L.max_candle_age_min + 0.1):
        b = check_breakers(_input(candle_age_min=age), L)
        assert [(x.kind, x.action) for x in b] == [("stale_data", "skip_cycle")]


def test_demotion_on_loss_of_allocation() -> None:
    assert demotion_reason(91.0, 100.0, -0.02, 0.15, L) is None
    code, reason = demotion_reason(89.9, 100.0, -0.02, 0.15, L) or ("", "")
    assert code == "live_loss"
    assert "10 %" in reason


def test_demotion_on_replay_drawdown() -> None:
    code, _ = demotion_reason(99.0, 100.0, -0.16, 0.15, L) or ("", "")
    assert code == "drawdown"
    assert demotion_reason(99.0, 100.0, -0.15, 0.15, L) is None


def test_promotion_needs_a_free_slot_and_a_week_since_the_last() -> None:
    ok, _ = can_promote(0, None, NOW, L)
    assert ok
    ok, why = can_promote(3, None, NOW, L)
    assert not ok and "3" in why
    ok, why = can_promote(1, NOW - timedelta(days=6), NOW, L)
    assert not ok and "7" in why
    ok, _ = can_promote(1, NOW - timedelta(days=7), NOW, L)
    assert ok
