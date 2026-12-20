# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Briques externes : series datees fournies en entree (previsions du zoo, sentiment, funding).

Elles ne sont pas calculees ici. Chaque valeur porte l'instant ou elle devient disponible
(`available_ts`, reception ou fin de calcul) et, si connu, l'instant de l'evenement (`event_ts`).
L'alignement sur les minutes est "as of" : a la decision de la bougie i (cloture ts[i] + 60 s), on
prend la derniere valeur deja disponible, jamais une valeur future. Une valeur trop ancienne
(`max_age_ms`) devient NaN, donc un predicat faux.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from app.arena.store import STEP_MS, FloatArray, IntArray


@dataclass(frozen=True)
class ExternalSeries:
    available_ts: IntArray
    values: FloatArray
    event_ts: IntArray | None = None
    max_age_ms: int | None = None

    def effective_ts(self) -> IntArray:
        """Instant d'utilisabilite : le plus tardif de l'evenement et de la disponibilite."""
        avail = np.asarray(self.available_ts, dtype=np.int64)
        if self.event_ts is None:
            return avail
        return np.maximum(avail, np.asarray(self.event_ts, dtype=np.int64))


@dataclass(frozen=True)
class Externals:
    """Series externes par cle. forecasts : (model_id, paire) ; sentiment et funding : paire."""

    forecasts: Mapping[tuple[str, str], ExternalSeries] = field(default_factory=dict)
    sentiment: Mapping[str, ExternalSeries] = field(default_factory=dict)
    funding: Mapping[str, ExternalSeries] = field(default_factory=dict)


def align_asof(minute_ts: IntArray, series: ExternalSeries | None) -> FloatArray:
    """Valeur disponible a la cloture de chaque bougie minute (NaN si aucune ou trop ancienne)."""
    n = int(minute_ts.shape[0])
    if series is None or series.values.shape[0] == 0:
        return np.full(n, np.nan)
    eff = series.effective_ts()
    order = np.argsort(eff, kind="stable")
    eff_sorted = eff[order]
    vals = np.asarray(series.values, dtype=np.float64)[order]
    decision = np.asarray(minute_ts, dtype=np.int64) + STEP_MS
    idx = np.searchsorted(eff_sorted, decision, side="right") - 1
    ok = idx >= 0
    out = np.full(n, np.nan)
    out[ok] = vals[idx[ok]]
    if series.max_age_ms is not None:
        age = np.where(ok, decision - eff_sorted[np.maximum(idx, 0)], 0)
        out[ok & (age > series.max_age_ms)] = np.nan
    return out
