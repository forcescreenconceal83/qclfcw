# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Adaptateur Kronos (NeoQuasar, MIT) : modele de fondation sur bougies OHLCV.

Le code d'inference vient du depot officiel (vendor/kronos/). On reprend la preparation de
KronosPredictor.predict_batch (normalisation par serie, variables calendaires) en numpy, sans
DataFrame, puis on appelle KronosPredictor.generate sur le lot. Kronos echantillonne ses
tokens : la graine est fixee a chaque lot pour que les previsions stockees soient
reproductibles, et sample_count echantillons sont moyennes.

Barres agregees (bar_min) : Kronos genere ses barres une par une, sans cache, chaque pas
relisant tout le contexte. Sur des bougies 1 minute, un horizon de 15 minutes coute 15 passes
(81 ms par prevision pour Kronos-mini, mesure du 2026-11-02). On agrege donc la fenetre en
barres de bar_min minutes alignees sur l'instant de decision (Kronos est pre-entraine sur des
barres 15 minutes de Binance, entre autres) : un horizon de 15 minutes = 1 pas. La prevision
garde le meme sens (rendement entre la cloture a t et t + horizon).

torch est importe a la construction seulement.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from app.arena.models.base import CandleWindow, ForecastModel, TrainingCutoff, expected_return

CLIP = 5.0


def time_features(ts_ms: NDArray[np.int64]) -> NDArray[np.float32]:
    """Colonnes minute, heure, jour de semaine (lundi = 0), jour du mois, mois : l'ordre de
    calc_time_stamps du depot Kronos."""
    t = ts_ms.astype("datetime64[ms]")
    minutes = t.astype("datetime64[m]").astype(np.int64)
    days = t.astype("datetime64[D]")
    months = t.astype("datetime64[M]")
    minute = minutes % 60
    hour = (minutes // 60) % 24
    # 1970-01-01 etait un jeudi (3 si lundi = 0)
    weekday = (days.astype(np.int64) + 3) % 7
    day = (days - months).astype(np.int64) + 1
    month = months.astype(np.int64) % 12 + 1
    return np.stack([minute, hour, weekday, day, month], axis=1).astype(np.float32)


def aggregate_bars(window: CandleWindow, bar_min: int) -> CandleWindow:
    """Bougies 1 minute -> barres de bar_min minutes, alignees sur la fin de la fenetre (les
    minutes en trop au debut sont ignorees). ts d'une barre = ouverture de sa premiere minute."""
    if bar_min <= 1:
        return window
    n = (len(window) // bar_min) * bar_min
    w = window.tail(n)
    shape = (n // bar_min, bar_min)
    return CandleWindow(
        ts=w.ts.reshape(shape)[:, 0].copy(),
        open=w.open.reshape(shape)[:, 0].copy(),
        high=w.high.reshape(shape).max(axis=1),
        low=w.low.reshape(shape).min(axis=1),
        close=w.close.reshape(shape)[:, -1].copy(),
        volume=w.volume.reshape(shape).sum(axis=1),
    )


def kronos_inputs(
    bars: CandleWindow, pred_len: int, bar_min: int = 1
) -> tuple[
    NDArray[np.float32], NDArray[np.float32], NDArray[np.float32], NDArray[Any], NDArray[Any]
]:
    """Entrees normalisees d'une serie de barres : x, x_stamp, y_stamp, moyenne, ecart type.
    La premiere barre prevue s'ouvre a la cloture de la derniere barre (instant de decision)."""
    ohlc = np.stack([bars.open, bars.high, bars.low, bars.close], axis=1)
    amount = bars.volume * ohlc.mean(axis=1)
    x = np.column_stack([ohlc, bars.volume, amount]).astype(np.float32)
    mean, std = x.mean(axis=0), x.std(axis=0)
    x_norm = np.clip((x - mean) / (std + 1e-5), -CLIP, CLIP).astype(np.float32)
    asof = int(bars.ts[-1]) + bar_min * 60_000
    future = asof + np.arange(pred_len, dtype=np.int64) * bar_min * 60_000
    return x_norm, time_features(bars.ts), time_features(future), mean, std


class KronosModel(ForecastModel):
    family = "kronos"

    def __init__(
        self,
        key: str,
        model_dir: Path,
        tokenizer_dir: Path,
        version: str,
        cutoff: TrainingCutoff,
        context_len: int,
        bar_min: int = 1,
        sample_count: int = 1,
        seed: int = 42,
        batch_size: int = 32,
    ) -> None:
        import torch

        from app.arena.models.vendor.kronos import Kronos, KronosPredictor, KronosTokenizer

        self.key = key
        self.version = version
        self.cutoff = cutoff
        # context_len : barres vues par Kronos ; la fenetre lue est en bougies 1 minute
        self.bars = context_len
        self.bar_min = bar_min
        self.context_len = context_len * bar_min
        self.sample_count = sample_count
        self.seed = seed
        self.batch_size = batch_size
        self._torch = torch
        tokenizer = KronosTokenizer.from_pretrained(str(tokenizer_dir)).eval()
        model = Kronos.from_pretrained(str(model_dir)).eval()
        self._predictor = KronosPredictor(
            model, tokenizer, device="cpu", max_context=context_len, clip=CLIP
        )

    def predict_returns(self, windows: Sequence[CandleWindow], horizon_min: int) -> list[float]:
        if not windows:
            return []
        lengths = {len(w) for w in windows}
        if len(lengths) != 1:
            # Kronos traite un lot de series de meme longueur : on decoupe par longueur
            out: dict[int, float] = {}
            for n in lengths:
                idx = [i for i, w in enumerate(windows) if len(w) == n]
                vals = self.predict_returns([windows[i] for i in idx], horizon_min)
                out.update(zip(idx, vals, strict=True))
            return [out[i] for i in range(len(windows))]
        if horizon_min % self.bar_min:
            raise ValueError(f"horizon {horizon_min} non multiple de la barre {self.bar_min}")
        pred_len = horizon_min // self.bar_min
        bars = [aggregate_bars(w, self.bar_min) for w in windows]
        prepared = [kronos_inputs(b, pred_len, self.bar_min) for b in bars]
        x = np.stack([p[0] for p in prepared])
        x_stamp = np.stack([p[1] for p in prepared])
        y_stamp = np.stack([p[2] for p in prepared])
        self._torch.manual_seed(self.seed)
        preds = self._predictor.generate(
            x, x_stamp, y_stamp, pred_len, 1.0, 0, 0.9, self.sample_count, False
        )
        values: list[float] = []
        close_col = 3
        for i, w in enumerate(windows):
            mean, std = prepared[i][3], prepared[i][4]
            close = float(preds[i, pred_len - 1, close_col] * (std[close_col] + 1e-5))
            close += float(mean[close_col])
            values.append(expected_return(close, w.last_close))
        return values
