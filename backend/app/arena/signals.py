# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Previsions stockees des modeles du zoo (ADR-031) : calculees une fois, lues par tous les agents.

Stockage numpy hors SQLite : <racine>/signals/<modele>/<PAIRE_SANS_SLASH>/<AAAA-MM>.npz, avec
  - ts : instant de decision en ms (cloture de la derniere bougie de la fenetre, sur la grille
    du pas), c'est l'horodatage d'evenement ; la prevision porte sur [ts, ts + horizon] ;
  - value : rendement simple prevu entre la cloture a ts et ts + horizon ;
  - asof : instant reel du calcul en ms (reception). En historique asof est tres posterieur a
    ts ; en direct (etage 2), un agent ne doit utiliser une prevision qu'a partir de asof ;
  - horizon_min et version : scalaires du fichier.
Le mois d'un point est celui de ts. Ecritures idempotentes (dedoublonnage par ts, la premiere
valeur stockee est conservee) et atomiques (fichier temporaire puis os.replace), comme
store.py.

Regle anti-triche : aucun point n'est calcule avant la fin d'entrainement du modele
(models/cutoff.py). Un modele sans date connue n'a aucun historique.

Le calcul (compute_history, compute_live) recoit un modele deja charge : ce module n'importe
ni torch ni les poids.
"""

from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from app.arena.models.base import CANDLE_MS, CandleWindow, ForecastModel
from app.arena.models.cutoff import exploitable_mask, first_exploitable_ms
from app.arena.store import Candles, CandleStore, month_of, pair_key
from app.core.logging import get_logger

log = get_logger(__name__)

DEFAULT_STEP_MIN = 15
DEFAULT_HORIZON_MIN = 15
# nombre d'instants de decision calcules entre deux ecritures (reprise possible)
CHUNK = 512

IntArray = NDArray[np.int64]
FloatArray = NDArray[np.float64]


def default_root() -> Path:
    from app.core.config import get_settings

    return get_settings().data_dir / "arena"


@dataclass(frozen=True)
class SignalSeries:
    ts: IntArray
    value: FloatArray
    asof: IntArray

    def __len__(self) -> int:
        return int(self.ts.shape[0])

    @classmethod
    def empty(cls) -> SignalSeries:
        i = np.empty(0, dtype=np.int64)
        return cls(i, np.empty(0, dtype=np.float64), i)

    def take(self, idx: IntArray | NDArray[np.bool_] | slice) -> SignalSeries:
        return SignalSeries(self.ts[idx], self.value[idx], self.asof[idx])

    @staticmethod
    def concat(parts: Sequence[SignalSeries]) -> SignalSeries:
        items = [p for p in parts if len(p)]
        if not items:
            return SignalSeries.empty()
        return SignalSeries(
            np.concatenate([p.ts for p in items]),
            np.concatenate([p.value for p in items]),
            np.concatenate([p.asof for p in items]),
        )


def merge_signals(existing: SignalSeries, new: SignalSeries) -> SignalSeries:
    """Union triee par ts ; en cas de doublon, la valeur deja stockee est conservee."""
    both = SignalSeries.concat([existing, new])
    if not len(both):
        return both
    _, first = np.unique(both.ts, return_index=True)
    return both.take(first.astype(np.int64))


@dataclass(frozen=True)
class SignalSummary:
    rows: int
    first_ts: int
    last_ts: int


_summary_cache: dict[str, tuple[int, int, SignalSummary | None]] = {}


class SignalStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root if root is not None else default_root()

    # --- chemins -----------------------------------------------------------------------

    def model_dir(self, model: str) -> Path:
        return self.root / "signals" / model

    def pair_dir(self, model: str, pair: str) -> Path:
        return self.model_dir(model) / pair_key(pair)

    def path(self, model: str, pair: str, month: str) -> Path:
        return self.pair_dir(model, pair) / f"{month}.npz"

    def months(self, model: str, pair: str) -> list[str]:
        d = self.pair_dir(model, pair)
        if not d.is_dir():
            return []
        return sorted(p.stem for p in d.glob("*.npz") if not p.name.startswith("."))

    # --- lecture -----------------------------------------------------------------------

    @staticmethod
    def _load(path: Path) -> SignalSeries:
        if not path.exists():
            return SignalSeries.empty()
        with np.load(path) as z:
            return SignalSeries(
                z["ts"].astype(np.int64), z["value"].astype(np.float64), z["asof"].astype(np.int64)
            )

    def read(self, model: str, pair: str, start_ms: int, end_ms: int) -> SignalSeries:
        """Previsions dont ts est dans [start_ms, end_ms), triees."""
        if end_ms <= start_ms:
            return SignalSeries.empty()
        lo, hi = month_of(start_ms), month_of(end_ms - 1)
        parts: list[SignalSeries] = []
        for m in self.months(model, pair):
            if m < lo or m > hi:
                continue
            s = self._load(self.path(model, pair, m))
            a = int(np.searchsorted(s.ts, start_ms, side="left"))
            b = int(np.searchsorted(s.ts, end_ms, side="left"))
            parts.append(s.take(slice(a, b)))
        return SignalSeries.concat(parts)

    def read_all(self, model: str, pair: str) -> SignalSeries:
        return SignalSeries.concat(
            [self._load(self.path(model, pair, m)) for m in self.months(model, pair)]
        )

    @staticmethod
    def _summary(path: Path) -> SignalSummary | None:
        try:
            st = path.stat()
        except FileNotFoundError:
            return None
        key = str(path.resolve())
        cached = _summary_cache.get(key)
        if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[2]
        with np.load(path) as z:
            ts = z["ts"]
            summary = (
                SignalSummary(int(ts.shape[0]), int(ts.min()), int(ts.max()))
                if ts.shape[0]
                else None
            )
        _summary_cache[key] = (st.st_mtime_ns, st.st_size, summary)
        return summary

    def stats(self, model: str) -> tuple[int, int | None, int | None, int]:
        """(nombre de previsions, premier ts, dernier ts, nombre de series) d'un modele, tous
        fichiers .npz confondus sous signals/<modele>/."""
        d = self.model_dir(model)
        if not d.is_dir():
            return 0, None, None, 0
        rows, first, last = 0, None, None
        series: set[str] = set()
        for p in d.rglob("*.npz"):
            if p.name.startswith("."):
                continue
            s = self._summary(p)
            if s is None:
                continue
            rows += s.rows
            first = s.first_ts if first is None else min(first, s.first_ts)
            last = s.last_ts if last is None else max(last, s.last_ts)
            series.add(p.parent.name if p.parent != d else p.stem)
        return rows, first, last, len(series)

    # --- ecriture ----------------------------------------------------------------------

    @staticmethod
    def save_npz(path: Path, **arrays: Any) -> None:
        """Ecriture atomique d'un .npz (fichier temporaire dans le meme dossier)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as f:
                np.savez_compressed(f, **arrays)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def write(
        self,
        model: str,
        pair: str,
        series: SignalSeries,
        horizon_min: int,
        version: str,
    ) -> int:
        """Ajoute des previsions ; renvoie le nombre de points nouveaux."""
        if not len(series):
            return 0
        series = merge_signals(SignalSeries.empty(), series)
        months = np.array([month_of(int(t)) for t in series.ts])
        added = 0
        for m in sorted(set(months.tolist())):
            part = series.take(months == m)
            path = self.path(model, pair, m)
            existing = self._load(path)
            merged = merge_signals(existing, part)
            n_new = len(merged) - len(existing)
            if n_new == 0:
                continue
            self.save_npz(
                path,
                ts=merged.ts,
                value=merged.value,
                asof=merged.asof,
                horizon_min=np.int64(horizon_min),
                version=np.str_(version),
            )
            added += n_new
        return added

    def replace(
        self,
        model: str,
        pair: str,
        series: SignalSeries,
        horizon_min: int,
        version: str,
    ) -> int:
        """Remplace toute la serie d'une paire (modele reentraine chaque nuit, LightGBM) :
        chaque mois est reecrit de facon atomique, les mois absents de la nouvelle serie sont
        supprimes. Renvoie le nombre de points ecrits."""
        series = merge_signals(SignalSeries.empty(), series)
        months = np.array([month_of(int(t)) for t in series.ts])
        keep: set[str] = set(months.tolist())
        for m in sorted(keep):
            part = series.take(months == m)
            self.save_npz(
                self.path(model, pair, m),
                ts=part.ts,
                value=part.value,
                asof=part.asof,
                horizon_min=np.int64(horizon_min),
                version=np.str_(version),
            )
        for m in self.months(model, pair):
            if m not in keep:
                self.path(model, pair, m).unlink(missing_ok=True)
        return len(series)


# --- fonctions pures du calcul ---------------------------------------------------------


def decision_times(start_ms: int, end_ms: int, step_ms: int) -> IntArray:
    """Instants de decision alignes sur la grille step_ms dans [start_ms, end_ms)."""
    first = -(-start_ms // step_ms) * step_ms
    if first >= end_ms:
        return np.empty(0, dtype=np.int64)
    return np.arange(first, end_ms, step_ms, dtype=np.int64)


def window_starts(candle_ts: IntArray, times: IntArray, context_len: int) -> IntArray:
    """Indice de debut de la fenetre de chaque instant, ou -1 si la fenetre est incomplete.

    La fenetre de l'instant t est faite des context_len bougies [t - context_len min, t),
    contigues : la derniere est la bougie t - 1 min, cloturee a t. Aucune bougie d'ouverture
    >= t n'y entre (anti-fuite)."""
    end = np.searchsorted(candle_ts, times, side="left")
    start = end - context_len
    ok = start >= 0
    safe_start = np.where(ok, start, 0)
    safe_last = np.where(end > 0, end - 1, 0)
    n = candle_ts.shape[0]
    if n == 0:
        return np.full(times.shape, -1, dtype=np.int64)
    ok &= candle_ts[np.minimum(safe_last, n - 1)] == times - CANDLE_MS
    ok &= candle_ts[np.minimum(safe_start, n - 1)] == times - context_len * CANDLE_MS
    return np.where(ok, start, -1).astype(np.int64)


def candle_window(c: Candles, start: int, length: int) -> CandleWindow:
    s = slice(start, start + length)
    return CandleWindow(c.ts[s], c.open[s], c.high[s], c.low[s], c.close[s], c.volume[s])


@dataclass
class RunStats:
    model: str
    pair: str
    computed: int = 0
    written: int = 0
    skipped_existing: int = 0
    skipped_incomplete: int = 0
    seconds: float = 0.0

    @property
    def per_forecast_s(self) -> float:
        return self.seconds / self.computed if self.computed else 0.0


def compute_history(
    model: ForecastModel,
    candles: CandleStore,
    signals: SignalStore,
    pair: str,
    start_ms: int,
    end_ms: int,
    step_min: int = DEFAULT_STEP_MIN,
    horizon_min: int = DEFAULT_HORIZON_MIN,
    clock: Callable[[], float] = time.time,
    chunk: int = CHUNK,
) -> RunStats:
    """Previsions historiques d'une paire sur [start_ms, end_ms), au pas step_min, apres la fin
    d'entrainement seulement. Reprend la ou il s'est arrete (instants deja stockes sautes)."""
    stats = RunStats(model.key, pair)
    step_ms = step_min * 60_000
    first_ok = first_exploitable_ms(model.cutoff, step_ms)
    if first_ok is None:
        log.info("arena_signals_no_cutoff", model=model.key, pair=pair)
        return stats
    times = decision_times(max(start_ms, first_ok), end_ms, step_ms)
    times = times[exploitable_mask(times, model.cutoff)]
    if not times.shape[0]:
        return stats
    existing = signals.read(model.key, pair, int(times[0]), int(times[-1]) + 1)
    if len(existing):
        keep = ~np.isin(times, existing.ts)
        stats.skipped_existing = int((~keep).sum())
        times = times[keep]
    if not times.shape[0]:
        return stats
    ctx = model.context_len
    c = candles.read(pair, int(times[0]) - ctx * CANDLE_MS, int(times[-1]))
    starts = window_starts(c.ts, times, ctx)
    ok = starts >= 0
    stats.skipped_incomplete = int((~ok).sum())
    times, starts = times[ok], starts[ok]
    for a in range(0, times.shape[0], chunk):
        t_chunk, s_chunk = times[a : a + chunk], starts[a : a + chunk]
        items = [(pair, candle_window(c, int(s), ctx)) for s in s_chunk]
        t0 = clock()
        forecasts = model.predict_batch(items, horizon_min)
        stats.seconds += clock() - t0
        stats.computed += len(forecasts)
        asof = int(clock() * 1000)
        series = SignalSeries(
            ts=t_chunk.copy(),
            value=np.array([f.value for f in forecasts], dtype=np.float64),
            asof=np.full(t_chunk.shape, asof, dtype=np.int64),
        )
        stats.written += signals.write(model.key, pair, series, horizon_min, model.version)
        log.info(
            "arena_signals_chunk",
            model=model.key,
            pair=pair,
            done=a + len(t_chunk),
            total=int(times.shape[0]),
            per_forecast_ms=round(1000 * stats.per_forecast_s, 2),
        )
    return stats


def latest_decision_time(last_candle_ts: int, step_min: int) -> int:
    """Dernier instant de la grille dont la bougie precedente est cloturee."""
    step_ms = step_min * 60_000
    return ((last_candle_ts + CANDLE_MS) // step_ms) * step_ms


def compute_live(
    model: ForecastModel,
    candles: CandleStore,
    signals: SignalStore,
    pairs: Sequence[str],
    now_ms: int,
    step_min: int = DEFAULT_STEP_MIN,
    horizon_min: int = DEFAULT_HORIZON_MIN,
    max_lag_min: int = 30,
) -> dict[str, int]:
    """Prevision du dernier instant de la grille pour chaque paire, en un lot. Une paire dont
    les bougies ont plus de max_lag_min de retard, ou dont l'instant est deja stocke, est
    sautee. Renvoie {paire: points ecrits}."""
    ctx = model.context_len
    items: list[tuple[str, CandleWindow]] = []
    times: list[int] = []
    for pair in pairs:
        last = candles.last_ts(pair)
        if last is None:
            continue
        t = latest_decision_time(last, step_min)
        if now_ms - t > max_lag_min * 60_000:
            continue
        if not exploitable_mask(np.array([t], dtype=np.int64), model.cutoff)[0]:
            continue
        if len(signals.read(model.key, pair, t, t + 1)):
            continue
        c = candles.read(pair, t - ctx * CANDLE_MS, t)
        start = window_starts(c.ts, np.array([t], dtype=np.int64), ctx)[0]
        if start < 0:
            continue
        items.append((pair, candle_window(c, int(start), ctx)))
        times.append(t)
    if not items:
        return {}
    forecasts = model.predict_batch(items, horizon_min)
    asof = int(time.time() * 1000)
    written: dict[str, int] = {}
    for (pair, _), t, f in zip(items, times, forecasts, strict=True):
        series = SignalSeries(
            np.array([t], dtype=np.int64),
            np.array([f.value], dtype=np.float64),
            np.array([asof], dtype=np.int64),
        )
        written[pair] = signals.write(model.key, pair, series, horizon_min, model.version)
    return written
