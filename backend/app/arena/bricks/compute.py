# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Calcul d'une brique sur les bougies minute d'une paire, avec memoisation en memoire.

`compute_brick` est pur. `PairContext` garde en memoire les series deja calculees pour une paire
(cle canonique de la brique) afin que des milliers d'agents partagent les memes calculs ; le
cache est borne (LRU) et ne fait aucune entree-sortie.
"""

from __future__ import annotations

from collections import OrderedDict

import numpy as np

from app.arena.bricks import indicators as ind
from app.arena.bricks.external import Externals, align_asof
from app.arena.bricks.specs import (
    AnyBrick,
    Bollinger,
    Donchian,
    Funding,
    MaCross,
    ModelForecast,
    Roc,
    Rsi,
    Sentiment,
    Volatility,
    Vwap,
    brick_key,
)
from app.arena.market import PairBars
from app.arena.store import FloatArray, IntArray


def compute_brick(
    spec: AnyBrick,
    pair: str,
    ts: IntArray,
    bars: PairBars,
    externals: Externals | None = None,
) -> FloatArray:
    """Serie de la brique alignee sur `ts` (une valeur par bougie minute)."""
    ext = externals or Externals()
    if isinstance(spec, MaCross):
        return ind.ma_cross(bars.close, spec.fast, spec.slow, spec.kind)
    if isinstance(spec, Donchian):
        return ind.donchian_position(bars.high, bars.low, bars.close, spec.period)
    if isinstance(spec, Rsi):
        return ind.rsi(bars.close, spec.period)
    if isinstance(spec, Bollinger):
        return ind.bollinger_pctb(bars.close, spec.period, spec.width)
    if isinstance(spec, Vwap):
        return ind.vwap_deviation(bars.high, bars.low, bars.close, bars.volume, spec.period)
    if isinstance(spec, Volatility):
        if spec.method == "atr":
            return ind.atr_ratio(bars.high, bars.low, bars.close, spec.period)
        return ind.volatility_std(bars.close, spec.period)
    if isinstance(spec, Roc):
        return ind.roc(bars.close, spec.period)
    if isinstance(spec, ModelForecast):
        return align_asof(ts, ext.forecasts.get((spec.model_id, pair)))
    if isinstance(spec, Sentiment):
        return align_asof(ts, ext.sentiment.get(pair))
    if isinstance(spec, Funding):
        return align_asof(ts, ext.funding.get(pair))
    raise TypeError(f"brique inconnue : {spec!r}")


class PairContext:
    """Bougies d'une paire, series externes et cache des briques deja calculees."""

    def __init__(
        self,
        pair: str,
        ts: IntArray,
        bars: PairBars,
        externals: Externals | None = None,
        max_cached: int = 256,
    ) -> None:
        self.pair = pair
        self.ts = ts
        self.bars = bars
        self.externals = externals
        self.max_cached = max_cached
        self._cache: OrderedDict[str, FloatArray] = OrderedDict()

    def series(self, spec: AnyBrick) -> FloatArray:
        key = brick_key(spec)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            return hit
        values = compute_brick(spec, self.pair, self.ts, self.bars, self.externals)
        values.setflags(write=False)
        self._cache[key] = values
        if len(self._cache) > self.max_cached:
            self._cache.popitem(last=False)
        return values

    def value_at(self, spec: AnyBrick, i: int) -> float | None:
        v = float(self.series(spec)[i])
        return None if np.isnan(v) else v
