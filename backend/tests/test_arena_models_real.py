# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Tests d'integration du zoo avec les vrais poids (marqueur `models`, sautes par defaut).

Lancer : ARENA_DATA_DIR=/chemin/vers/data uv run pytest -m models tests/test_arena_models_real.py
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import pytest

from app.arena.models.base import CandleWindow
from app.arena.models.registry import (
    forecast_models,
    load_forecast_model,
    load_sentiment_model,
    model_info,
    weights_ready,
)
from app.core.config import get_settings

pytestmark = pytest.mark.models

DATA_DIR = Path(os.environ.get("ARENA_DATA_DIR", "") or get_settings().data_dir)


def synthetic_window(n: int = 512) -> CandleWindow:
    rng = np.random.default_rng(0)
    ts = 1_767_225_600_000 + np.arange(n, dtype=np.int64) * 60_000
    close = 100_000 * np.exp(np.cumsum(rng.normal(0, 5e-4, n)))
    return CandleWindow(ts, close, close * 1.0005, close * 0.9995, close, rng.uniform(1, 5, n))


@pytest.mark.parametrize("key", [m.key for m in forecast_models()])
def test_forecast_model_runs(key: str) -> None:
    info = model_info(key)
    if not weights_ready(info, DATA_DIR):
        pytest.skip(f"poids absents dans {DATA_DIR}")
    model = load_forecast_model(info, DATA_DIR)
    out = model.predict_batch([("BTC/USDT", synthetic_window())] * 2, horizon_min=15)
    assert len(out) == 2
    assert all(math.isfinite(f.value) and abs(f.value) < 0.2 for f in out)


def test_cryptobert_polarity() -> None:
    info = model_info("cryptobert")
    if not weights_ready(info, DATA_DIR):
        pytest.skip(f"poids absents dans {DATA_DIR}")
    model = load_sentiment_model(info, DATA_DIR)
    bull, bear = model.score(["Bitcoin to the moon, buying more!", "Crash incoming, sell all"])
    assert bull > 0 > bear
