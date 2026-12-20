# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Briques de l'arene sur series synthetiques : valeurs connues, chauffe, aucune fuite du futur."""

from __future__ import annotations

import numpy as np
import pytest

from app.arena.bricks import indicators as ind
from app.arena.bricks.compute import PairContext, compute_brick
from app.arena.bricks.conditions import evaluate, predicate_mask, snapshot
from app.arena.bricks.exits import (
    first_above,
    first_at_or_below,
    first_below,
    next_true_index,
)
from app.arena.bricks.external import Externals, ExternalSeries, align_asof
from app.arena.bricks.specs import (
    AnyBrick,
    Bollinger,
    Donchian,
    Funding,
    MaCross,
    ModelForecast,
    Roc,
    Rsi,
    Sentiment,
    Volatility,
    Vwap,
    brick_key,
    warmup_bars,
)
from app.arena.genome import parse_rule_genome
from app.arena.market import PairBars
from app.arena.store import STEP_MS, FloatArray, IntArray

T0 = 1_767_225_600_000  # 2026-01-01 00:00 UTC


def minutes(n: int) -> IntArray:
    return T0 + np.arange(n, dtype=np.int64) * STEP_MS


def bars_from_close(close: FloatArray, spread: float = 0.5) -> PairBars:
    close = np.asarray(close, dtype=np.float64)
    opn = np.concatenate(([close[0]], close[:-1]))
    return PairBars(
        open=opn,
        high=np.maximum(opn, close) + spread,
        low=np.minimum(opn, close) - spread,
        close=close,
        volume=np.full(close.shape[0], 10.0),
    )


def random_walk(n: int, seed: int = 7) -> FloatArray:
    rng = np.random.default_rng(seed)
    return 100.0 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))


TECHNICAL: list[AnyBrick] = [
    MaCross(fast=5, slow=20, kind="ema"),
    MaCross(fast=5, slow=20, kind="sma"),
    Donchian(period=20),
    Rsi(period=14),
    Bollinger(period=20, width=2.0),
    Vwap(period=30),
    Volatility(period=30, method="std"),
    Volatility(period=30, method="atr"),
    Roc(period=15),
]


# --- valeurs connues -----------------------------------------------------------------------------


def test_sma_ema_known_values() -> None:
    x = np.arange(1.0, 11.0)
    s = ind.sma(x, 3)
    assert np.isnan(s[:2]).all() and s[2] == pytest.approx(2.0) and s[9] == pytest.approx(9.0)
    e = ind.ema(x, 3)
    # alpha = 0,5, amorce sur x[0] : e1 = 1,5 ; e2 = 2,25
    assert np.isnan(e[:2]).all() and e[2] == pytest.approx(2.25)
    assert np.allclose(ind.ema(np.full(50, 7.0), 10)[9:], 7.0)


def test_ma_cross_sign() -> None:
    up = np.linspace(100, 200, 300)
    v = ind.ma_cross(up, 5, 50, "ema")
    assert (v[60:] > 0).all()
    assert np.allclose(ind.ma_cross(np.full(100, 3.0), 5, 20, "sma")[19:], 0.0)


def test_rsi_known_values() -> None:
    assert np.allclose(ind.rsi(np.linspace(1, 100, 100), 14)[14:], 100.0)
    assert np.allclose(ind.rsi(np.linspace(100, 1, 100), 14)[14:], 0.0)
    assert np.allclose(ind.rsi(np.full(100, 5.0), 14)[14:], 50.0)
    zigzag = 100 + np.tile([0.0, 1.0], 200)
    assert ind.rsi(zigzag, 14)[-1] == pytest.approx(50.0, abs=4.0)


def test_donchian_position_known_values() -> None:
    high = np.array([10.0, 12.0, 11.0, 15.0, 13.0])
    low = np.array([8.0, 9.0, 7.0, 10.0, 9.0])
    close = np.array([9.0, 11.0, 10.0, 16.0, 7.0])
    pos = ind.donchian_position(high, low, close, 3)
    assert np.isnan(pos[:3]).all()
    # i = 3 : canal [7, 12] des bougies 0..2, close 16 -> (16 - 7) / 5 = 1,8 (cassure haute)
    assert pos[3] == pytest.approx(1.8)
    # i = 4 : canal [7, 15] des bougies 1..3, close 7 -> 0
    assert pos[4] == pytest.approx(0.0)


def test_bollinger_known_values() -> None:
    assert np.allclose(ind.bollinger_pctb(np.full(40, 50.0), 20, 2.0)[19:], 0.5)
    x = np.array([1.0, 3.0, 1.0, 3.0])
    # n = 4 : moyenne 2, ecart-type 1, bandes [0, 4] pour une largeur de 2 -> close 3 : %B 0,75
    assert ind.bollinger_pctb(x, 4, 2.0)[3] == pytest.approx(0.75)


def test_vwap_known_values() -> None:
    h = np.array([11.0, 21.0])
    lo = np.array([9.0, 19.0])
    c = np.array([10.0, 20.0])
    v = np.array([1.0, 3.0])
    # VWAP = (10 x 1 + 20 x 3) / 4 = 17,5 ; ecart = 20 / 17,5 - 1
    assert ind.vwap_deviation(h, lo, c, v, 2)[1] == pytest.approx(20 / 17.5 - 1)


def test_volatility_and_roc_known_values() -> None:
    assert np.allclose(ind.volatility_std(np.full(50, 10.0), 10)[10:], 0.0)
    bars = bars_from_close(np.full(60, 100.0), spread=1.0)
    # barres plates a 100 avec plus haut 101 et plus bas 99 : ATR 2, ratio 0,02
    assert np.allclose(ind.atr_ratio(bars.high, bars.low, bars.close, 14)[14:], 0.02)
    c = np.array([100.0, 110.0, 121.0, 133.1])
    r = ind.roc(c, 2)
    assert np.isnan(r[:2]).all() and r[2] == pytest.approx(0.21) and r[3] == pytest.approx(0.21)


# --- chauffe et fuite du futur -------------------------------------------------------------------


@pytest.mark.parametrize("spec", TECHNICAL, ids=brick_key)
def test_no_nan_after_warmup(spec: AnyBrick) -> None:
    n = 600
    close = random_walk(n)
    bars = bars_from_close(close)
    values = compute_brick(spec, "BTC/USDT", minutes(n), bars)
    w = warmup_bars(spec)
    assert values.shape == (n,)
    assert not np.isnan(values[w:]).any()
    assert np.isnan(values[:w]).all()


@pytest.mark.parametrize("spec", TECHNICAL, ids=brick_key)
def test_no_lookahead(spec: AnyBrick) -> None:
    n = 500
    close = random_walk(n)
    bars = bars_from_close(close)
    before = compute_brick(spec, "BTC/USDT", minutes(n), bars)
    rng = np.random.default_rng(3)
    for cut in (100, 250, 499):
        noisy = close.copy()
        noisy[cut:] *= 1 + rng.normal(0, 0.05, n - cut)
        nb = bars_from_close(noisy)
        # la bougie cut change, la precedente doit garder ses valeurs (open de cut = close cut-1)
        after = compute_brick(spec, "BTC/USDT", minutes(n), nb)
        assert np.array_equal(before[:cut], after[:cut], equal_nan=True), cut


# --- briques externes ----------------------------------------------------------------------------


def test_align_asof_uses_only_available_values() -> None:
    ts = minutes(10)
    # valeur A disponible a la cloture de la bougie 2 exactement, B pendant la bougie 6
    series = ExternalSeries(
        available_ts=np.array([T0 + 6 * STEP_MS + 30_000, T0 + 3 * STEP_MS], dtype=np.int64),
        values=np.array([2.0, 1.0]),
    )
    out = align_asof(ts, series)
    assert np.isnan(out[:2]).all()
    assert (out[2:6] == 1.0).all()  # bougie 2 cloturee a T0 + 3 min : A est utilisable
    assert (out[6:] == 2.0).all()  # B disponible a T0 + 6,5 min, cloture de la bougie 6 a 7 min


def test_align_asof_event_after_availability_and_max_age() -> None:
    ts = minutes(10)
    s = ExternalSeries(
        available_ts=np.array([T0], dtype=np.int64),
        values=np.array([5.0]),
        event_ts=np.array([T0 + 4 * STEP_MS], dtype=np.int64),
        max_age_ms=3 * STEP_MS,
    )
    out = align_asof(ts, s)
    # evenement a T0 + 4 min : utilisable a la cloture de la bougie 3, perime apres 3 minutes
    assert np.isnan(out[:3]).all() and (out[3:7] == 5.0).all() and np.isnan(out[7:]).all()
    assert np.isnan(align_asof(ts, None)).all()


def test_align_asof_no_lookahead() -> None:
    ts = minutes(30)
    rng = np.random.default_rng(1)
    avail = np.sort(rng.integers(T0, T0 + 30 * STEP_MS, 20)).astype(np.int64)
    vals = rng.normal(size=20)
    base = align_asof(ts, ExternalSeries(avail, vals))
    for i in range(30):
        decision = T0 + (i + 1) * STEP_MS
        future = avail > decision
        changed = vals.copy()
        changed[future] += 100.0
        out = align_asof(ts, ExternalSeries(avail, changed))
        assert np.array_equal(out[: i + 1], base[: i + 1], equal_nan=True)


def test_external_bricks_through_compute() -> None:
    n = 5
    ts = minutes(n)
    bars = bars_from_close(np.full(n, 100.0))
    ext = Externals(
        forecasts={("kronos-mini", "BTC/USDT"): ExternalSeries(ts[:1], np.array([0.01]))},
        sentiment={"BTC/USDT": ExternalSeries(ts[2:3], np.array([0.4]))},
        funding={"BTC/USDT": ExternalSeries(ts[:1], np.array([0.0001]))},
    )
    fc = compute_brick(ModelForecast(model_id="kronos-mini"), "BTC/USDT", ts, bars, ext)
    assert (fc == 0.01).all()
    sent = compute_brick(Sentiment(), "BTC/USDT", ts, bars, ext)
    assert np.isnan(sent[:1]).all() and (sent[2:] == 0.4).all()
    assert (compute_brick(Funding(), "BTC/USDT", ts, bars, ext) == 0.0001).all()
    # autre modele ou autre paire : aucune donnee, NaN partout
    other = compute_brick(ModelForecast(model_id="chronos-bolt"), "BTC/USDT", ts, bars, ext)
    assert np.isnan(other).all()
    assert np.isnan(compute_brick(Sentiment(), "ETH/USDT", ts, bars, ext)).all()


# --- conditions et cache -------------------------------------------------------------------------


def test_predicates_and_tree() -> None:
    v = np.array([np.nan, 1.0, 3.0, 2.0, 5.0, 1.0])
    assert predicate_mask(v, "gt", 2.0).tolist() == [False, False, True, False, True, False]
    assert predicate_mask(v, "lt", 2.0).tolist() == [False, True, False, False, False, True]
    assert predicate_mask(v, "cross_above", 2.5).tolist() == [
        False, False, True, False, True, False,
    ]  # fmt: skip
    assert predicate_mask(v, "cross_below", 2.5).tolist() == [
        False, False, False, True, False, True,
    ]  # fmt: skip

    g = parse_rule_genome(
        {
            "kind": "rules",
            "pairs": ["BTC/USDT"],
            "entry": {
                "type": "or",
                "children": [
                    {"type": "predicate", "brick": {"brick": "roc", "period": 1}, "op": "gt",
                     "threshold": 0.05},
                    {
                        "type": "and",
                        "children": [
                            {"type": "predicate", "brick": {"brick": "roc", "period": 2},
                             "op": "lt", "threshold": 0.0},
                            {"type": "predicate", "brick": {"brick": "roc", "period": 1},
                             "op": "gt", "threshold": 0.0},
                        ],
                    },
                ],
            },
            "stop_loss": 0.02,
            "take_profit": 0.02,
            "max_hold_minutes": 60,
            "position_size": 0.5,
        }
    )  # fmt: skip
    close = np.array([100.0, 110.0, 100.0, 101.0, 90.0, 95.0])
    ctx = PairContext("BTC/USDT", minutes(6), bars_from_close(close))
    mask = evaluate(g.entry, ctx.series)
    # roc1 : nan, .10, -.09, .01, -.109, .056 ; roc2 : nan, nan, 0, -.0818, -.1, -.0594
    assert mask.tolist() == [False, True, False, True, False, True]
    snap = snapshot(g.entry, ctx.series, 3)
    assert snap["roc(period=1)"] == pytest.approx(0.01)
    assert snapshot(g.entry, ctx.series, 0)["roc(period=1)"] is None


def test_pair_context_cache_is_bounded_and_shared() -> None:
    ctx = PairContext("BTC/USDT", minutes(100), bars_from_close(random_walk(100)), max_cached=2)
    a = ctx.series(Rsi(period=14))
    assert ctx.series(Rsi(period=14)) is a
    ctx.series(Roc(period=3))
    ctx.series(Roc(period=4))
    assert ctx.series(Rsi(period=14)) is not a  # evince puis recalcule
    assert np.array_equal(ctx.series(Rsi(period=14)), a, equal_nan=True)
    with pytest.raises(ValueError):
        a[0] = 1.0  # series partagees en lecture seule


# --- sorties -------------------------------------------------------------------------------------


def test_exit_searches() -> None:
    assert next_true_index(np.array([False, True, False, False, True, False])).tolist() == [
        1, 1, 4, 4, 4, 6,
    ]  # fmt: skip
    low = np.array([10.0, 9.0, 8.0, 7.0])
    high = np.array([11.0, 12.0, 13.0, 14.0])
    assert first_below(low, 0, 4, 8.0) == 3  # strictement sous 8
    assert first_at_or_below(low, 0, 4, 8.0) == 2
    assert first_below(low, 0, 3, 7.0) is None
    assert first_above(high, 1, 4, 12.0) == 2
    assert first_above(high, 0, 4, 20.0) is None
