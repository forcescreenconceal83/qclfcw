# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Passe rapide de l'arene (vectorbt) : coherence avec le simulateur fin, temoins, selection."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from app.arena.bricks.external import Externals, ExternalSeries
from app.arena.genome import AnyGenome, parse_rule_genome, witness_genome
from app.arena.market import MarketWindow, PairBars
from app.arena.population import generate_population
from app.arena.simulate import SimParams, simulate
from app.arena.store import STEP_MS, FloatArray, IntArray
from app.arena.sweep import FastResult, SweepParams, fast_pass, rank, select_top

T0 = 1_767_225_600_000
PAIR = "BTC/USDT"
# memes couts au marche dans les deux passes : demi-spread 0,01 % + slippage 0,05 %
FINE = SimParams(default_spread=0.0002, market_slippage=0.0005)
FAST = SweepParams(slippage=0.0006)


def minutes(n: int) -> IntArray:
    return T0 + np.arange(n, dtype=np.int64) * STEP_MS


def flat(n: int, price: float = 100.0) -> dict[str, FloatArray]:
    return {k: np.full(n, price) for k in ("open", "high", "low", "close")} | {
        "volume": np.full(n, 10.0)
    }


def window(cols: dict[str, FloatArray]) -> MarketWindow:
    return MarketWindow(ts=minutes(cols["close"].shape[0]), bars={PAIR: PairBars(**cols)})


def signals(ts: IntArray, entries: list[int], exits: list[int]) -> Externals:
    def series(on: list[int]) -> ExternalSeries:
        v = np.zeros(ts.shape[0])
        v[on] = 1.0
        return ExternalSeries(available_ts=ts + STEP_MS, values=v)

    return Externals(forecasts={("in", PAIR): series(entries), ("out", PAIR): series(exits)})


def pred(model: str) -> dict[str, Any]:
    return {
        "type": "predicate",
        "brick": {"brick": "model_forecast", "model_id": model},
        "op": "gt",
        "threshold": 0.05,
    }


def genome(**kw: Any) -> AnyGenome:
    base: dict[str, Any] = {
        "kind": "rules",
        "pairs": [PAIR],
        "entry": pred("in"),
        "exit": pred("out"),
        "stop_loss": 0.25,
        "take_profit": 1.0,
        "max_hold_minutes": 10080,
        "position_size": 0.5,
        "order_type": "market",
    }
    return parse_rule_genome(base | kw)


def random_walk_window(n: int, seed: int) -> MarketWindow:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
    opn = np.concatenate(([100.0], close[:-1]))
    return window(
        {
            "open": opn,
            "high": np.maximum(opn, close) * 1.0008,
            "low": np.minimum(opn, close) * 0.9992,
            "close": close,
            "volume": np.full(n, 5.0),
        }
    )


def test_two_passes_agree_on_a_simple_case() -> None:
    cols = flat(40)
    cols["open"][10:] = 110.0
    cols["high"][9:] = 110.0
    cols["close"][9:] = 110.0
    m = window(cols)
    e = signals(m.ts, [2, 20], [12, 30])
    g = genome()
    fast = fast_pass([g], m, FAST, externals=e)[0]
    fine = simulate(g, m, FINE, externals=e)
    assert fast.n_trades == fine.n_trades == 2
    assert fine.net_return > 0.04
    assert fast.net_return == pytest.approx(fine.net_return, abs=1e-3)


def test_two_passes_agree_on_stop_take_profit_and_max_hold() -> None:
    cols = flat(80)
    cols["low"][8] = 90.0  # stop du premier trade
    cols["high"][30] = 120.0  # prise de profit du second
    m = window(cols)
    e = signals(m.ts, [2, 20, 50], [])
    g = genome(exit=None, stop_loss=0.05, take_profit=0.1, max_hold_minutes=10)
    fast = fast_pass([g], m, FAST, externals=e)[0]
    fine = simulate(g, m, FINE, externals=e)
    assert [t.exit_reason for t in fine.trades] == ["stop", "take_profit", "max_hold"]
    assert fast.n_trades == 3
    assert fast.net_return == pytest.approx(fine.net_return, abs=2e-3)


def test_fast_pass_is_pessimistic_and_ranks_like_the_fine_pass() -> None:
    m = random_walk_window(3000, seed=4)
    pop = generate_population(seed=3, size=40, n_structures=10, pairs=[PAIR])
    genomes = [x.genome for x in pop]
    fast = fast_pass(genomes, m, SweepParams())
    fine = [simulate(g, m, SimParams()) for g in genomes]
    fr = np.array([r.net_return for r in fast])
    fi = np.array([r.net_return for r in fine])
    assert fr.mean() <= fi.mean()
    assert np.corrcoef(fr, fi)[0, 1] > 0.5


def test_fast_pass_deterministic_ordered_and_witnesses() -> None:
    m = random_walk_window(2000, seed=9)
    pop = generate_population(seed=1, size=12, n_structures=4, pairs=[PAIR])
    genomes = [x.genome for x in pop]
    a = fast_pass(genomes, m, SweepParams(agents_per_chunk=3))
    b = fast_pass(genomes, m, SweepParams(agents_per_chunk=5))
    assert a == b
    assert [r.index for r in a] == list(range(len(genomes)))
    cash = a[-2]
    hold = a[-1]
    assert cash.is_witness and cash.net_return == 0.0 and cash.n_trades == 0
    p = SweepParams()
    bars = m.bars[PAIR]
    expected = (
        float(bars.close[-1]) * (1 - p.slippage) * (1 - p.fee)
        / (float(bars.open[1]) * (1 + p.slippage) * (1 + p.fee)) - 1
    )  # fmt: skip
    assert hold.is_witness and hold.net_return == pytest.approx(expected)


def test_select_top_keeps_witnesses() -> None:
    res = [
        FastResult(0, "a", 0.1, -0.05, 10, 0.075),
        FastResult(1, "b", 0.3, -0.5, 10, 0.05),
        FastResult(2, "c", 0.2, -0.01, 10, 0.195),
        FastResult(3, "cash", 0.0, 0.0, 0, 0.0, True),
        FastResult(4, "hold", 0.5, -0.2, 1, 0.4, True),
    ]
    assert [r.index for r in rank(res)] == [4, 2, 0, 1, 3]
    assert select_top(res, 2) == [2, 0, 3, 4]
    assert select_top(res, 0) == [3, 4]


def test_missing_pair_rejected() -> None:
    m = window(flat(10))
    g = parse_rule_genome(genome().model_dump(mode="json") | {"pairs": ["ETH/USDT"]})
    with pytest.raises(ValueError):
        fast_pass([g], m)
    assert fast_pass([witness_genome("cash")], m)[0].net_return == 0.0
