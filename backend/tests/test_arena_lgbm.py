# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""LightGBM de l'arene (lot 10.8) : aucune fuite du futur. Le modele d'un fold ne voit jamais une
bougie ni une etiquette posterieure a la fin de sa fenetre d'entrainement : l'etiquette de t lit
t + h, donc les dernieres lignes de la fenetre sont retirees ; il prevoit seulement apres cette
fin (fenetre de test du fold, coffre-fort pour le dernier)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.pool import StaticPool

from app.arena.judge import Span, plan_windows
from app.arena.market import PairBars
from app.arena.models.lgbm import (
    WARMUP_BARS,
    LgbmParams,
    TrainingSet,
    build_features,
    feature_names,
    fold_jobs,
    forward_returns,
    train_booster,
    training_rows,
    walk_forward_pair,
)
from app.arena.models.registry import (
    forecast_models,
    load_forecast_model,
    model_info,
    zoo_forecast_keys,
)
from app.arena.nightly import run_nightly
from app.arena.signals import SignalSeries, SignalStore
from app.arena.store import STEP_MS
from app.models import ArenaGeneration, ArenaModel, Base
from tests.arena_support import MINI_PAIRS, RUN_DATE, factory, mini_config, synthetic_store

MIN = STEP_MS
DAY = 1440 * MIN
T0 = 1_780_000_000_000 // DAY * DAY
DAYS = 7


def market(days: int = DAYS, seed: int = 3) -> tuple[np.ndarray, PairBars]:
    n = days * 1440
    rng = np.random.default_rng(seed)
    ts = T0 + np.arange(n, dtype=np.int64) * MIN
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
    opn = np.concatenate(([close[0]], close[:-1]))
    high = np.maximum(opn, close) * (1 + np.abs(rng.normal(0, 3e-4, n)))
    low = np.minimum(opn, close) * (1 - np.abs(rng.normal(0, 3e-4, n)))
    return ts, PairBars(opn, high, low, close, rng.uniform(1, 10, n))


def poisoned_after(ts: np.ndarray, bars: PairBars, end_ms: int, seed: int = 99) -> PairBars:
    """Memes bougies avant `end_ms` (ouverture), bougies aleatoires ensuite."""
    rng = np.random.default_rng(seed)
    after = ts >= end_ms
    k = int(after.sum())

    def swap(x: np.ndarray, scale: float) -> np.ndarray:
        y = x.copy()
        y[after] = rng.uniform(0.5, 2.0, k) * scale
        return y

    close = swap(bars.close, 100)
    high, low = bars.high.copy(), bars.low.copy()
    high[after] = close[after] * 1.01
    low[after] = close[after] * 0.99
    return PairBars(swap(bars.open, 100), high, low, close, swap(bars.volume, 5))


def same(a: np.ndarray, b: np.ndarray) -> bool:
    return bool(np.array_equal(a, b, equal_nan=True))


def test_label_reads_the_close_h_minutes_after_the_decision() -> None:
    ts, bars = market(1)
    y = forward_returns(ts, bars.close, 15)
    assert y[0] == pytest.approx(bars.close[15] / bars.close[0] - 1)
    assert np.isnan(y[-15:]).all() and np.isfinite(y[-16])


def test_last_rows_of_the_window_are_removed() -> None:
    ts, bars = market()
    x = build_features(bars)
    span = Span(T0 + 2 * DAY, T0 + 4 * DAY)
    data = training_rows(ts, bars.close, x, span, horizon_min=15, step_min=5)
    assert int(data.label_ts.max()) <= span.end_ms
    assert int(data.decision_ts.max()) == span.end_ms - 15 * MIN
    assert int(data.decision_ts.min()) == span.start_ms
    assert np.all(data.label_ts - data.decision_ts == 15 * MIN)
    # grille de 5 minutes de [debut, fin - h] : 2 jours x 288 - 3 + 1 lignes
    assert len(data) == 2 * 288 - 3 + 1
    longer = training_rows(ts, bars.close, x, span, horizon_min=60, step_min=5)
    assert int(longer.decision_ts.max()) == span.end_ms - 60 * MIN


def test_training_set_ignores_every_candle_after_the_window() -> None:
    ts, bars = market()
    span = Span(T0 + 2 * DAY, T0 + 4 * DAY)
    a = training_rows(ts, bars.close, build_features(bars), span)
    other = poisoned_after(ts, bars, span.end_ms)
    b = training_rows(ts, other.close, build_features(other), span)
    assert len(a) == len(b) > 0
    assert same(a.x, b.x) and same(a.y, b.y) and same(a.decision_ts, b.decision_ts)


def test_features_only_read_past_candles() -> None:
    ts, bars = market(3)
    x = build_features(bars)
    j = 2500
    other = poisoned_after(ts, bars, int(ts[j]))
    y = build_features(other)
    assert same(x[:j], y[:j])
    assert not same(x[j:], y[j:])
    assert x.shape[1] == len(feature_names())
    assert np.isnan(x[: WARMUP_BARS - 1, -1]).all()  # canal de 1 440 bougies pas encore plein


def test_fold_models_predict_only_after_their_training_window() -> None:
    ts, bars = market()
    plan = plan_windows(int(ts[0]), int(ts[-1]) + MIN, selection_days=2, test_days=1,
                        vault_days=1)  # fmt: skip
    jobs = fold_jobs(plan)
    assert [j.train for j in jobs] == [f.selection for f in plan.folds]
    assert jobs[-1].predict[-1] == plan.vault
    seen: list[TrainingSet] = []

    class Constant:
        def predict(self, x: np.ndarray) -> np.ndarray:
            return np.zeros(x.shape[0])

    def spy(data: TrainingSet, params: LgbmParams, names: Any) -> Constant:
        seen.append(data)
        return Constant()

    series, run = walk_forward_pair(
        "BTC/USDT", ts, bars, plan, LgbmParams(min_rows=50), trainer=spy
    )
    assert run.models == len(seen) >= 2
    trained = [j for j in jobs if j.train.end_ms - WARMUP_BARS * MIN > ts[0]]
    for data, job in zip(seen, trained[-len(seen) :], strict=True):
        assert int(data.label_ts.max()) <= job.train.end_ms
        assert int(data.decision_ts.min()) >= job.train.start_ms
        tests = [s for j in jobs for s in j.predict]
        for span in tests:  # aucune ligne d'entrainement dans une fenetre de test vue apres
            if span.start_ms >= job.train.end_ms:
                assert not ((data.label_ts > span.start_ms) & (data.label_ts <= span.end_ms)).any()
    # regle anti-triche : chaque point est posterieur a la fin d'entrainement de son modele
    assert len(series) == run.points > 0
    assert np.all(series.ts > series.asof)
    first_test = plan.folds[0].test.start_ms
    assert int(series.ts.min()) > first_test  # rien sur la selection du premier fold
    for fold in plan.folds:
        inside = (series.ts > fold.test.start_ms) & (series.ts < fold.test.end_ms)
        assert np.all(series.asof[inside] == fold.selection.end_ms)
    assert plan.vault is not None
    in_vault = series.ts >= plan.vault.start_ms
    assert in_vault.any() and np.all(series.asof[in_vault] == plan.folds[-1].selection.end_ms)
    assert len(np.unique(series.ts)) == len(series)


def test_trained_model_is_unchanged_when_future_candles_change() -> None:
    ts, bars = market()
    span = Span(T0 + 2 * DAY, T0 + 4 * DAY)
    params = LgbmParams(num_boost_round=20, num_threads=1, min_data_in_leaf=20)
    names = feature_names()
    other = poisoned_after(ts, bars, span.end_ms)
    a = train_booster(training_rows(ts, bars.close, build_features(bars), span), params, names)
    b = train_booster(training_rows(ts, other.close, build_features(other), span), params, names)
    assert a.model_to_string() == b.model_to_string()


# --- integration : registre, stockage, run nocturne ---------------------------------------------


def test_lgbm_is_a_zoo_model_without_downloaded_weights() -> None:
    info = model_info("lgbm")
    assert info.kind == "forecast" and info.trained and info.cutoff.kind == "walk_forward"
    assert "lgbm" in zoo_forecast_keys()
    assert "lgbm" not in {m.key for m in forecast_models()}  # pas d'inference du zoo en direct
    with pytest.raises(ValueError):
        load_forecast_model(info, Path("/nonexistent"))


def test_replace_rewrites_the_whole_pair_series(tmp_path: Path) -> None:
    store = SignalStore(tmp_path)
    jan = T0 - 40 * DAY
    old = SignalSeries(
        np.array([jan, T0], dtype=np.int64), np.array([0.1, 0.2]), np.array([0, 0], np.int64)
    )
    store.replace("lgbm", "BTC/USDT", old, 15, "v1")
    assert len(store.months("lgbm", "BTC/USDT")) == 2
    new = SignalSeries(np.array([T0], dtype=np.int64), np.array([0.5]), np.array([1], np.int64))
    assert store.replace("lgbm", "BTC/USDT", new, 15, "v2") == 1
    got = store.read_all("lgbm", "BTC/USDT")
    assert got.ts.tolist() == [T0] and got.value.tolist() == [0.5]
    assert len(store.months("lgbm", "BTC/USDT")) == 1


@pytest.fixture
def mem_engine() -> Iterator[Engine]:
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


def test_nightly_retrains_lgbm_and_feeds_its_forecasts(
    mem_engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    candles = synthetic_store(tmp_path)
    f = factory(mem_engine)
    cfg = mini_config(size=30, top_n=30, lgbm=True)
    report = run_nightly(RUN_DATE, session_factory=f, store=candles, config=cfg)
    assert report["status"] == "done", report
    signals = SignalStore(tmp_path)
    with f() as s:
        gen = s.execute(select(ArenaGeneration)).scalar_one()
        summary = json.loads(gen.summary_json)
        windows = json.loads(gen.windows_json)
        row = s.execute(select(ArenaModel).where(ArenaModel.key == "lgbm")).scalar_one()
        last_sel_end = windows["folds"][-1]["selection"][1]
        assert row.training_cutoff is not None
        assert int(row.training_cutoff.timestamp() * 1000) == last_sel_end
        assert json.loads(row.params_json)["last_training"]["models"] > 0
    lg = summary["lgbm"]
    assert lg["pairs"] == len(MINI_PAIRS) and lg["models"] > 0 and lg["seconds"] >= 0
    assert set(summary["externals"]["forecasts"]["lgbm"]) == set(MINI_PAIRS)
    assert summary["durations"]["lgbm"] >= 0
    assert summary["externals"]["candidates"] == 6  # 20 % des 30 graines : model_forecast:lgbm
    first_test = windows["folds"][0]["test"][0]
    for pair in MINI_PAIRS:
        series = signals.read_all("lgbm", pair)
        assert len(series) > 0 and np.all(series.ts > series.asof)
        assert int(series.ts.min()) > first_test
        sel_ends = {fold["selection"][1] for fold in windows["folds"]}
        assert set(series.asof.tolist()) <= sel_ends
