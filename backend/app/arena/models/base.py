# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Interface commune du zoo de modeles de l'arene (ADR-031).

Un modele de prevision recoit une fenetre de bougies 1 minute et renvoie un rendement prevu a un
horizon donne, date a l'instant de decision (cloture de la derniere bougie de la fenetre). Un
modele de sentiment recoit des textes et renvoie un score entre -1 (baissier) et +1 (haussier).

Chaque modele porte sa date de fin d'entrainement et la source de cette date : la regle
anti-triche (cutoff.py) s'en sert pour dire si une prevision est exploitable.

Ce module n'importe pas torch : il est utilisable (et teste) sans les poids.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import numpy as np
from numpy.typing import NDArray

CANDLE_MS = 60_000

CutoffKind = Literal["documented", "upper_bound", "unknown", "walk_forward"]
ModelKind = Literal["forecast", "sentiment"]


@dataclass(frozen=True)
class TrainingCutoff:
    """Fin des donnees d'entrainement, en UTC, borne exclusive : le modele n'a vu aucune donnee
    posterieure a cet instant.

    kind :
      - documented : date ecrite par les auteurs (article, carte du modele) ;
      - upper_bound : aucune date publiee, on prend la publication des poids, qui borne
        forcement les donnees d'entrainement par le haut ;
      - unknown : rien de fiable, at vaut None et le modele est limite a l'etage 2 ;
      - walk_forward : modele entraine sur nos donnees en fenetres glissantes (LightGBM, lot
        10.8) ; la fin d'entrainement est propre a chaque prevision (son asof), at vaut None
        dans le registre et la table arena_models garde celle du dernier entrainement.
    """

    at: datetime | None
    source: str
    kind: CutoffKind

    @property
    def ms(self) -> int | None:
        return None if self.at is None else int(self.at.timestamp() * 1000)

    @classmethod
    def unknown(cls, source: str = "inconnue") -> TrainingCutoff:
        return cls(at=None, source=source, kind="unknown")


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


@dataclass(frozen=True)
class CandleWindow:
    """Fenetre de bougies 1 minute triees (ts = ouverture, ms)."""

    ts: NDArray[np.int64]
    open: NDArray[np.float64]
    high: NDArray[np.float64]
    low: NDArray[np.float64]
    close: NDArray[np.float64]
    volume: NDArray[np.float64]

    def __len__(self) -> int:
        return int(self.ts.shape[0])

    @property
    def asof_ms(self) -> int:
        """Instant de decision : cloture de la derniere bougie."""
        return int(self.ts[-1]) + CANDLE_MS

    @property
    def last_close(self) -> float:
        return float(self.close[-1])

    def tail(self, n: int) -> CandleWindow:
        s = slice(max(0, len(self) - n), len(self))
        return CandleWindow(
            self.ts[s], self.open[s], self.high[s], self.low[s], self.close[s], self.volume[s]
        )


@dataclass(frozen=True)
class Forecast:
    """Prevision datee : rendement simple prevu entre la cloture de asof et asof + horizon."""

    model_key: str
    pair: str
    asof_ms: int
    horizon_min: int
    value: float

    @property
    def target_ms(self) -> int:
        return self.asof_ms + self.horizon_min * CANDLE_MS


def expected_return(predicted_close: float, last_close: float) -> float:
    """Rendement simple prevu ; nan si le prix de reference ou la prevision est inutilisable."""
    if not np.isfinite(predicted_close) or not np.isfinite(last_close) or last_close <= 0:
        return float("nan")
    return float(predicted_close / last_close - 1.0)


class ForecastModel(ABC):
    """Modele de prevision de rendement a partir de bougies."""

    key: str
    family: str
    version: str
    cutoff: TrainingCutoff
    context_len: int = 512
    batch_size: int = 32

    @abstractmethod
    def predict_returns(self, windows: Sequence[CandleWindow], horizon_min: int) -> list[float]:
        """Rendements prevus pour un lot de fenetres (meme ordre)."""

    def predict(self, pair: str, window: CandleWindow, horizon_min: int) -> Forecast:
        return self.predict_batch([(pair, window)], horizon_min)[0]

    def predict_batch(
        self, items: Sequence[tuple[str, CandleWindow]], horizon_min: int
    ) -> list[Forecast]:
        out: list[Forecast] = []
        for start in range(0, len(items), self.batch_size):
            chunk = items[start : start + self.batch_size]
            windows = [w.tail(self.context_len) for _, w in chunk]
            values = self.predict_returns(windows, horizon_min)
            out.extend(
                Forecast(self.key, pair, w.asof_ms, horizon_min, float(v))
                for (pair, w), v in zip(chunk, values, strict=True)
            )
        return out


class SentimentModel(ABC):
    """Modele de sentiment d'un texte : score entre -1 (baissier) et +1 (haussier)."""

    key: str
    family: str
    version: str
    cutoff: TrainingCutoff
    batch_size: int = 32

    @abstractmethod
    def score(self, texts: Sequence[str]) -> list[float]:
        """Scores dans [-1, 1], meme ordre que les textes."""
