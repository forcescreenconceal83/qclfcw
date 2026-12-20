# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Zoo de modeles de l'arene : interface, fonctions pures des adaptateurs, registre.

Aucun poids n'est charge ici : les tests reels sont marques `models` et sautes par defaut.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.arena.models.base import (
    CandleWindow,
    ForecastModel,
    TrainingCutoff,
    expected_return,
    utc,
)
from app.arena.models.chronos import median_at_horizon
from app.arena.models.cryptobert import polarity
from app.arena.models.kronos import aggregate_bars, kronos_inputs, time_features
from app.arena.models.registry import MODELS, model_info, sync_registry, weights_ready
from app.arena.models.weights import WEIGHTS, is_downloaded, local_path, spec_by_repo
from app.models import ArenaModel

T0 = int(datetime(2026, 3, 2, 10, 0, tzinfo=UTC).timestamp() * 1000)  # lundi


def make_window(n: int = 64, start_ms: int = T0, price: float = 100.0) -> CandleWindow:
    ts = start_ms + np.arange(n, dtype=np.int64) * 60_000
    close = price + np.arange(n, dtype=np.float64) * 0.1
    return CandleWindow(ts, close - 0.05, close + 0.2, close - 0.2, close, np.full(n, 3.0))


class FakeModel(ForecastModel):
    """Prevoit la pente de la fenetre : rendement = horizon x dernier rendement minute."""

    key = "fake"
    family = "fake"
    version = "fake@0"
    cutoff = TrainingCutoff(utc(2025, 1, 1), "test", "documented")
    context_len = 16
    batch_size = 3

    def __init__(self) -> None:
        self.calls: list[int] = []

    def predict_returns(self, windows: Sequence[CandleWindow], horizon_min: int) -> list[float]:
        self.calls.append(len(windows))
        return [horizon_min * (w.close[-1] / w.close[-2] - 1.0) for w in windows]


def test_window_asof_is_close_of_last_candle() -> None:
    w = make_window(10)
    assert w.asof_ms == int(w.ts[-1]) + 60_000
    assert w.last_close == pytest.approx(100.9)
    tail = w.tail(4)
    assert len(tail) == 4 and tail.asof_ms == w.asof_ms
    assert len(w.tail(100)) == 10


def test_forecast_is_dated_and_batched_by_batch_size() -> None:
    m = FakeModel()
    items = [("BTC/USDT", make_window(40, T0 + i * 60_000)) for i in range(7)]
    out = m.predict_batch(items, horizon_min=15)
    assert m.calls == [3, 3, 1]
    assert [f.asof_ms for f in out] == [w.asof_ms for _, w in items]
    assert all(f.target_ms == f.asof_ms + 15 * 60_000 for f in out)
    single = m.predict("BTC/USDT", items[0][1], 15)
    assert single == out[0]


def test_expected_return_guards_bad_inputs() -> None:
    assert expected_return(101.0, 100.0) == pytest.approx(0.01)
    assert np.isnan(expected_return(float("nan"), 100.0))
    assert np.isnan(expected_return(101.0, 0.0))


def test_time_features_match_calendar() -> None:
    # 2026-03-02 10:07 UTC est un lundi
    ts = np.array(
        [T0 + 7 * 60_000, int(datetime(2026, 12, 31, 23, 59, tzinfo=UTC).timestamp()) * 1000]
    )
    f = time_features(ts)
    assert f[0].tolist() == [7.0, 10.0, 0.0, 2.0, 3.0]
    # 2026-12-31 est un jeudi
    assert f[1].tolist() == [59.0, 23.0, 3.0, 31.0, 12.0]


def test_kronos_inputs_shapes_and_future_stamps() -> None:
    w = make_window(32)
    x, x_stamp, y_stamp, mean, std = kronos_inputs(w, pred_len=5)
    assert x.shape == (32, 6) and x_stamp.shape == (32, 5) and y_stamp.shape == (5, 5)
    assert np.abs(x).max() <= 5.0
    # premiere minute prevue = cloture de la derniere bougie
    assert y_stamp[0, 0] == float((w.asof_ms // 60_000) % 60)
    assert mean[3] == pytest.approx(float(w.close.mean()), rel=1e-6)


def test_aggregate_bars_aligned_on_decision_time() -> None:
    w = make_window(47)  # 2 minutes en trop au debut pour des barres de 15
    bars = aggregate_bars(w, 15)
    assert len(bars) == 3
    # ts de barre = ouverture ; la derniere barre se cloture a l'instant de decision
    assert int(bars.ts[-1]) + 15 * 60_000 == w.asof_ms
    last = w.tail(15)
    assert bars.open[-1] == last.open[0] and bars.close[-1] == last.close[-1]
    assert bars.high[-1] == last.high.max() and bars.low[-1] == last.low.min()
    assert bars.volume[-1] == pytest.approx(45.0)
    assert aggregate_bars(w, 1) is w
    _, _, y_stamp, _, _ = kronos_inputs(bars, pred_len=1, bar_min=15)
    # la barre prevue s'ouvre a l'instant de decision
    assert y_stamp[0, 0] == float((w.asof_ms // 60_000) % 60)


def test_kronos_version_carries_bar_setting() -> None:
    assert model_info("kronos-mini").version.endswith("/bar15")
    assert "/bar" not in model_info("chronos-bolt-tiny").version


def test_median_at_horizon_handles_both_pipelines() -> None:
    bolt = np.arange(2 * 4 * 1, dtype=np.float32).reshape(2, 4, 1)  # (lot, horizon, quantiles)
    assert median_at_horizon(bolt, 4) == [3.0, 7.0]
    chronos2 = [np.full((1, 4, 1), 5.0), np.full((1, 4, 1), 6.0)]
    assert median_at_horizon(chronos2, 2) == [5.0, 6.0]


def test_polarity_is_bullish_minus_bearish() -> None:
    probs = np.array([[0.1, 0.2, 0.7], [0.8, 0.1, 0.1], [0.3, 0.4, 0.3]])
    assert polarity(probs) == pytest.approx([0.6, -0.7, 0.0])


def test_every_model_has_a_sourced_cutoff() -> None:
    keys = [m.key for m in MODELS]
    assert len(keys) == len(set(keys))
    for m in MODELS:
        assert m.cutoff.source.strip(), m.key
        if m.cutoff.kind in ("unknown", "walk_forward"):  # walk_forward : date par prevision
            assert m.cutoff.at is None
        else:
            assert m.cutoff.at is not None and m.cutoff.at.tzinfo is not None
        assert all(spec_by_repo(r) for r in m.weight_repos)
        assert m.version.startswith(m.repo_id + "@")
    assert model_info("kronos-small").cutoff.at == utc(2024, 7, 1)
    assert model_info("cryptobert").kind == "sentiment"


def test_unknown_cutoff_has_no_date() -> None:
    c = TrainingCutoff.unknown()
    assert c.at is None and c.ms is None and c.kind == "unknown"


def test_weights_detection(tmp_path: Path) -> None:
    spec = WEIGHTS[0]
    assert not is_downloaded(tmp_path, spec)
    d = local_path(tmp_path, spec)
    d.mkdir(parents=True)
    (d / "config.json").write_text("{}")
    assert not is_downloaded(tmp_path, spec)
    (d / "model.safetensors").write_bytes(b"0")
    assert is_downloaded(tmp_path, spec)
    assert not weights_ready(model_info("kronos-mini"), tmp_path)  # tokenizer absent


def test_sync_registry_keeps_status_and_refreshes_metadata(session: Session) -> None:
    assert sync_registry(session) == len(MODELS)
    rows = {r.key: r for r in session.execute(select(ArenaModel)).scalars()}
    assert set(rows) == {m.key for m in MODELS}
    assert rows["kronos-small"].training_cutoff_source.startswith("Documentée")
    assert json.loads(rows["chronos-2"].params_json)["cutoff_kind"] == "upper_bound"
    rows["chronos-2"].status = "retired"
    rows["chronos-2"].version = "ancienne"
    session.commit()
    assert sync_registry(session) == 0
    row = session.execute(select(ArenaModel).where(ArenaModel.key == "chronos-2")).scalar_one()
    assert row.status == "retired"
    assert row.version == model_info("chronos-2").version
