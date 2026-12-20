# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Adaptateur TiRex v1 (NX-AI, xLSTM, NXAI Community License) via tirex-ts (ADR-039).

Serie d'entree : les clotures 1 minute de la fenetre. Sortie : mediane (quantile 0,5, cinquieme
des neuf quantiles 0,1 a 0,9) de la cloture a l'horizon, convertie en rendement par rapport a
la derniere cloture. Prevision deterministe (quantiles directs, sans echantillonnage).

Backend torch sur processeur, sans torch.compile (le conteneur n'a pas de compilateur C) :
environ 80 ms par prevision, cout domine par Python, d'ou un calcul d'historique en plusieurs
processus d'un thread (scripts/arena_signals.py --workers).

torch et tirex sont importes a la construction seulement.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from app.arena.models.base import CandleWindow, ForecastModel, TrainingCutoff, expected_return

CHECKPOINT = "model.ckpt"
MEDIAN_INDEX = 4  # quantiles 0,1 ... 0,9


def median_at_horizon(quantiles: Any, horizon_min: int) -> list[float]:
    """Mediane a l'horizon depuis la sortie (lot, horizon, 9 quantiles) de TiRex."""
    arr = np.asarray(quantiles)
    return [float(v) for v in arr[:, horizon_min - 1, MEDIAN_INDEX]]


class TirexModel(ForecastModel):
    family = "tirex"

    def __init__(
        self,
        key: str,
        model_dir: Path,
        version: str,
        cutoff: TrainingCutoff,
        context_len: int,
        batch_size: int = 64,
    ) -> None:
        import torch
        from tirex import TiRexZero

        self.key = key
        self.version = version
        self.cutoff = cutoff
        self.context_len = context_len
        self.batch_size = batch_size
        self._torch = torch
        self._model = TiRexZero.from_pretrained(
            str(model_dir / CHECKPOINT), backend="torch", device="cpu"
        )

    def predict_returns(self, windows: Sequence[CandleWindow], horizon_min: int) -> list[float]:
        if not windows:
            return []
        torch = self._torch
        n = max(len(w.close) for w in windows)
        # fenetres de longueurs differentes : completees a gauche par NaN (valeurs manquantes,
        # gerees par TiRex)
        rows = [np.concatenate([np.full(n - len(w.close), np.nan), w.close]) for w in windows]
        ctx = torch.tensor(np.stack(rows), dtype=torch.float32)
        with torch.inference_mode():
            quantiles, _mean = self._model.forecast(
                ctx, prediction_length=horizon_min, batch_size=self.batch_size
            )
        medians = median_at_horizon(quantiles, horizon_min)
        return [expected_return(m, w.last_close) for m, w in zip(medians, windows, strict=True)]
