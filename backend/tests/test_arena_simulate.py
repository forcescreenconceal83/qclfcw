# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Simulateur fin de l'arene (ADR-031, P6) : frais maker / taker, ordres limite traverses,
non-execution, aucune fuite du futur, idempotence, cas calcule a la main.

Les signaux sont pilotes par une brique externe `model_forecast:sig` (valeur 1 aux bougies de
decision voulues), ce qui fixe exactement les instants de decision.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import numpy as np
import pytest

from app.arena import simulate as sim
from app.arena.bricks.external import Externals, ExternalSeries  # noqa: E402
from app.arena.genome import parse_rule_genome, witness_genome  # noqa: E402
from app.arena.market import MarketWindow, PairBars  # noqa: E402
from app.arena.store import STEP_MS, FloatArray, IntArray  # noqa: E402

T0 = 1_767_225_600_000
PAIR = "BTC/USDT"


def minutes(n: int) -> IntArray:
    return T0 + np.arange(n, dtype=np.int64) * STEP_MS


def flat_bars(n: int, price: float = 100.0) -> dict[str, FloatArray]:
    return {k: np.full(n, price) for k in ("open", "high", "low", "close")} | {
        "volume": np.full(n, 10.0)
    }


def window(cols: dict[str, FloatArray], pair: str = PAIR) -> MarketWindow:
    n = cols["close"].shape[0]
    return MarketWindow(ts=minutes(n), bars={pair: PairBars(**cols)})


def signal(ts: IntArray, on: list[int]) -> ExternalSeries:
    values = np.zeros(ts.shape[0])
    values[on] = 1.0
    # disponible a la cloture de la bougie : utilisable pour la decision de cette bougie
    return ExternalSeries(available_ts=ts + STEP_MS, values=values)


def pred(model: str) -> dict[str, Any]:
    return {
        "type": "predicate",
        "brick": {"brick": "model_forecast", "model_id": model},
        "op": "gt",
        "threshold": 0.05,
    }


def genome(**kw: Any) -> Any:
    base: dict[str, Any] = {
        "kind": "rules",
        "pairs": [PAIR],
        "entry": pred("sig-in"),
        "exit": None,
        "stop_loss": 0.25,
        "take_profit": 1.0,
        "max_hold_minutes": 10080,
        "position_size": 0.5,
        "order_type": "market",
        "limit_offset_bps": 0,
        "limit_ttl_minutes": 5,
    }
    base.update(kw)
    return parse_rule_genome(base)


def ext(ts: IntArray, entries: list[int], exits: list[int] | None = None) -> Externals:
    fc = {("sig-in", PAIR): signal(ts, entries)}
    if exits is not None:
        fc[("sig-out", PAIR)] = signal(ts, exits)
    return Externals(forecasts=fc)


NO_COST: dict[str, Any] = {"spreads": {}, "default_spread": 0.0, "market_slippage": 0.0}


def params(**kw: Any) -> Any:
    return sim.SimParams(**(NO_COST | kw))


# --- frais ---------------------------------------------------------------------------------------


def test_fee_constants_match_revolutx() -> None:
    from app.revolutx.execution import TAKER_FEE

    p = sim.SimParams()
    assert p.maker_fee == 0.0
    assert p.taker_fee == TAKER_FEE == 0.0009


def test_market_order_pays_taker_fee_both_sides() -> None:
    cols = flat_bars(20)
    m = window(cols)
    g = genome(max_hold_minutes=5)
    r = sim.simulate(g, m, params(), ext(m.ts, [2]))
    assert r.n_trades == 1
    t = r.trades[0]
    assert t.entry_liquidity == "taker" and t.exit_liquidity == "taker"
    assert t.exit_reason == "max_hold"
    assert t.entry_ts == int(m.ts[3]) and t.exit_ts == int(m.ts[8])
    # 500 engages a 100 : 5 unites, 0,45 de frais a l'achat et a la vente
    assert t.qty == pytest.approx(5.0)
    assert r.fees_paid == pytest.approx(0.9)
    assert r.final_equity == pytest.approx(1000.0 - 0.9)
    assert r.net_return == pytest.approx(-0.0009)
    assert r.taker_fills == 2 and r.maker_fills == 0


def test_limit_order_pays_zero_maker_fee() -> None:
    cols = flat_bars(30)
    cols["low"][4] = 99.9  # traverse le prix limite 99,95
    cols["high"][10] = 101.0  # traverse la prise de profit 99,95 x 1,01 = 100,9495
    m = window(cols)
    g = genome(order_type="limit", limit_offset_bps=5, take_profit=0.01, limit_ttl_minutes=5)
    r = sim.simulate(g, m, params(), ext(m.ts, [2]))
    assert r.n_trades == 1
    t = r.trades[0]
    limit = 100.0 * (1 - 5 / 10_000)
    tp = limit * 1.01
    assert t.entry_liquidity == "maker" and t.exit_liquidity == "maker"
    assert t.entry_price == pytest.approx(limit) and t.exit_price == pytest.approx(tp)
    assert t.entry_ts == int(m.ts[4]) and t.exit_ts == int(m.ts[10])
    assert t.exit_reason == "take_profit"
    assert r.fees_paid == 0.0
    qty = 500.0 / limit
    assert r.final_equity == pytest.approx(1000.0 + qty * (tp - limit))
    assert r.maker_fills == 2 and r.taker_fills == 0


# --- ordres limite non executes ------------------------------------------------------------------


def test_limit_touched_but_not_crossed_is_never_filled() -> None:
    cols = flat_bars(30)
    cols["low"][:] = 99.95  # touche exactement le prix limite, sans le traverser
    m = window(cols)
    g = genome(order_type="limit", limit_offset_bps=5, limit_ttl_minutes=5)
    r = sim.simulate(g, m, params(), ext(m.ts, [2]))
    assert r.n_trades == 0
    assert r.n_orders == 1 and r.n_unfilled == 1 and r.n_rejected == 0
    assert r.final_equity == pytest.approx(1000.0) and r.fees_paid == 0.0


def test_limit_cancelled_after_ttl_then_new_decision() -> None:
    cols = flat_bars(30)
    cols["low"][9] = 99.0  # trop tard pour le premier ordre (bougies 3 a 7), pas pour le second
    m = window(cols)
    g = genome(order_type="limit", limit_offset_bps=5, limit_ttl_minutes=5)
    r = sim.simulate(g, m, params(), ext(m.ts, [2, 7]))
    assert r.n_orders == 2 and r.n_unfilled == 1
    assert r.n_trades == 1 and r.trades[0].entry_ts == int(m.ts[9])
    assert r.trades[0].inputs["decision_ts"] == int(m.ts[7])


def test_post_only_rejected_when_it_would_cross() -> None:
    cols = flat_bars(30)
    cols["open"][3:] = 99.0
    cols["low"][3:] = 98.0
    cols["close"][3:] = 99.0
    cols["high"][3:] = 99.5
    m = window(cols)
    # decision a la cloture de 2 (100), limite 100 au-dessus de l'ask 99 a l'ouverture de 3
    g = genome(order_type="limit", limit_offset_bps=0)
    r = sim.simulate(g, m, params(), ext(m.ts, [2]))
    assert r.n_trades == 0 and r.n_rejected == 1 and r.n_unfilled == 1


# --- pas de fuite du futur -----------------------------------------------------------------------


def test_decision_at_close_executes_next_bar_open() -> None:
    cols = flat_bars(20)
    cols["open"][3] = 105.0
    cols["high"][3] = 105.0
    m = window(cols)
    r = sim.simulate(genome(max_hold_minutes=5), m, params(), ext(m.ts, [2]))
    t = r.trades[0]
    assert t.inputs["decision_ts"] == int(m.ts[2]) and t.inputs["close"] == 100.0
    assert t.entry_ts == int(m.ts[3]) and t.entry_price == pytest.approx(105.0)


def test_signal_on_last_bar_is_not_executed() -> None:
    cols = flat_bars(10)
    m = window(cols)
    r = sim.simulate(genome(), m, params(), ext(m.ts, [9]))
    assert r.n_trades == 0 and r.n_orders == 0


def test_future_bars_do_not_change_the_past() -> None:
    rng = np.random.default_rng(11)
    n = 400
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.003, n)))
    opn = np.concatenate(([100.0], close[:-1]))
    cols = {
        "open": opn,
        "high": np.maximum(opn, close) * 1.001,
        "low": np.minimum(opn, close) * 0.999,
        "close": close,
        "volume": np.full(n, 5.0),
    }
    g = genome(
        entry={"type": "predicate", "brick": {"brick": "roc", "period": 3}, "op": "lt",
               "threshold": -0.002},
        exit={"type": "predicate", "brick": {"brick": "rsi", "period": 7}, "op": "gt",
              "threshold": 60},
        order_type="limit", limit_offset_bps=2, stop_loss=0.01, take_profit=0.01,
        max_hold_minutes=60,
    )  # fmt: skip
    p = params(max_equity_points=10_000)
    base = sim.simulate(g, window(cols), p)
    assert base.n_trades >= 3
    cut = 250
    changed = {k: v.copy() for k, v in cols.items()}
    changed["close"][cut:] *= 1.05
    changed["high"][cut:] *= 1.06
    changed["low"][cut:] *= 0.97
    changed["open"][cut + 1 :] *= 1.05
    other = sim.simulate(g, window(changed), p)
    assert base.equity[:cut] == other.equity[:cut]
    done = [t for t in base.trades if t.exit_ts < int(minutes(n)[cut])]
    assert done and done == [t for t in other.trades if t.exit_ts < int(minutes(n)[cut])]
    for t in base.trades:
        assert t.entry_ts > t.inputs["decision_ts"]
        if t.exit_decision_ts is not None:
            assert t.exit_ts > t.exit_decision_ts


# --- idempotence ---------------------------------------------------------------------------------


def test_idempotent() -> None:
    cols = flat_bars(50)
    cols["low"][10] = 99.0
    cols["high"][20] = 102.0
    m = window(cols)
    g = genome(order_type="limit", limit_offset_bps=5, take_profit=0.01)
    e = ext(m.ts, [5, 25])
    a = sim.simulate(g, m, sim.SimParams(), e)
    b = sim.simulate(g, m, sim.SimParams(), e)
    assert asdict(a) == asdict(b)


# --- cas calcule a la main -----------------------------------------------------------------------


def test_hand_computed_case() -> None:
    """Deux trades au marche avec spread 0,1 %, slippage 0,05 %, taker 0,09 %.

    Trade 1 : decision a la cloture de 1 (100), achat a l'ouverture de 2 : 100 x 1,001 = 100,1 ;
    500 / 100 = 5 unites ; cout 500,5 + frais 0,45045. Prise de profit 2 % : 102,102, touchee
    en bougie 5 (ouverture 101, plus haut 103) ; vente 102,102 x 0,999 = 101,999898 ;
    produit 509,99949 - frais 0,45900.
    Trade 2 : decision a la cloture de 8, equity E2, 0,5 x E2 / 100 unites, achat 100,1 ; stop
    3 % a 97,097 ; la bougie 12 ouvre a 99 et descend a 96 : vente 97,097 x 0,999.
    """
    cols = flat_bars(20)
    cols["open"][5], cols["high"][5], cols["close"][5] = 101.0, 103.0, 100.0
    cols["open"][12], cols["low"][12], cols["close"][12] = 99.0, 96.0, 100.0
    m = window(cols)
    g = genome(take_profit=0.02, stop_loss=0.03)
    p = sim.SimParams(spreads={PAIR: 0.001}, market_slippage=0.0005)
    r = sim.simulate(g, m, p, ext(m.ts, [1, 8]))

    fee = 0.0009
    buy = 100.0 * (1 + 0.0005 + 0.0005)
    cash = 1000.0
    q1 = 500.0 / 100.0
    cash -= q1 * buy * (1 + fee)
    sell1 = 100.1 * 1.02 * (1 - 0.0005 - 0.0005)
    cash += q1 * sell1 * (1 - fee)
    e2 = cash
    q2 = 0.5 * e2 / 100.0
    cash -= q2 * buy * (1 + fee)
    sell2 = 100.1 * 0.97 * (1 - 0.0005 - 0.0005)
    cash += q2 * sell2 * (1 - fee)

    assert [t.exit_reason for t in r.trades] == ["take_profit", "stop"]
    assert r.trades[0].exit_price == pytest.approx(sell1, rel=1e-9)
    assert r.trades[1].exit_price == pytest.approx(sell2, rel=1e-9)
    assert r.final_equity == pytest.approx(cash, rel=0.01)
    assert r.final_equity == pytest.approx(cash, rel=1e-9)
    assert r.trades[0].pnl + r.trades[1].pnl == pytest.approx(cash - 1000.0, rel=1e-9)


# --- sorties -------------------------------------------------------------------------------------


def test_stop_has_priority_over_take_profit_in_same_bar() -> None:
    cols = flat_bars(20)
    cols["high"][6], cols["low"][6] = 110.0, 90.0
    m = window(cols)
    r = sim.simulate(genome(stop_loss=0.05, take_profit=0.05), m, params(), ext(m.ts, [2]))
    assert r.trades[0].exit_reason == "stop" and r.trades[0].exit_ts == int(m.ts[6])
    assert r.trades[0].exit_price == pytest.approx(95.0)


def test_stop_in_the_limit_fill_bar() -> None:
    cols = flat_bars(20)
    cols["low"][4] = 90.0  # remplit la limite 99,95 puis touche le stop dans la meme bougie
    m = window(cols)
    g = genome(order_type="limit", limit_offset_bps=5, stop_loss=0.05)
    r = sim.simulate(g, m, params(), ext(m.ts, [2]))
    t = r.trades[0]
    limit = 99.95
    stop = limit * 0.95
    assert t.exit_reason == "stop" and t.entry_ts == t.exit_ts == int(m.ts[4])
    assert t.exit_price == pytest.approx(stop)
    qty = 500.0 / limit
    assert r.final_equity == pytest.approx(1000.0 + qty * (stop - limit) - qty * stop * 0.0009)
    assert min(r.equity) > 0


def test_stop_gap_fills_at_open() -> None:
    cols = flat_bars(20)
    cols["open"][6], cols["low"][6] = 80.0, 79.0
    m = window(cols)
    r = sim.simulate(genome(stop_loss=0.05), m, params(), ext(m.ts, [2]))
    assert r.trades[0].exit_reason == "stop" and r.trades[0].exit_price == pytest.approx(80.0)


def test_signal_exit_market_and_limit_timeout() -> None:
    cols = flat_bars(30)
    m = window(cols)
    g = genome(exit=pred("sig-out"))
    r = sim.simulate(g, m, params(), ext(m.ts, [2], [6]))
    t = r.trades[0]
    assert t.exit_reason == "signal" and t.exit_decision_ts == int(m.ts[6])
    assert t.exit_ts == int(m.ts[7]) and t.exit_liquidity == "taker"
    assert t.inputs["exit_bricks"] == {"model_forecast:sig-out": 1.0}

    gl = genome(exit=pred("sig-out"), order_type="limit", limit_offset_bps=5, limit_ttl_minutes=3)
    cols2 = flat_bars(30)
    cols2["low"][4] = 99.0  # entree limite remplie en bougie 4
    m2 = window(cols2)
    r2 = sim.simulate(gl, m2, params(), ext(m2.ts, [2], [6]))
    t2 = r2.trades[0]
    # vente limite a 100,05 jamais traversee (plus haut 100) : sortie forcee au marche apres 3 min
    assert t2.exit_reason == "signal_timeout" and t2.exit_liquidity == "taker"
    assert t2.exit_ts == int(m2.ts[10])
    assert r2.n_unfilled == 1 and r2.n_orders == 2


def test_open_position_liquidated_at_end() -> None:
    cols = flat_bars(10)
    m = window(cols)
    r = sim.simulate(genome(), m, params(), ext(m.ts, [2]))
    assert r.trades[0].exit_reason == "end" and r.trades[0].exit_ts == int(m.ts[9])


# --- mesures -------------------------------------------------------------------------------------


def test_adverse_selection_measured_after_limit_fills() -> None:
    cols = flat_bars(40)
    cols["low"][4] = 99.0  # remplissage a 99,95
    cols["close"][4:] = 98.0
    cols["open"][5:] = 98.0
    cols["high"][5:] = 98.0
    cols["low"][5:] = 97.5
    m = window(cols)
    g = genome(order_type="limit", limit_offset_bps=5, stop_loss=0.25)
    r = sim.simulate(g, m, params(adverse_horizon=5), ext(m.ts, [2]))
    assert r.adverse_samples == 1
    assert r.adverse_selection == pytest.approx(98.0 / 99.95 - 1)


def test_equity_curve_subsampled_and_drawdown() -> None:
    cols = flat_bars(5000)
    cols["close"][3000:] = 90.0
    cols["open"][3001:] = 90.0
    cols["low"][3000:] = 90.0
    m = window(cols)
    r = sim.simulate(genome(position_size=1.0), m, params(max_equity_points=500), ext(m.ts, [1]))
    assert len(r.equity) <= 500 and len(r.equity) == len(r.equity_ts)
    assert r.equity_ts[-1] == int(m.ts[-1])
    assert r.max_drawdown == pytest.approx(-0.1, abs=0.01)


def test_trade_inputs_are_stored() -> None:
    cols = flat_bars(20)
    m = window(cols)
    g = genome(max_hold_minutes=5)
    r = sim.simulate(g, m, params(), ext(m.ts, [2]))
    inputs = r.trades[0].inputs
    assert inputs["genome_hash"] == r.genome_hash
    assert inputs["pair"] == PAIR and inputs["order_type"] == "market"
    assert inputs["entry_bricks"] == {"model_forecast:sig-in": 1.0}


def test_two_pairs_share_the_capital() -> None:
    n = 20
    m = MarketWindow(
        ts=minutes(n),
        bars={
            "BTC/USDT": PairBars(**flat_bars(n, 100.0)),
            "ETH/USDT": PairBars(**flat_bars(n, 10.0)),
        },
    )
    g = genome(pairs=["BTC/USDT", "ETH/USDT"], max_hold_minutes=5, position_size=0.4)
    e = Externals(
        forecasts={
            ("sig-in", "BTC/USDT"): signal(m.ts, [2]),
            ("sig-in", "ETH/USDT"): signal(m.ts, [3]),
        }
    )
    r = sim.simulate(g, m, params(), e)
    assert {t.pair for t in r.trades} == {"BTC/USDT", "ETH/USDT"}
    btc = next(t for t in r.trades if t.pair == "BTC/USDT")
    eth = next(t for t in r.trades if t.pair == "ETH/USDT")
    assert btc.qty == pytest.approx(4.0)
    # equity a la cloture de 3 : 1000 - 0,36 de frais ; 40 % engages sur ETH a 10
    assert eth.qty == pytest.approx(0.4 * (1000 - 0.36) / 10.0)
    assert r.final_equity == pytest.approx(1000 - 0.36 * 2 - eth.qty * 10 * 0.0009 * 2)


def test_entry_capped_by_available_cash() -> None:
    n = 20
    m = MarketWindow(
        ts=minutes(n),
        bars={
            "BTC/USDT": PairBars(**flat_bars(n, 100.0)),
            "ETH/USDT": PairBars(**flat_bars(n, 10.0)),
        },
    )
    g = genome(pairs=["BTC/USDT", "ETH/USDT"], max_hold_minutes=5, position_size=0.5)
    e = Externals(
        forecasts={
            ("sig-in", "BTC/USDT"): signal(m.ts, [2]),
            ("sig-in", "ETH/USDT"): signal(m.ts, [3]),
        }
    )
    r = sim.simulate(g, m, params(), e)
    eth = next(t for t in r.trades if t.pair == "ETH/USDT")
    # 0,5 x 999,55 / 10 depasserait le cash restant (499,55) une fois les frais ajoutes
    assert eth.qty == pytest.approx(499.55 / (10 * 1.0009))
    assert min(r.equity) > 0


# --- temoins -------------------------------------------------------------------------------------


def test_witnesses() -> None:
    cols = flat_bars(10)
    cols["close"][-1] = 110.0
    m = window(cols)
    cash = sim.simulate(witness_genome("cash"), m, params())
    assert cash.net_return == 0.0 and cash.n_trades == 0
    hold = sim.simulate(witness_genome("btc_hold"), m, params())
    fee = 0.0009
    assert hold.n_trades == 1
    assert hold.final_equity == pytest.approx(1000 / (100 * (1 + fee)) * 110 * (1 - fee))
    with pytest.raises(ValueError):
        sim.simulate(witness_genome("btc_hold"), window(cols, "ETH/USDT"), params())


def test_rejects_missing_pair() -> None:
    m = window(flat_bars(10), "ETH/USDT")
    with pytest.raises(ValueError):
        sim.simulate(genome(), m, params())
