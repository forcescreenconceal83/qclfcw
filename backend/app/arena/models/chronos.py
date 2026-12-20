# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Adaptateur Chronos-Bolt et Chronos-2 (Amazon, Apache 2.0) via chronos-forecasting.

Serie d'entree : les clotures 1 minute de la fenetre. Sortie : mediane (quantile 0,5) de la
cloture a l'horizon, convertie en rendement par rapport a la derniere cloture. Les deux
pipelines sont deterministes (prevision de quantiles directe, sans echantillonnage).

torch et chronos sont importes a la construction seulement.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from app.arena.models.base import CandleWindow, ForecastModel, TrainingCutoff, expected_return


def median_at_horizon(raw: Any, horizon_min: int) -> list[float]:
    """Mediane a l'horizon depuis la sortie de predict_quantiles (quantile_levels=[0.5]).

    Chronos-Bolt renvoie un tenseur (lot, horizon, quantiles) ; Chronos-2 une liste de tenseurs
    (variables, horizon, quantiles), un par serie.
    """
    if isinstance(raw, list | tuple):
        return [float(np.asarray(q)[0, horizon_min - 1, 0]) for q in raw]
    arr = np.asarray(raw)
    return [float(v) for v in arr[:, horizon_min - 1, 0]]


class ChronosModel(ForecastModel):
    family = "chronos"

    def __init__(
        self,
        key: str,
        model_dir: Path,
        version: str,
        cutoff: TrainingCutoff,
        context_len: int,
        batch_size: int = 32,
    ) -> None:
        import torch
        from chronos import BaseChronosPipeline

        self.key = key
        self.version = version
        self.cutoff = cutoff
        self.context_len = context_len
        self.batch_size = batch_size
        self._torch = torch
        self._pipeline = BaseChronosPipeline.from_pretrained(
            str(model_dir), device_map="cpu", dtype=torch.float32
        )

    def predict_returns(self, windows: Sequence[CandleWindow], horizon_min: int) -> list[float]:
        if not windows:
            return []
        torch = self._torch
        inputs = [torch.tensor(w.close, dtype=torch.float32) for w in windows]
        with torch.inference_mode():
            quantiles, _mean = self._pipeline.predict_quantiles(
                inputs, prediction_length=horizon_min, quantile_levels=[0.5]
            )
        medians = median_at_horizon(quantiles, horizon_min)
        return [expected_return(m, w.last_close) for m, w in zip(medians, windows, strict=True)]
