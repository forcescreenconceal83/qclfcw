# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Series externes de l'arene pour le run nocturne (lot 10.8) : previsions du zoo, sentiment
CryptoBERT et funding Bybit, mises sous la forme `Externals` que lisent les briques
`model_forecast:<m>`, `sentiment` et `funding` (`bricks/external.py`).

Regles (ADR-031) :
- **anti-triche** : un point de prevision n'est garde que si son instant de decision `ts` est
  strictement posterieur a la fin d'entrainement du modele (`models/cutoff.py`). Pour un modele
  entraine en fenetres glissantes sur nos donnees (LightGBM, `walk_forward`), la fin
  d'entrainement est propre a chaque point : c'est son `asof` (fin de la fenetre d'entrainement
  du modele qui l'a produit), et le point n'est garde que si `ts > asof` ;
- **sans fuite** : l'alignement sur les bougies se fait "as of" (`align_asof`). Une prevision
  est utilisable a son instant de decision `ts` : elle ne lit que des bougies cloturees a `ts`
  (`signals.window_starts`). L'`asof` historique d'un modele pre-entraine (instant du recalcul,
  tres posterieur) ne sert pas au rejeu de l'etage 1 ;
- **sentiment** : moyenne des scores CryptoBERT des articles connus dans les 24 dernieres heures,
  sur une grille de 15 minutes. Un article est connu une heure apres sa publication (releve
  horaire des news, `sentiment.py`) ; NaN sans article dans la fenetre ;
- **funding** : dernier taux de funding Bybit regle (perpetuel `<ACTIF>/USDT:USDT`), utilisable a
  l'instant du reglement ; trop ancien (plus de deux intervalles), il devient NaN. La table
  `funding_rates` est lue en lecture seule.

Une source n'est declaree disponible sur une paire que si elle a assez de points sur la periode
(`min_points`) ; seules ces paires servent aux graines a briques externes et au controle de
l'AI-Engine.

Les constructeurs de series sont purs ; `load_catalog` (fichiers numpy) et `read_funding`
(SQLite) font les lectures.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.arena.bricks.external import Externals, ExternalSeries
from app.arena.bricks.specs import Funding, ModelForecast, Sentiment
from app.arena.genome import AnyGenome, RuleGenome, bricks_of
from app.arena.sentiment import SentimentSeries, read_sentiment, window_mean
from app.arena.signals import SignalSeries, SignalStore, decision_times
from app.arena.store import FloatArray, IntArray

MINUTE_MS = 60_000
HOUR_MS = 60 * MINUTE_MS
DAY_MS = 24 * HOUR_MS

SENTIMENT_MODEL = "cryptobert"  # la brique sentiment ecoute ce modele du zoo
SENTIMENT_STEP_MS = 15 * MINUTE_MS
SENTIMENT_WINDOW_MS = DAY_MS
NEWS_LAG_MS = HOUR_MS  # releve horaire des news
FUNDING_EXCHANGE = "bybit"


@dataclass(frozen=True)
class ForecastSource:
    """Modele de prevision actif : cle et fin d'entrainement (ms, None si inconnue)."""

    key: str
    cutoff_ms: int | None
    walk_forward: bool = False  # fin d'entrainement par point = asof (LightGBM)


# --- constructeurs purs -------------------------------------------------------------------------


def _median_step(ts: IntArray, default: int) -> int:
    if ts.shape[0] < 2:
        return default
    return max(1, int(np.median(np.diff(ts))))


def exploitable_points(sig: SignalSeries, source: ForecastSource) -> SignalSeries:
    """Points posterieurs a la fin d'entrainement (regle anti-triche), valeurs finies."""
    if source.walk_forward:
        keep = sig.ts > sig.asof
    elif source.cutoff_ms is None:
        return SignalSeries.empty()
    else:
        keep = sig.ts > source.cutoff_ms
    keep &= np.isfinite(sig.value)
    return sig.take(keep)


def forecast_external(sig: SignalSeries, source: ForecastSource) -> ExternalSeries | None:
    """Prevision utilisable a son instant de decision, perimee apres deux pas de la grille."""
    ok = exploitable_points(sig, source)
    if not len(ok):
        return None
    step = _median_step(ok.ts, 15 * MINUTE_MS)
    return ExternalSeries(
        available_ts=ok.ts.astype(np.int64),
        values=ok.value.astype(np.float64),
        max_age_ms=2 * step,
    )


def sentiment_external(
    series: SentimentSeries,
    start_ms: int,
    end_ms: int,
    cutoff_ms: int | None,
    step_ms: int = SENTIMENT_STEP_MS,
    window_ms: int = SENTIMENT_WINDOW_MS,
    lag_ms: int = NEWS_LAG_MS,
) -> ExternalSeries | None:
    """Moyenne glissante des scores des articles connus (publication + `lag_ms`) dans
    ]t - window, t], sur la grille `step_ms` de [start_ms, end_ms)."""
    if cutoff_ms is None or not len(series):
        return None
    keep = (series.ts > cutoff_ms) & np.isfinite(series.value)
    known = SentimentSeries(
        series.ts[keep] + lag_ms, series.value[keep], series.news_id[keep], series.asof[keep]
    )
    if not len(known):
        return None
    grid = decision_times(start_ms, end_ms, step_ms)
    if not grid.shape[0]:
        return None
    mean, _ = window_mean(known, grid, window_ms)
    return ExternalSeries(available_ts=grid, values=mean, max_age_ms=2 * step_ms)


def funding_external(ts: IntArray, rates: FloatArray) -> ExternalSeries | None:
    """Dernier taux regle, perime apres deux intervalles de funding."""
    keep = np.isfinite(rates)
    t = np.asarray(ts, dtype=np.int64)[keep]
    if not t.shape[0]:
        return None
    order = np.argsort(t, kind="stable")
    t = t[order]
    step = _median_step(t, 8 * HOUR_MS)
    return ExternalSeries(
        available_ts=t,
        values=np.asarray(rates, dtype=np.float64)[keep][order],
        max_age_ms=2 * step,
    )


def _points_in(series: ExternalSeries, start_ms: int, end_ms: int) -> int:
    eff = series.effective_ts()
    ok = (eff >= start_ms) & (eff < end_ms) & np.isfinite(series.values)
    return int(ok.sum())


# --- catalogue ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ExternalSource:
    """Source externe utilisable par les nouveaux genomes : brique, modele, paires couvertes."""

    brick: str  # model_forecast | sentiment | funding
    model_id: str | None
    pairs: tuple[str, ...]


@dataclass(frozen=True)
class ExternalCatalog:
    """Series externes de la nuit et paires ou chaque source est disponible."""

    externals: Externals = field(default_factory=Externals)
    forecast_pairs: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    sentiment_pairs: tuple[str, ...] = ()
    funding_pairs: tuple[str, ...] = ()

    @classmethod
    def empty(cls) -> ExternalCatalog:
        return cls()

    def sources(self) -> list[ExternalSource]:
        out = [
            ExternalSource("model_forecast", m, pairs)
            for m, pairs in sorted(self.forecast_pairs.items())
            if pairs
        ]
        if self.sentiment_pairs:
            out.append(ExternalSource("sentiment", None, self.sentiment_pairs))
        if self.funding_pairs:
            out.append(ExternalSource("funding", None, self.funding_pairs))
        return out

    def pairs_for(self, brick: str, model_id: str | None = None) -> set[str]:
        if brick == "model_forecast":
            return set(self.forecast_pairs.get(model_id or "", ()))
        if brick == "sentiment":
            return set(self.sentiment_pairs)
        if brick == "funding":
            return set(self.funding_pairs)
        return set()

    def problems(self, genome: AnyGenome) -> list[str]:
        """Briques externes d'un genome sans serie sur l'une de ses paires (vide si aucune)."""
        if not isinstance(genome, RuleGenome):
            return []
        out: list[str] = []
        pairs = set(genome.pairs)
        for b in bricks_of(genome):
            if isinstance(b, ModelForecast):
                missing = pairs - self.pairs_for("model_forecast", b.model_id)
                label = f"model_forecast:{b.model_id}"
            elif isinstance(b, Sentiment | Funding):
                missing = pairs - self.pairs_for(b.brick)
                label = b.brick
            else:
                continue
            if missing:
                out.append(f"{label} : pas de serie pour {', '.join(sorted(missing))}")
        return list(dict.fromkeys(out))

    def supports(self, genome: AnyGenome) -> bool:
        return not self.problems(genome)

    def summary(self) -> dict[str, Any]:
        """Disponibilite des series (resume de la generation, controle de l'AI-Engine)."""
        return {
            "forecasts": {m: list(p) for m, p in sorted(self.forecast_pairs.items()) if p},
            "sentiment": list(self.sentiment_pairs),
            "funding": list(self.funding_pairs),
        }


def catalog_from_summary(data: Mapping[str, Any] | None) -> ExternalCatalog | None:
    """Catalogue sans series, reconstruit depuis `summary()` (controle des genomes proposes).
    None si la generation n'a pas enregistre de series externes (avant le lot 10.8)."""
    if not isinstance(data, Mapping):
        return None
    fc = data.get("forecasts") or {}
    return ExternalCatalog(
        forecast_pairs={str(m): tuple(p) for m, p in fc.items()} if isinstance(fc, dict) else {},
        sentiment_pairs=tuple(data.get("sentiment") or ()),
        funding_pairs=tuple(data.get("funding") or ()),
    )


def asset_of(pair: str) -> str:
    return pair.split("/")[0]


def load_catalog(
    signals: SignalStore,
    pairs: Sequence[str],
    start_ms: int,
    end_ms: int,
    forecasts: Iterable[ForecastSource] = (),
    sentiment_cutoff_ms: int | None = None,
    sentiment: bool = False,
    funding: Mapping[str, tuple[IntArray, FloatArray]] | None = None,
    min_points: int = 200,
    min_funding_points: int = 30,
    warmup_ms: int = 3 * DAY_MS,
) -> ExternalCatalog:
    """I/O : lit previsions et sentiment stockes sur [start_ms - warmup, end_ms) et assemble les
    series de la nuit. `funding` : taux deja lus (`read_funding`)."""
    lo = start_ms - warmup_ms
    fc: dict[tuple[str, str], ExternalSeries] = {}
    fc_pairs: dict[str, tuple[str, ...]] = {}
    for src in forecasts:
        covered: list[str] = []
        for pair in pairs:
            s = forecast_external(signals.read(src.key, pair, lo, end_ms), src)
            if s is None:
                continue
            fc[(src.key, pair)] = s
            if _points_in(s, start_ms, end_ms) >= min_points:
                covered.append(pair)
        fc_pairs[src.key] = tuple(covered)
    sent: dict[str, ExternalSeries] = {}
    sent_pairs: list[str] = []
    if sentiment and sentiment_cutoff_ms is not None:
        for pair in pairs:
            s = sentiment_external(
                read_sentiment(signals, asset_of(pair)), lo, end_ms, sentiment_cutoff_ms
            )
            if s is None:
                continue
            sent[pair] = s
            if _points_in(s, start_ms, end_ms) >= min_points:
                sent_pairs.append(pair)
    fund: dict[str, ExternalSeries] = {}
    fund_pairs: list[str] = []
    for pair, (ts, rates) in (funding or {}).items():
        s = funding_external(ts, rates)
        if s is None:
            continue
        fund[pair] = s
        if _points_in(s, start_ms, end_ms) >= min_funding_points:
            fund_pairs.append(pair)
    return ExternalCatalog(
        externals=Externals(forecasts=fc, sentiment=sent, funding=fund),
        forecast_pairs=fc_pairs,
        sentiment_pairs=tuple(sent_pairs),
        funding_pairs=tuple(fund_pairs),
    )


def _ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


def perp_symbol(pair: str) -> str:
    """BTC/USDT -> BTC/USDT:USDT (perpetuel lineaire de Bybit)."""
    base, quote = pair.split("/")
    return f"{base}/{quote}:{quote}"


def read_funding(
    session: Session,
    pairs: Sequence[str],
    start_ms: int,
    end_ms: int,
    exchange: str = FUNDING_EXCHANGE,
    warmup_ms: int = 3 * DAY_MS,
) -> dict[str, tuple[IntArray, FloatArray]]:
    """I/O, lecture seule : taux de funding regles dans [start - warmup, end), par paire spot."""
    from app.models import FundingRate

    lo = datetime.fromtimestamp((start_ms - warmup_ms) / 1000, UTC)
    hi = datetime.fromtimestamp(end_ms / 1000, UTC)
    out: dict[str, tuple[IntArray, FloatArray]] = {}
    for pair in pairs:
        rows = session.execute(
            select(FundingRate.ts, FundingRate.rate)
            .where(
                FundingRate.exchange == exchange,
                FundingRate.pair == perp_symbol(pair),
                FundingRate.ts >= lo,
                FundingRate.ts < hi,
            )
            .order_by(FundingRate.ts)
        ).all()
        if rows:
            out[pair] = (
                np.array([_ms(t) for t, _ in rows], dtype=np.int64),
                np.array([float(r) for _, r in rows], dtype=np.float64),
            )
    return out
