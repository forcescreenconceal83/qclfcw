# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Juge renforce de l'arene (ADR-031, P7) : eliminatoires, Sharpe deflate, probabilite de
surapprentissage (CSCV), Sharpe en retirant une fenetre, robustesse aux voisins, regimes,
coffre-fort, verdicts promote / mutate / kill avec motifs en francais.

Les resultats de simulation sont synthetiques : 8 fenetres de test de 15 jours, rendements
horaires (360 par fenetre), une population de bruit (esperance nulle) et des agents types.
"""

from __future__ import annotations

import json
import math
from statistics import NormalDist
from typing import Any

import numpy as np
import pytest
from sqlalchemy.orm import Session

from app.arena import judge
from app.arena.genome import witness_genome
from app.arena.market import MarketWindow, PairBars
from app.arena.simulate import TradeRecord, simulate
from app.arena.store import STEP_MS
from app.models import StrategyParams

N_WIN = 8
PER_WIN = 360  # rendements horaires d'une fenetre de 15 jours
T = N_WIN * PER_WIN
DAY_MS = 86_400_000
T0 = 1_767_225_600_000

REGULAR_REGIMES = {"bull": 0.30, "bear": 0.05, "range": 0.20}
REGULAR_REGIME_TRADES = {"bull": 150, "bear": 100, "range": 150}
GOOD_VAULT_KW: dict[str, Any] = {
    "net_return": 0.03,
    "max_drawdown": -0.04,
    "n_trades": 40,
    "btc_hold_return": 0.01,
}


def windows_of(rets: np.ndarray, trades: int | list[int] = 60) -> list[Any]:
    per = trades if isinstance(trades, list) else [trades] * N_WIN
    chunks = np.asarray(rets, dtype=np.float64).reshape(N_WIN, PER_WIN)
    return [
        judge.WindowPerf.from_returns(tuple(float(x) for x in c), n)
        for c, n in zip(chunks, per, strict=True)
    ]


def agent(
    h: str,
    rets: np.ndarray,
    trades: int | list[int] = 60,
    regimes: dict[str, float] | None = None,
    regime_trades: dict[str, int] | None = None,
) -> Any:
    return judge.AgentRecord(
        genome_hash=h,
        windows=tuple(windows_of(rets, trades)),
        regime_pnl=regimes if regimes is not None else dict(REGULAR_REGIMES),
        regime_trades=regime_trades if regime_trades is not None else dict(REGULAR_REGIME_TRADES),
    )


def btc(per_window: float) -> list[Any]:
    step = (1.0 + per_window) ** (1.0 / PER_WIN) - 1.0
    return [judge.WindowPerf.from_returns((step,) * PER_WIN, 1) for _ in range(N_WIN)]


BTC = btc(0.001)  # +0,1 % par fenetre, environ +0,8 % au total


def noise_population(n: int = 40, seed: int = 1) -> list[Any]:
    rng = np.random.default_rng(seed)
    out = []
    for k in range(n):
        r = rng.normal(0.0, 0.002, T)
        regimes = {name: float(rng.normal(0.0, 0.05)) for name in ("bull", "bear", "range")}
        out.append(agent(f"noise{k:02d}", r, regimes=regimes))
    return out


def regular_returns(seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    r = 0.0003 + rng.normal(0.0, 0.001, T)
    start = 3 * PER_WIN + 100
    r[start : start + 10] = -0.0083  # creux d'environ -8 % dans la fenetre 3
    return r


def regular_agent(h: str = "regular") -> Any:
    return agent(h, regular_returns(), trades=50)


def good_neighbors(a: Any) -> list[float]:
    s = judge.oos_sharpe(a.windows, 60)
    return [s * f for f in (0.8, 0.9, 1.0, 1.1, 0.95, 0.85)]


def good_vault() -> Any:
    return judge.VaultPerf(**GOOD_VAULT_KW)


def run(
    agents: list[Any],
    neighbors: dict[str, list[float]] | None = None,
    vault: dict[str, Any] | None = None,
    params: Any = None,
    witness: list[Any] | None = None,
) -> Any:
    return judge.judge_generation(
        agents,
        witness if witness is not None else BTC,
        params or judge.JudgeParams(),
        n_trials=len(agents),
        neighbors=neighbors,
        vault=vault,
    )


def full_inputs(agents: list[Any]) -> tuple[dict[str, list[float]], dict[str, Any]]:
    neighbors = {a.genome_hash: good_neighbors(a) for a in agents}
    vault = {a.genome_hash: good_vault() for a in agents}
    return neighbors, vault


def codes(v: Any) -> set[str]:
    return {r.code for r in v.reasons}


# --- agents types -------------------------------------------------------------------------------


def lucky_agent() -> Any:
    """3 trades, un gros coup : -45 % en route puis +80 % a l'arrivee."""
    r = np.zeros(T)
    start = 2 * PER_WIN + 20
    down = 0.55 ** (1 / 50) - 1.0
    up = (1.80 / 0.55) ** (1 / 100) - 1.0
    r[start : start + 50] = down
    r[start + 50 : start + 150] = up
    trades = [0, 0, 3, 0, 0, 0, 0, 0]
    return agent("lucky", r, trades=trades, regimes={"bull": 0.8}, regime_trades={"bull": 3})


def test_lucky_agent_is_killed() -> None:
    agents = [*noise_population(), regular_agent(), lucky_agent()]
    neighbors, vault = full_inputs(agents)
    v = run(agents, neighbors, vault).by_hash()["lucky"]
    assert v.verdict == judge.VERDICT_KILL
    assert {"min_trades", "max_drawdown"} <= codes(v)
    assert v.eliminated_by == "min_trades"
    assert v.metrics.n_trades == 3
    assert v.metrics.max_drawdown < -0.40
    assert v.metrics.net_return > 0.5  # le gros coup ne le sauve pas


def test_regular_agent_is_promoted() -> None:
    agents = [*noise_population(), regular_agent()]
    neighbors, vault = full_inputs(agents)
    v = run(agents, neighbors, vault).by_hash()["regular"]
    assert v.verdict == judge.VERDICT_PROMOTE, [r.text for r in v.reasons]
    assert v.eliminated_by is None
    m = v.metrics
    assert m.n_trades == 400
    assert -0.10 < m.max_drawdown < -0.06
    assert m.pbo is not None and m.pbo < 0.10
    assert m.dsr > 0.95
    assert m.robustness == pytest.approx(0.925, abs=1e-9)
    assert m.winning_windows == N_WIN
    assert m.regimes_positive == 3
    assert v.score >= judge.JudgeParams().promote_score
    assert v.vault_state == "pass"


def test_collapsing_neighbors_send_to_mutation() -> None:
    agents = [*noise_population(), regular_agent()]
    neighbors, vault = full_inputs(agents)
    base = run(agents, neighbors, vault).by_hash()["regular"]
    s = judge.oos_sharpe(agents[-1].windows, 60)
    neighbors["regular"] = [-s, -0.5 * s, 0.05 * s, -2.0, 0.1 * s, -1.0]
    v = run(agents, neighbors, vault).by_hash()["regular"]
    assert v.verdict == judge.VERDICT_MUTATE
    assert "fragile_robustness" in codes(v)
    assert v.metrics.robustness is not None and v.metrics.robustness < 0.5
    assert v.score < base.score


def test_single_window_winner_penalized_by_leave_one_out() -> None:
    rng = np.random.default_rng(11)
    r = -0.00003 + rng.normal(0.0, 0.0002, T)
    w = 5
    r[w * PER_WIN : (w + 1) * PER_WIN] = 0.0006 + rng.normal(0.0, 0.0002, PER_WIN)
    one = agent("one_window", r)
    agents = [*noise_population(), regular_agent(), one]
    neighbors, vault = full_inputs(agents)
    by = run(agents, neighbors, vault).by_hash()
    v = by["one_window"]
    p = judge.JudgeParams()
    assert v.metrics.net_return > 0.05
    assert v.metrics.winning_windows == 1
    assert v.metrics.loo_sharpe is not None
    assert v.metrics.loo_sharpe < p.loo_sharpe_min
    assert v.metrics.loo_sharpe < 0.5 * v.metrics.sharpe
    assert v.verdict != judge.VERDICT_PROMOTE
    if v.verdict == judge.VERDICT_MUTATE:
        assert "fragile_loo" in codes(v)
    assert v.score < by["regular"].score


def test_agent_below_witnesses_is_killed() -> None:
    rng = np.random.default_rng(5)
    r = 0.00003 + rng.normal(0.0, 0.0003, T)  # environ +1 % par fenetre
    weak = agent("weak", r)
    agents = [*noise_population(), weak]
    neighbors, vault = full_inputs(agents)
    v = run(agents, neighbors, vault, witness=btc(0.02)).by_hash()["weak"]
    assert v.metrics.net_return > 0
    assert v.verdict == judge.VERDICT_KILL
    assert "below_btc_hold" in codes(v)
    assert "net_loss" not in codes(v)


ABSOLUTE = judge.JudgeParams(relative_to_market=False)


def test_losing_agent_is_below_cash_in_absolute_mode() -> None:
    rng = np.random.default_rng(6)
    loser = agent("loser", -0.00002 + rng.normal(0.0, 0.0002, T))
    agents = [*noise_population(), loser]
    v = run(agents, *full_inputs(agents), params=ABSOLUTE).by_hash()["loser"]
    assert v.verdict == judge.VERDICT_KILL
    assert {"net_loss", "below_cash"} <= codes(v)


def test_loss_smaller_than_market_is_not_eliminated() -> None:
    """ADR-035 : perdre moins que BTC conserve n'est pas eliminatoire ; le score tranche."""
    rng = np.random.default_rng(6)
    loser = agent("loser", -0.00002 + rng.normal(0.0, 0.0002, T))
    agents = [*noise_population(), loser]
    v = run(agents, *full_inputs(agents), witness=btc(-0.10)).by_hash()["loser"]
    assert v.metrics.net_return < 0
    assert not {"net_loss", "below_cash", "below_btc_hold"} & codes(v)


def overfit_agent() -> Any:
    """Gagne fort sur 3 blocs sur 16 et perd un peu sur les autres : net positif, mais le
    meilleur en echantillon retombe sous la mediane hors echantillon."""
    rng = np.random.default_rng(3)
    block = T // 16
    r = np.full(T, -0.005 / block) + rng.normal(0.0, 1e-5, T)
    for b in (2, 7, 12):
        r[b * block : (b + 1) * block] = 0.03 / block + rng.normal(0.0, 1e-5, block)
    return agent("overfit", r)


def test_overfit_agent_is_killed() -> None:
    agents = [*noise_population(), regular_agent(), overfit_agent()]
    neighbors, vault = full_inputs(agents)
    v = run(agents, neighbors, vault).by_hash()["overfit"]
    assert v.metrics.net_return > 0.01
    assert v.metrics.max_drawdown > -0.15
    assert v.verdict == judge.VERDICT_KILL
    assert "overfit" in codes(v)
    assert v.metrics.pbo is not None and v.metrics.pbo > 0.5


# --- coffre-fort ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("vault_kw", "verdict", "code"),
    [
        ({"net_return": -0.06}, "kill", "vault_failed"),
        ({"net_return": 0.005, "btc_hold_return": 0.01}, "mutate", "vault_near_miss"),
        ({"max_drawdown": -0.30}, "kill", "vault_failed"),
        # ADR-035 : -2,4 % quand BTC conserve fait -9,7 %, c'est battre le marche
        ({"net_return": -0.024, "btc_hold_return": -0.097}, "promote", "vault_pass"),
        ({"net_return": -0.12, "btc_hold_return": -0.097}, "kill", "vault_failed"),
    ],
)
def test_vault_outcomes(vault_kw: dict[str, float], verdict: str, code: str) -> None:
    agents = [*noise_population(), regular_agent()]
    neighbors, vault = full_inputs(agents)
    vault["regular"] = judge.VaultPerf(**(GOOD_VAULT_KW | vault_kw))
    v = run(agents, neighbors, vault).by_hash()["regular"]
    assert v.verdict == verdict
    assert code in codes(v)


def test_vault_in_absolute_mode_requires_a_gain() -> None:
    agents = [*noise_population(), regular_agent()]
    neighbors, vault = full_inputs(agents)
    vault["regular"] = judge.VaultPerf(
        **(GOOD_VAULT_KW | {"net_return": -0.024, "btc_hold_return": -0.097})
    )
    v = run(agents, neighbors, vault, params=ABSOLUTE).by_hash()["regular"]
    assert v.verdict == judge.VERDICT_KILL and "vault_failed" in codes(v)


def test_missing_vault_or_neighbors_blocks_promotion() -> None:
    agents = [*noise_population(), regular_agent()]
    v = run(agents).by_hash()["regular"]
    assert v.verdict == judge.VERDICT_MUTATE
    assert {"vault_missing", "robustness_unknown"} <= codes(v)
    j = run(agents)
    assert "regular" in j.candidates()
    assert all(h not in j.candidates() for h, x in j.by_hash().items() if x.verdict == "kill")


# --- proprietes ---------------------------------------------------------------------------------


def test_idempotent_and_order_independent() -> None:
    agents = [*noise_population(), regular_agent(), lucky_agent(), overfit_agent()]
    neighbors, vault = full_inputs(agents)
    a = run(agents, neighbors, vault)
    b = run(agents, neighbors, vault)
    c = run(list(reversed(agents)), neighbors, vault)
    assert a == b
    assert a.by_hash() == c.by_hash()
    assert [v.genome_hash for v in a.verdicts] == [x.genome_hash for x in agents]


def test_reasons_are_readable_french() -> None:
    agents = [*noise_population(), regular_agent(), lucky_agent()]
    neighbors, vault = full_inputs(agents)
    j = run(agents, neighbors, vault)
    for v in j.verdicts:
        assert v.verdict in ("promote", "mutate", "kill")
        assert v.reasons
        for r in v.reasons:
            assert r.code and r.text
            assert chr(0x2014) not in r.text
    lucky = j.by_hash()["lucky"]
    texts = " ".join(r.text for r in lucky.reasons)
    assert "trades" in texts and "minimum 50" in texts
    assert "drawdown" in texts and "%" in texts
    regular = " ".join(r.text for r in j.by_hash()["regular"].reasons)
    assert "coffre-fort" in regular


def test_weights_are_read_from_params() -> None:
    agents = [*noise_population(), regular_agent()]
    neighbors, vault = full_inputs(agents)
    only_dsr = judge.JudgeParams(
        weights=judge.ScoreWeights(
            dsr=1.0, sharpe=0.0, loo=0.0, robustness=0.0, regimes=0.0, windows=0.0
        )
    )
    j = run(agents, neighbors, vault, params=only_dsr)
    for v in j.verdicts:
        assert v.score == pytest.approx(v.metrics.dsr)


def test_thresholds_are_read_from_params() -> None:
    agents = [*noise_population(), regular_agent()]
    neighbors, vault = full_inputs(agents)
    strict = judge.JudgeParams(min_trades=1000, max_drawdown=0.05)
    v = run(agents, neighbors, vault, params=strict).by_hash()["regular"]
    assert v.verdict == judge.VERDICT_KILL
    assert {"min_trades", "max_drawdown"} <= codes(v)


# --- briques statistiques -----------------------------------------------------------------------


def test_pbo_cscv_noise_and_skill() -> None:
    # sur du bruit, le PBO d'un jeu de donnees varie beaucoup (combinaisons correlees) ; sa
    # moyenne sur plusieurs tirages est proche de 0,5
    pbos = []
    for seed in range(10):
        r = judge.pbo_cscv(np.random.default_rng(seed).normal(0.0, 0.01, (1600, 30)), 16)
        assert r is not None
        pbos.append(r.pbo)
    assert 0.3 <= float(np.mean(pbos)) <= 0.7
    noise = np.random.default_rng(42).normal(0.0, 0.01, (1600, 30))
    res = judge.pbo_cscv(noise, 16)
    assert res is not None
    assert res.n_combinations == math.comb(16, 8)
    skill = noise.copy()
    skill[:, 7] += 0.01
    res2 = judge.pbo_cscv(skill, 16)
    assert res2 is not None
    assert res2.pbo == 0.0
    assert res2.agent_overfit[7] == 0.0
    assert judge.pbo_cscv(noise[:10], 16) is None  # trop peu d'observations


def test_deflated_sharpe() -> None:
    sr, n = 0.1, 1000
    expected = NormalDist().cdf(sr * math.sqrt(n - 1) / math.sqrt(1 + 0.5 * sr * sr))
    assert judge.deflated_sharpe(sr, n, 0.0, 3.0, 1, 0.0) == pytest.approx(expected)
    d1 = judge.deflated_sharpe(sr, n, 0.0, 3.0, 1, 0.001)
    d10 = judge.deflated_sharpe(sr, n, 0.0, 3.0, 10, 0.001)
    d1000 = judge.deflated_sharpe(sr, n, 0.0, 3.0, 1000, 0.001)
    assert d1 > d10 > d1000
    assert 0.0 <= d1000 <= 1.0
    # queues epaisses et asymetrie negative : moins de confiance
    assert judge.deflated_sharpe(sr, n, -1.0, 8.0, 10, 0.001) < d10


def test_plan_windows() -> None:
    plan = judge.plan_windows(T0, T0 + 365 * DAY_MS)
    assert plan.vault is not None
    assert plan.vault.end_ms == T0 + 365 * DAY_MS
    assert plan.vault.end_ms - plan.vault.start_ms == 30 * DAY_MS
    assert plan.development.end_ms == plan.vault.start_ms
    assert len(plan.folds) == (335 - 60) // 15
    for i, f in enumerate(plan.folds):
        assert f.selection.end_ms - f.selection.start_ms == 60 * DAY_MS
        assert f.test.start_ms == f.selection.end_ms
        assert f.test.end_ms - f.test.start_ms == 15 * DAY_MS
        assert f.test.end_ms <= plan.vault.start_ms
        if i:
            assert f.test.start_ms == plan.folds[i - 1].test.end_ms  # tests contigus
    assert plan.folds[0].selection.start_ms == T0
    short = judge.plan_windows(T0, T0 + 80 * DAY_MS)
    assert short.folds == ()
    with pytest.raises(ValueError):
        judge.plan_windows(T0, T0)


def test_classify_regimes() -> None:
    rng = np.random.default_rng(0)
    n = 6 * 1440
    noise = rng.normal(0.0, 0.0005, n)
    up = 100 * np.exp(np.cumsum(0.0002 + noise))
    down = 100 * np.exp(np.cumsum(-0.0002 + noise))
    flat = 100 * np.exp(np.cumsum(noise))
    lu = judge.classify_regimes(up)
    assert lu[-1] == judge.REGIME_BULL
    assert judge.classify_regimes(down)[-1] == judge.REGIME_BEAR
    lf = judge.classify_regimes(flat)
    # bande de 0,5 ecart-type (ADR-032) : marche aleatoire en range environ une fois sur deux
    assert 0.3 < np.mean(lf[3 * 1440 :] == judge.REGIME_RANGE) < 0.65
    assert np.all(lu[: 2 * 1440 - 1] == judge.REGIME_RANGE)  # echauffement
    # causal : modifier le futur ne change pas le passe
    altered = up.copy()
    altered[4000:] *= 0.5
    assert np.array_equal(judge.classify_regimes(altered)[:4000], lu[:4000])


def test_window_perf_from_simulation() -> None:
    n = 3 * 1440
    close = np.asarray(100.0 * (1.0 + 0.0001) ** np.arange(n), dtype=np.float64)
    ts = T0 + np.arange(n, dtype=np.int64) * STEP_MS
    bars = PairBars(open=close, high=close * 1.0005, low=close * 0.9995, close=close,
                    volume=np.full(n, 10.0))  # fmt: skip
    res = simulate(witness_genome("btc_hold"), MarketWindow(ts=ts, bars={"BTC/USDT": bars}))
    wp = judge.window_perf(res, T0, T0 + n * STEP_MS, 60)
    assert len(wp.returns) == n // 60
    assert float(np.prod(1.0 + np.asarray(wp.returns))) - 1.0 == pytest.approx(res.net_return)
    assert wp.net_return == pytest.approx(res.net_return)
    assert wp.max_drawdown == res.max_drawdown
    assert wp.n_trades == 1


def trade(decision_ts: int, pnl: float) -> TradeRecord:
    return TradeRecord(
        pair="BTC/USDT", decision_ts=decision_ts, entry_ts=decision_ts + STEP_MS,
        entry_price=100.0, entry_liquidity="maker", qty=1.0, exit_decision_ts=None,
        exit_ts=decision_ts + 10 * STEP_MS, exit_price=101.0, exit_liquidity="maker",
        exit_reason="signal", fees=0.0, pnl=pnl, return_pct=0.01, inputs={},
    )  # fmt: skip


def test_regime_breakdown() -> None:
    ts = T0 + np.arange(10, dtype=np.int64) * STEP_MS
    labels = np.array([0, 0, 1, 1, 1, -1, -1, 0, 0, 1], dtype=np.int8)
    trades = [trade(int(ts[2]), 10.0), trade(int(ts[3]), -4.0), trade(int(ts[6]), 5.0)]
    pnl, counts = judge.regime_breakdown(trades, ts, labels, 1000.0)
    assert pnl == {"bull": pytest.approx(0.006), "bear": pytest.approx(0.005)}
    assert counts == {"bull": 2, "bear": 1}


# --- parametres versionnes -----------------------------------------------------------------------


def test_load_judge_params_defaults_without_writing(session: Session) -> None:
    params, version = judge.load_judge_params(session)
    assert params == judge.JudgeParams()
    assert version == 0
    assert session.query(StrategyParams).count() == 0
    p = judge.JudgeParams()
    assert (p.min_trades, p.max_drawdown, p.max_pbo) == (50, 0.15, 0.10)
    assert (p.selection_days, p.test_days, p.vault_days) == (60, 15, 30)


def test_load_judge_params_reads_active_version(session: Session) -> None:
    session.add_all(
        [
            StrategyParams(engine="arena", version=1, active=False,
                           params_json=json.dumps({"judge": {"min_trades": 10}})),
            StrategyParams(engine="arena", version=2, active=True,
                           params_json=json.dumps({"judge": {"min_trades": 80}})),
            StrategyParams(engine="autobot", version=5, active=True,
                           params_json=json.dumps({"judge": {"min_trades": 1}})),
        ]
    )  # fmt: skip
    session.flush()
    params, version = judge.load_judge_params(session)
    assert version == 2
    assert params.min_trades == 80
    assert params.max_drawdown == 0.15
    assert judge.default_params_json()["judge"]["min_trades"] == 50
