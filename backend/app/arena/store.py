# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Bougies 1 minute de l'arene en fichiers numpy (ADR-031), hors SQLite.

Un fichier par paire et par mois : <racine>/ohlcv/<PAIRE_SANS_SLASH>/<AAAA-MM>.npz, avec les
colonnes ts (ms, ouverture de la bougie), open, high, low, close, volume et ingested_at (ms,
reception par la plateforme). Le double horodatage sert l'anti-fuite : une bougie n'est
utilisable qu'apres sa cloture (ts + 60 s) et sa reception.

Ecritures idempotentes (dedoublonnage par ts, la premiere version recue est conservee) et
atomiques (fichier temporaire dans le meme dossier, puis os.replace). La racine par defaut est
data/arena, soit /srv/data/arena dans le conteneur (meme montage que la base).
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

STEP_MS = 60_000
PRICE_COLUMNS = ("open", "high", "low", "close", "volume")
# au-dela de ce retard (depuis la cloture de la derniere bougie), une paire est "en retard"
STALE_AFTER_S = 30 * 60.0

IntArray = NDArray[np.int64]
FloatArray = NDArray[np.float64]


def default_root() -> Path:
    from app.core.config import get_settings

    return get_settings().data_dir / "arena"


def pair_key(pair: str) -> str:
    """BTC/USDT -> BTCUSDT (nom de dossier)."""
    return pair.replace("/", "").replace(":", "")


def month_of(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC).strftime("%Y-%m")


@dataclass(frozen=True)
class Gap:
    """Trou [start_ms, end_ms) : start_ms est la premiere minute manquante, end_ms la bougie
    presente suivante."""

    start_ms: int
    end_ms: int

    @property
    def minutes(self) -> int:
        return (self.end_ms - self.start_ms) // STEP_MS


@dataclass(frozen=True)
class Candles:
    ts: IntArray
    open: FloatArray
    high: FloatArray
    low: FloatArray
    close: FloatArray
    volume: FloatArray
    ingested_at: IntArray

    def __len__(self) -> int:
        return int(self.ts.shape[0])

    @classmethod
    def empty(cls) -> Candles:
        i = np.empty(0, dtype=np.int64)
        f = np.empty(0, dtype=np.float64)
        return cls(i, f, f, f, f, f, i)

    @classmethod
    def from_rows(cls, rows: Sequence[Sequence[float]], ingested_at_ms: int) -> Candles:
        """Lignes ccxt [ts, open, high, low, close, volume] -> colonnes typees."""
        if not rows:
            return cls.empty()
        arr = np.asarray([list(r[:6]) for r in rows], dtype=np.float64)
        ts = arr[:, 0].astype(np.int64)
        return cls(
            ts=ts,
            open=arr[:, 1].copy(),
            high=arr[:, 2].copy(),
            low=arr[:, 3].copy(),
            close=arr[:, 4].copy(),
            volume=arr[:, 5].copy(),
            ingested_at=np.full(ts.shape[0], ingested_at_ms, dtype=np.int64),
        )

    def take(self, idx: IntArray | NDArray[np.bool_] | slice) -> Candles:
        return Candles(
            ts=self.ts[idx],
            open=self.open[idx],
            high=self.high[idx],
            low=self.low[idx],
            close=self.close[idx],
            volume=self.volume[idx],
            ingested_at=self.ingested_at[idx],
        )

    @staticmethod
    def concat(parts: Iterable[Candles]) -> Candles:
        items = [p for p in parts if len(p)]
        if not items:
            return Candles.empty()
        if len(items) == 1:
            return items[0]
        return Candles(
            ts=np.concatenate([p.ts for p in items]),
            open=np.concatenate([p.open for p in items]),
            high=np.concatenate([p.high for p in items]),
            low=np.concatenate([p.low for p in items]),
            close=np.concatenate([p.close for p in items]),
            volume=np.concatenate([p.volume for p in items]),
            ingested_at=np.concatenate([p.ingested_at for p in items]),
        )


def find_gaps(ts: IntArray, step: int = STEP_MS) -> list[Gap]:
    """Trous dans une serie de ts triee et sans doublon."""
    if ts.shape[0] < 2:
        return []
    diffs = np.diff(ts)
    idx = np.nonzero(diffs > step)[0]
    return [Gap(int(ts[i]) + step, int(ts[i + 1])) for i in idx]


def merge(existing: Candles, new: Candles) -> Candles:
    """Union triee par ts ; en cas de doublon, la version deja stockee (puis la premiere du lot)
    est conservee."""
    both = Candles.concat([existing, new])
    if not len(both):
        return both
    # np.unique renvoie l'indice de la premiere occurrence : existing passe avant new
    _, first_idx = np.unique(both.ts, return_index=True)
    return both.take(first_idx.astype(np.int64))


def data_status(
    lags_s: Sequence[float | None], expected_pairs: int, stale_after_s: float = STALE_AFTER_S
) -> str:
    """Statut global affiche tel quel : vide, partiel, en retard ou a jour."""
    known = [lag for lag in lags_s if lag is not None]
    if not known:
        return "vide"
    if any(lag > stale_after_s for lag in known):
        return "en retard"
    if len(known) < expected_pairs:
        return "partiel"
    return "à jour"


@dataclass(frozen=True)
class MonthSummary:
    rows: int
    first_ts: int
    last_ts: int
    gaps: tuple[Gap, ...]


@dataclass(frozen=True)
class PairCoverage:
    pair: str
    first_ts: int | None = None
    last_ts: int | None = None
    rows: int = 0
    expected_rows: int = 0
    missing_minutes: int = 0
    gaps: list[Gap] = field(default_factory=list)
    lag_s: float | None = None  # depuis la cloture de la derniere bougie
    months: list[str] = field(default_factory=list)


# resume par fichier, invalide quand (mtime, taille) change ; partage entre instances
_summary_cache: dict[str, tuple[int, int, MonthSummary]] = {}


class CandleStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root if root is not None else default_root()

    # --- chemins -----------------------------------------------------------------------

    def pair_dir(self, pair: str) -> Path:
        return self.root / "ohlcv" / pair_key(pair)

    def path(self, pair: str, month: str) -> Path:
        return self.pair_dir(pair) / f"{month}.npz"

    def months(self, pair: str) -> list[str]:
        d = self.pair_dir(pair)
        if not d.is_dir():
            return []
        return sorted(p.stem for p in d.glob("*.npz") if not p.name.startswith("."))

    # --- lecture -----------------------------------------------------------------------

    @staticmethod
    def _load(path: Path) -> Candles:
        if not path.exists():
            return Candles.empty()
        with np.load(path) as z:
            return Candles(
                ts=z["ts"].astype(np.int64),
                open=z["open"].astype(np.float64),
                high=z["high"].astype(np.float64),
                low=z["low"].astype(np.float64),
                close=z["close"].astype(np.float64),
                volume=z["volume"].astype(np.float64),
                ingested_at=z["ingested_at"].astype(np.int64),
            )

    def read(self, pair: str, start_ms: int, end_ms: int) -> Candles:
        """Bougies dont ts est dans [start_ms, end_ms), triees."""
        if end_ms <= start_ms:
            return Candles.empty()
        lo, hi = month_of(start_ms), month_of(end_ms - 1)
        parts: list[Candles] = []
        for m in self.months(pair):
            if m < lo or m > hi:
                continue
            c = self._load(self.path(pair, m))
            a = int(np.searchsorted(c.ts, start_ms, side="left"))
            b = int(np.searchsorted(c.ts, end_ms, side="left"))
            parts.append(c.take(slice(a, b)))
        return Candles.concat(parts)

    def read_many(self, pairs: Sequence[str], start_ms: int, end_ms: int) -> dict[str, Candles]:
        return {p: self.read(p, start_ms, end_ms) for p in pairs}

    def _summary(self, path: Path) -> MonthSummary | None:
        try:
            st = path.stat()
        except FileNotFoundError:
            return None
        key = str(path.resolve())
        cached = _summary_cache.get(key)
        if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[2]
        with np.load(path) as z:
            ts = z["ts"].astype(np.int64)
        if ts.shape[0] == 0:
            return None
        summary = MonthSummary(
            rows=int(ts.shape[0]),
            first_ts=int(ts[0]),
            last_ts=int(ts[-1]),
            gaps=tuple(find_gaps(ts)),
        )
        _summary_cache[key] = (st.st_mtime_ns, st.st_size, summary)
        return summary

    def first_ts(self, pair: str) -> int | None:
        for m in self.months(pair):
            s = self._summary(self.path(pair, m))
            if s is not None:
                return s.first_ts
        return None

    def last_ts(self, pair: str) -> int | None:
        for m in reversed(self.months(pair)):
            s = self._summary(self.path(pair, m))
            if s is not None:
                return s.last_ts
        return None

    def coverage(self, pair: str, now_ms: int) -> PairCoverage:
        months: list[str] = []
        gaps: list[Gap] = []
        rows = 0
        first: int | None = None
        last: int | None = None
        for m in self.months(pair):
            s = self._summary(self.path(pair, m))
            if s is None:
                continue
            months.append(m)
            if last is not None and s.first_ts - last > STEP_MS:
                gaps.append(Gap(last + STEP_MS, s.first_ts))
            gaps.extend(s.gaps)
            rows += s.rows
            first = s.first_ts if first is None else first
            last = s.last_ts
        if first is None or last is None:
            return PairCoverage(pair=pair)
        expected = (last - first) // STEP_MS + 1
        return PairCoverage(
            pair=pair,
            first_ts=first,
            last_ts=last,
            rows=rows,
            expected_rows=expected,
            missing_minutes=sum(g.minutes for g in gaps),
            gaps=gaps,
            lag_s=max(0.0, (now_ms - (last + STEP_MS)) / 1000.0),
            months=months,
        )

    # --- ecriture ----------------------------------------------------------------------

    def _save(self, path: Path, candles: Candles) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as f:
                np.savez_compressed(
                    f,
                    ts=candles.ts,
                    open=candles.open,
                    high=candles.high,
                    low=candles.low,
                    close=candles.close,
                    volume=candles.volume,
                    ingested_at=candles.ingested_at,
                )
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def write(self, pair: str, rows: Sequence[Sequence[float]], ingested_at_ms: int) -> int:
        """Ajoute des bougies [ts, o, h, l, c, v] ; renvoie le nombre de bougies nouvelles.
        Un mois sans bougie nouvelle n'est pas reecrit."""
        new = Candles.from_rows(rows, ingested_at_ms)
        if not len(new):
            return 0
        new = merge(Candles.empty(), new)  # tri et dedoublonnage dans le lot
        added = 0
        month_keys = np.array([month_of(int(t)) for t in new.ts])
        for m in sorted(set(month_keys.tolist())):
            part = new.take(month_keys == m)
            path = self.path(pair, m)
            existing = self._load(path)
            merged = merge(existing, part)
            n_new = len(merged) - len(existing)
            if n_new == 0:
                continue
            self._save(path, merged)
            added += n_new
        return added
