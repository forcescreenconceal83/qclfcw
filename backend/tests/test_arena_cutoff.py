# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regle anti-triche des modeles pre-entraines (ADR-031, P3) : une prevision n'est exploitable que
si son horodatage est strictement posterieur a la fin d'entrainement du modele. Sans date
connue, aucune prevision historique n'est exploitable (modele limite a l'etage 2)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from app.arena.models.base import CandleWindow, ForecastModel, TrainingCutoff, utc
from app.arena.models.cutoff import (
    exploitable_forecasts,
    exploitable_mask,
    first_exploitable_ms,
    is_exploitable,
)

CUTOFF = TrainingCutoff(utc(2025, 1, 1), "test", "documented")
CUT_MS = int(utc(2025, 1, 1).timestamp() * 1000)
MIN = 60_000


def test_forecast_before_cutoff_is_not_exploitable() -> None:
    assert not is_exploitable(CUT_MS - MIN, CUTOFF)
    assert not is_exploitable(int(utc(2024, 6, 1).timestamp() * 1000), CUTOFF)


def test_forecast_at_cutoff_is_not_exploitable() -> None:
    assert not is_exploitable(CUT_MS, CUTOFF)


def test_forecast_after_cutoff_is_exploitable() -> None:
    assert is_exploitable(CUT_MS + 1, CUTOFF)
    assert is_exploitable(CUT_MS + 15 * MIN, CUTOFF)


def test_unknown_cutoff_is_never_exploitable() -> None:
    unknown = TrainingCutoff.unknown()
    assert not is_exploitable(CUT_MS, unknown)
    assert not is_exploitable(int(utc(2030, 1, 1).timestamp() * 1000), unknown)
    assert first_exploitable_ms(unknown, 15 * MIN) is None


def test_mask_matches_scalar_rule() -> None:
    ts = np.array([CUT_MS - MIN, CUT_MS, CUT_MS + MIN, CUT_MS + 60 * MIN], dtype=np.int64)
    assert exploitable_mask(ts, CUTOFF).tolist() == [False, False, True, True]
    assert not exploitable_mask(ts, TrainingCutoff.unknown()).any()


def test_first_exploitable_is_next_step_strictly_after_cutoff() -> None:
    step = 15 * MIN
    assert first_exploitable_ms(CUTOFF, step) == CUT_MS + step
    odd = TrainingCutoff(utc(2025, 1, 1, 0, 7), "test", "upper_bound")
    assert first_exploitable_ms(odd, step) == CUT_MS + step
    first = first_exploitable_ms(odd, step)
    assert first is not None and is_exploitable(first, odd)


class SlopeModel(ForecastModel):
    key = "slope"
    family = "fake"
    version = "slope@0"
    context_len = 8

    def __init__(self, cutoff: TrainingCutoff) -> None:
        self.cutoff = cutoff

    def predict_returns(self, windows: Sequence[CandleWindow], horizon_min: int) -> list[float]:
        return [float(w.close[-1] / w.close[0] - 1.0) for w in windows]


def history(start_ms: int, n_windows: int) -> list[tuple[str, CandleWindow]]:
    items = []
    for k in range(n_windows):
        ts = start_ms + (np.arange(8, dtype=np.int64) + k * 15) * MIN
        close = 100.0 + np.arange(8, dtype=np.float64)
        items.append(("BTC/USDT", CandleWindow(ts, close, close, close, close, close)))
    return items


def test_model_without_known_cutoff_yields_no_exploitable_history() -> None:
    model = SlopeModel(TrainingCutoff.unknown())
    forecasts = model.predict_batch(history(int(utc(2025, 11, 1).timestamp() * 1000), 50), 15)
    assert len(forecasts) == 50
    assert exploitable_forecasts(forecasts, model.cutoff) == []


def test_only_post_cutoff_forecasts_are_kept() -> None:
    model = SlopeModel(CUTOFF)
    # fenetres qui chevauchent la fin d'entrainement : la moitie avant, la moitie apres
    forecasts = model.predict_batch(history(CUT_MS - 20 * 15 * MIN, 40), 15)
    kept = exploitable_forecasts(forecasts, model.cutoff)
    assert 0 < len(kept) < len(forecasts)
    assert all(f.asof_ms > CUT_MS for f in kept)
    assert all(f.asof_ms <= CUT_MS for f in forecasts if f not in kept)
