# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Previsions stockees du zoo : grille, fenetres sans fuite, stockage, calcul historique et
direct, job planifie et route /arena/models. Faux modeles uniquement."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.arena import signal_store
from app.arena.forecast_job import run_live_forecasts
from app.arena.models.base import CandleWindow, ForecastModel, TrainingCutoff, utc
from app.arena.models.registry import MODELS, ModelInfo, model_info
from app.arena.signals import (
    SignalSeries,
    SignalStore,
    compute_history,
    compute_live,
    decision_times,
    latest_decision_time,
    window_starts,
)
from app.arena.store import CandleStore
from app.models import ArenaModel

MIN = 60_000
STEP = 15 * MIN
T0 = int(datetime(2026, 1, 30, 22, 0, tzinfo=UTC).timestamp() * 1000)


class SpyModel(ForecastModel):
    """Renvoie l'ouverture de la derniere bougie vue, pour verifier la fenetre ; retient les
    fenetres recues."""

    family = "fake"
    batch_size = 50

    def __init__(self, key: str = "spy", cutoff: TrainingCutoff | None = None) -> None:
        self.key = key
        self.version = f"{key}@1"
        self.cutoff = cutoff or TrainingCutoff(utc(2024, 1, 1), "test", "documented")
        self.context_len = 10
        self.seen: list[CandleWindow] = []

    def predict_returns(self, windows: Sequence[CandleWindow], horizon_min: int) -> list[float]:
        self.seen.extend(windows)
        return [float(w.ts[-1]) for w in windows]


def fill(store: CandleStore, pair: str, start_ms: int, n: int) -> None:
    rows = [[start_ms + i * MIN, 1.0, 1.0, 1.0, 1.0 + i, 1.0] for i in range(n)]
    store.write(pair, rows, ingested_at_ms=start_ms)


# --- fonctions pures -----------------------------------------------------------------


def test_decision_times_are_aligned_on_grid() -> None:
    t = decision_times(T0 + 1, T0 + 4 * STEP, STEP)
    assert t.tolist() == [T0 + STEP, T0 + 2 * STEP, T0 + 3 * STEP]
    assert decision_times(T0 + 1, T0 + 2, STEP).shape == (0,)


def test_window_never_contains_candle_opened_at_or_after_decision() -> None:
    ts = T0 + np.arange(100, dtype=np.int64) * MIN
    times = np.array([T0 + 5 * MIN, T0 + 30 * MIN, T0 + 99 * MIN, T0 + 200 * MIN], dtype=np.int64)
    starts = window_starts(ts, times, context_len=10)
    # pas assez d'historique, fenetre complete, complete, trop loin (derniere bougie absente)
    assert starts.tolist() == [-1, 20, 89, -1]
    for t, s in zip(times, starts, strict=True):
        if s >= 0:
            window = ts[s : s + 10]
            assert window.max() == t - MIN and window.min() == t - 10 * MIN


def test_window_with_gap_is_rejected() -> None:
    ts = T0 + np.array([i for i in range(50) if i != 25], dtype=np.int64) * MIN
    starts = window_starts(ts, np.array([T0 + 30 * MIN, T0 + 45 * MIN], dtype=np.int64), 10)
    assert starts.tolist() == [-1, 34]


def test_latest_decision_time() -> None:
    assert latest_decision_time(T0 + 14 * MIN, 15) == T0 + STEP
    assert latest_decision_time(T0 + 13 * MIN, 15) == T0


# --- stockage ------------------------------------------------------------------------


def series(ts: list[int], values: list[float], asof: int = 7) -> SignalSeries:
    return SignalSeries(
        np.array(ts, dtype=np.int64),
        np.array(values, dtype=np.float64),
        np.full(len(ts), asof, dtype=np.int64),
    )


def test_signal_store_write_is_idempotent_and_split_by_month(tmp_path: Path) -> None:
    st = SignalStore(tmp_path)
    jan_end = int(datetime(2026, 1, 31, 23, 45, tzinfo=UTC).timestamp() * 1000)
    s = series([jan_end, jan_end + STEP, jan_end + 2 * STEP], [0.1, 0.2, 0.3])
    assert st.write("m", "BTC/USDT", s, 15, "m@1") == 3
    assert st.months("m", "BTC/USDT") == ["2026-01", "2026-02"]
    # doublon : la premiere valeur reste
    assert st.write("m", "BTC/USDT", series([jan_end], [9.9]), 15, "m@1") == 0
    got = st.read("m", "BTC/USDT", jan_end, jan_end + 3 * STEP)
    assert got.value.tolist() == [0.1, 0.2, 0.3] and got.asof.tolist() == [7, 7, 7]
    assert len(st.read("m", "BTC/USDT", jan_end + STEP, jan_end + 2 * STEP)) == 1
    assert st.stats("m") == (3, jan_end, jan_end + 2 * STEP, 1)
    assert st.stats("absent") == (0, None, None, 0)
    assert not list(st.pair_dir("m", "BTC/USDT").glob(".*"))  # pas de temporaire oublie
    with np.load(st.path("m", "BTC/USDT", "2026-02")) as z:
        assert int(z["horizon_min"]) == 15 and str(z["version"]) == "m@1"


# --- calcul historique ---------------------------------------------------------------


def test_history_uses_only_past_candles_and_resumes(tmp_path: Path) -> None:
    candles, signals = CandleStore(tmp_path), SignalStore(tmp_path)
    fill(candles, "BTC/USDT", T0, 120)
    model = SpyModel()
    clock = iter(float(i) for i in range(1000))
    stats = compute_history(
        model, candles, signals, "BTC/USDT", T0, T0 + 120 * MIN, clock=lambda: next(clock)
    )
    # instants T0+15..T0+105 min (T0 lui-meme n'a pas d'historique)
    assert stats.computed == 7 and stats.written == 7 and stats.skipped_incomplete == 1
    got = signals.read_all("spy", "BTC/USDT")
    assert got.ts.tolist() == [T0 + k * STEP for k in range(1, 8)]
    # la derniere bougie vue est toujours celle qui cloture a l'instant de decision
    assert got.value.tolist() == [float(t - MIN) for t in got.ts]
    again = compute_history(model, candles, signals, "BTC/USDT", T0, T0 + 120 * MIN)
    assert again.computed == 0 and again.skipped_existing == 7


def test_history_starts_after_training_cutoff(tmp_path: Path) -> None:
    candles, signals = CandleStore(tmp_path), SignalStore(tmp_path)
    fill(candles, "BTC/USDT", T0, 120)
    cutoff_dt = datetime.fromtimestamp((T0 + 50 * MIN) / 1000, tz=UTC)
    model = SpyModel(cutoff=TrainingCutoff(cutoff_dt, "test", "upper_bound"))
    compute_history(model, candles, signals, "BTC/USDT", T0, T0 + 120 * MIN)
    got = signals.read_all("spy", "BTC/USDT")
    assert got.ts.tolist() == [T0 + 60 * MIN, T0 + 75 * MIN, T0 + 90 * MIN, T0 + 105 * MIN]


def test_history_of_model_without_cutoff_is_empty(tmp_path: Path) -> None:
    candles, signals = CandleStore(tmp_path), SignalStore(tmp_path)
    fill(candles, "BTC/USDT", T0, 120)
    model = SpyModel(cutoff=TrainingCutoff.unknown())
    stats = compute_history(model, candles, signals, "BTC/USDT", T0, T0 + 120 * MIN)
    assert stats.computed == 0 and model.seen == []
    assert len(signals.read_all("spy", "BTC/USDT")) == 0


# --- direct --------------------------------------------------------------------------


def test_live_computes_latest_grid_time_in_one_batch(tmp_path: Path) -> None:
    candles, signals = CandleStore(tmp_path), SignalStore(tmp_path)
    fill(candles, "BTC/USDT", T0, 62)  # derniere bougie T0+61 : instant T0+60
    fill(candles, "ETH/USDT", T0, 62)
    fill(candles, "SOL/USDT", T0 - 600 * MIN, 50)  # en retard : sautee
    model = SpyModel()
    now = T0 + 63 * MIN
    out = compute_live(model, candles, signals, ["BTC/USDT", "ETH/USDT", "SOL/USDT"], now)
    assert out == {"BTC/USDT": 1, "ETH/USDT": 1}
    assert len(model.seen) == 2
    assert signals.read_all("spy", "BTC/USDT").ts.tolist() == [T0 + 60 * MIN]
    assert compute_live(model, candles, signals, ["BTC/USDT"], now) == {}


def test_live_job_runs_active_models_only(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candles = CandleStore(tmp_path / "arena")
    fill(candles, "BTC/USDT", T0, 62)
    monkeypatch.setattr("app.arena.forecast_job.arena_pairs", lambda: ["BTC/USDT"])
    monkeypatch.setattr("app.arena.forecast_job.weights_ready", lambda info, d: True)
    loaded: list[str] = []

    def loader(info: ModelInfo, data_dir: Path) -> ForecastModel:
        loaded.append(info.key)
        m = SpyModel(info.key, info.cutoff)
        m.version = info.version
        return m

    report = run_live_forecasts(session, tmp_path, T0 + 63 * MIN, loader)
    active = {
        m.key
        for m in MODELS
        if m.kind == "forecast" and not m.trained and m.default_status == "active"
    }
    assert set(report) == active and set(loaded) == active
    rows = session.execute(select(ArenaModel)).scalars().all()
    assert {r.key for r in rows} == {m.key for m in MODELS}
    signals = SignalStore(tmp_path / "arena")
    for key in active:
        assert signals.read_all(key, "BTC/USDT").ts.tolist() == [T0 + 60 * MIN]


def test_live_job_is_registered() -> None:
    from app.core.scheduler import build_scheduler

    assert "arena_forecasts" in {j.id for j in build_scheduler().get_jobs()}


# --- route ---------------------------------------------------------------------------


@pytest.fixture
def signals_dir(client: TestClient, tmp_path: Path) -> Iterator[SignalStore]:
    st = SignalStore(tmp_path / "arena")
    app = client.app
    app.dependency_overrides[signal_store] = lambda: st  # type: ignore[attr-defined]
    yield st
    app.dependency_overrides.pop(signal_store, None)  # type: ignore[attr-defined]


def test_models_route_lists_zoo_with_cutoffs_and_counts(
    client: TestClient, signals_dir: SignalStore
) -> None:
    signals_dir.write("kronos-mini", "BTC/USDT", series([T0, T0 + STEP], [0.1, 0.2]), 15, "v")
    signals_dir.write("kronos-mini", "ETH/USDT", series([T0], [0.1]), 15, "v")
    r = client.get("/arena/models")
    assert r.status_code == 200
    body = {m["key"]: m for m in r.json()}
    assert set(body) == {m.key for m in MODELS}
    k = body["kronos-mini"]
    assert k["n_forecasts"] == 3 and k["n_series"] == 2
    assert k["status"] == "active" and k["weights_ready"] is False
    assert k["cutoff_kind"] == "upper_bound" and k["max_stage"] == 3
    small = body["kronos-small"]
    assert small["training_cutoff"].startswith("2024-07-01")
    assert small["training_cutoff_source"].startswith("Documentée")
    assert small["n_forecasts"] == 0 and small["status"] == "candidate"
    assert model_info("cryptobert").kind == body["cryptobert"]["kind"] == "sentiment"
