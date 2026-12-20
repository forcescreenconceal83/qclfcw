# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Fenetre de marche de l'arene : bougies minute de plusieurs paires sur une grille commune.

`MarketWindow` et `align_candles` sont purs. `load_market_window` est la seule fonction avec
entree-sortie (lecture des fichiers numpy de `arena/store.py`) ; elle est separee pour que les
briques, le simulateur et la passe rapide restent sans I/O.

Alignement : jointure interne sur ts. Une minute absente pour l'une des paires est retiree pour
toutes ; les trous restent donc des bougies consecutives dans la grille (limite connue, faible
sur les paires liquides).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import reduce

import numpy as np

from app.arena.store import STEP_MS, Candles, CandleStore, FloatArray, IntArray


@dataclass(frozen=True)
class PairBars:
    open: FloatArray
    high: FloatArray
    low: FloatArray
    close: FloatArray
    volume: FloatArray

    def __len__(self) -> int:
        return int(self.close.shape[0])

    def take(self, idx: slice | IntArray) -> PairBars:
        return PairBars(
            open=self.open[idx],
            high=self.high[idx],
            low=self.low[idx],
            close=self.close[idx],
            volume=self.volume[idx],
        )


@dataclass(frozen=True)
class MarketWindow:
    """ts : ouverture de chaque bougie (ms) ; la bougie i est cloturee a ts[i] + 60 s."""

    ts: IntArray
    bars: Mapping[str, PairBars]

    def __len__(self) -> int:
        return int(self.ts.shape[0])

    @property
    def pairs(self) -> list[str]:
        return sorted(self.bars)

    def slice(self, start: int, stop: int) -> MarketWindow:
        s = slice(start, stop)
        return MarketWindow(ts=self.ts[s], bars={p: b.take(s) for p, b in self.bars.items()})

    def subset(self, pairs: Sequence[str]) -> MarketWindow:
        return MarketWindow(ts=self.ts, bars={p: self.bars[p] for p in pairs})


def align_candles(candles: Mapping[str, Candles]) -> MarketWindow:
    """Jointure interne sur ts des bougies de plusieurs paires (triees, sans doublon)."""
    items = {p: c for p, c in candles.items() if len(c)}
    if not items or len(items) != len(candles):
        return MarketWindow(ts=np.empty(0, dtype=np.int64), bars={})
    common: IntArray = reduce(np.intersect1d, [c.ts for c in items.values()])
    bars: dict[str, PairBars] = {}
    for pair, c in items.items():
        idx = np.searchsorted(c.ts, common).astype(np.int64)
        bars[pair] = PairBars(
            open=c.open[idx], high=c.high[idx], low=c.low[idx], close=c.close[idx],
            volume=c.volume[idx],
        )  # fmt: skip
    return MarketWindow(ts=common.astype(np.int64), bars=bars)


def window_from_arrays(ts: IntArray, bars: Mapping[str, Mapping[str, FloatArray]]) -> MarketWindow:
    """Construit une fenetre depuis des tableaux (tests, series synthetiques)."""
    return MarketWindow(
        ts=np.asarray(ts, dtype=np.int64),
        bars={
            p: PairBars(**{k: np.asarray(v[k], dtype=np.float64) for k in PairBars.__annotations__})
            for p, v in bars.items()
        },
    )


def load_market_window(
    store: CandleStore, pairs: Sequence[str], start_ms: int, end_ms: int
) -> MarketWindow:
    """I/O : lit les bougies [start_ms, end_ms) des paires et les aligne."""
    return align_candles(store.read_many(sorted(pairs), start_ms, end_ms))


def days_to_bars(days: float) -> int:
    return int(days * 24 * 60 * 60 * 1000 // STEP_MS)
