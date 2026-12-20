# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regle de l'etage 3 (ADR-041) : du rejeu de l'agent aux ordres reels. Fonction pure."""

from __future__ import annotations

import pytest

from app.arena.live_plan import LivePosition, PlanInput, liquidation, plan_actions

MIN = 60_000
NOW = 1_800_000_000_000


def _inp(**kw: object) -> PlanInput:
    base: dict[str, object] = {
        "replay_entries": {},
        "positions": {},
        "busy": frozenset(),
        "prices": {"BTC/USDT": 100_000.0, "ETH/USDT": 4_000.0},
        "equity_usd": 70.0,
        "cash_usd": 70.0,
        "position_size": 0.5,
        "order_type": "limit",
        "now_ms": NOW,
        "entries_allowed": True,
        "entry_max_delay_ms": 10 * MIN,
        "min_amount_usd": 1.0,
    }
    base.update(kw)
    return PlanInput(**base)  # type: ignore[arg-type]


def test_nothing_to_do_when_live_matches_replay() -> None:
    pos = {"BTC/USDT": LivePosition("BTC/USDT", 0.0003, 100_000.0, NOW - 60 * MIN)}
    assert plan_actions(_inp(replay_entries={"BTC/USDT": NOW - 60 * MIN}, positions=pos)) == []


def test_fresh_replay_entry_is_bought_with_position_size_of_equity() -> None:
    [s] = plan_actions(_inp(replay_entries={"BTC/USDT": NOW - 3 * MIN}))
    assert (s.action, s.pair, s.asset, s.rule, s.order_type) == (
        "buy",
        "BTC/USDT",
        "BTC",
        "entry",
        "limit",
    )
    assert s.amount_usd == pytest.approx(35.0)
    assert s.qty == pytest.approx(35.0 / 100_000.0)
    assert s.decision_ts == NOW - 3 * MIN


def test_buy_is_capped_by_cash() -> None:
    [s] = plan_actions(_inp(replay_entries={"BTC/USDT": NOW - MIN}, cash_usd=20.0))
    assert s.amount_usd == pytest.approx(20.0)


def test_stale_entry_is_missed_not_chased() -> None:
    assert plan_actions(_inp(replay_entries={"BTC/USDT": NOW - 11 * MIN})) == []


def test_no_buy_when_entries_blocked_or_pair_busy_or_amount_too_small() -> None:
    entries = {"BTC/USDT": NOW - MIN}
    assert plan_actions(_inp(replay_entries=entries, entries_allowed=False)) == []
    assert plan_actions(_inp(replay_entries=entries, busy=frozenset({"BTC/USDT"}))) == []
    assert plan_actions(_inp(replay_entries=entries, cash_usd=0.5)) == []
    assert plan_actions(_inp(replay_entries={"SOL/USDT": NOW - MIN})) == []  # pas de prix


def test_position_no_longer_held_by_replay_is_sold_at_market() -> None:
    pos = {"ETH/USDT": LivePosition("ETH/USDT", 0.01, 3_900.0, NOW - 90 * MIN)}
    [s] = plan_actions(_inp(positions=pos, entries_allowed=False))
    assert (s.action, s.pair, s.rule, s.order_type) == ("sell", "ETH/USDT", "exit", "market")
    assert s.qty == pytest.approx(0.01)
    assert s.amount_usd == pytest.approx(40.0)
    assert s.decision_ts == NOW - 90 * MIN


def test_replay_reentry_on_a_held_pair_with_new_entry_sells_old_position() -> None:
    # le rejeu est sorti puis rentre : la position reelle date de l'ancienne entree
    pos = {"BTC/USDT": LivePosition("BTC/USDT", 0.0003, 100_000.0, NOW - 120 * MIN)}
    out = plan_actions(_inp(replay_entries={"BTC/USDT": NOW - 2 * MIN}, positions=pos))
    assert [(s.action, s.rule) for s in out] == [("sell", "exit")]


def test_sell_on_busy_pair_waits() -> None:
    pos = {"ETH/USDT": LivePosition("ETH/USDT", 0.01, 3_900.0, NOW - 90 * MIN)}
    assert plan_actions(_inp(positions=pos, busy=frozenset({"ETH/USDT"}))) == []


def test_sells_come_before_buys_and_market_genome_buys_at_market() -> None:
    pos = {"ETH/USDT": LivePosition("ETH/USDT", 0.01, 3_900.0, NOW - 90 * MIN)}
    out = plan_actions(
        _inp(positions=pos, replay_entries={"BTC/USDT": NOW - MIN}, order_type="market")
    )
    assert [(s.action, s.order_type) for s in out] == [("sell", "market"), ("buy", "market")]


def test_liquidation_sells_everything_at_market() -> None:
    pos = {
        "ETH/USDT": LivePosition("ETH/USDT", 0.01, 3_900.0, NOW - 90 * MIN),
        "BTC/USDT": LivePosition("BTC/USDT", 0.0002, 99_000.0, NOW - 30 * MIN),
    }
    out = liquidation(pos, {"BTC/USDT": 100_000.0, "ETH/USDT": 4_000.0}, "demotion")
    assert {(s.pair, s.action, s.order_type, s.rule) for s in out} == {
        ("ETH/USDT", "sell", "market", "demotion"),
        ("BTC/USDT", "sell", "market", "demotion"),
    }
