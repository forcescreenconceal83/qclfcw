# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regle anti-triche des modeles pre-entraines (ADR-031, P3), fonctions pures.

Une prevision n'est exploitable que si son horodatage (instant de decision, asof) est
strictement posterieur a la fin d'entrainement du modele. Un modele dont la date est inconnue
ne produit aucune prevision exploitable sur l'historique : il est limite a l'etage 2.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from app.arena.models.base import Forecast, TrainingCutoff


def is_exploitable(forecast_ts_ms: int, cutoff: TrainingCutoff) -> bool:
    cut = cutoff.ms
    return cut is not None and forecast_ts_ms > cut


def exploitable_mask(ts_ms: NDArray[np.int64], cutoff: TrainingCutoff) -> NDArray[np.bool_]:
    cut = cutoff.ms
    if cut is None:
        return np.zeros(ts_ms.shape, dtype=np.bool_)
    return np.asarray(ts_ms > cut, dtype=np.bool_)


def exploitable_forecasts(forecasts: Sequence[Forecast], cutoff: TrainingCutoff) -> list[Forecast]:
    return [f for f in forecasts if is_exploitable(f.asof_ms, cutoff)]


def first_exploitable_ms(cutoff: TrainingCutoff, step_ms: int) -> int | None:
    """Premier instant aligne sur la grille step_ms strictement posterieur a la fin
    d'entrainement ; None si la date est inconnue."""
    cut = cutoff.ms
    if cut is None:
        return None
    return (cut // step_ms + 1) * step_ms
