# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Famille LightGBM de l'arene (ADR-031, P2 ; lot 10.8) : un modele par paire, entraine sur nos
bougies minute, methode de FreqAI et variables inspirees d'intelligent-trading-bot.

Prevision : rendement simple entre la cloture a l'instant de decision t et t + h minutes
(h = 15 par defaut), comme les modeles pre-entraines du zoo. Elle est stockee dans `SignalStore`
sous le modele `lgbm` et lue par la brique `model_forecast:lgbm`.

Variables (connues a la cloture de la bougie de decision, calculees sur les seules bougies
passees, `build_features`) :
- rendements sur 1, 5, 15, 60, 240 et 1 440 minutes ;
- volatilites (ecart-type des rendements log) sur 15, 60, 240 et 1 440 minutes, amplitude
  moyenne (haut - bas) / cloture sur 15 minutes ;
- distances de la cloture aux moyennes sur 15, 60, 240 et 1 440 minutes ;
- volumes relatifs : volume moyen sur 1, 15, 60 et 240 minutes rapporte au volume moyen sur
  1 440 minutes ;
- position de la cloture dans le canal haut-bas sur 60 et 1 440 minutes ;
- series externes disponibles (previsions d'autres modeles du zoo, sentiment), alignees sans
  fuite par l'appelant.

Validation sans fuite (`training_rows`, `walk_forward_pair`) : pour chaque fold du juge, un
modele est entraine sur la **fenetre de selection seulement**. L'etiquette d'une ligne de
decision t lit la cloture a t + h : une ligne n'entre dans l'entrainement que si t + h ne
depasse pas la fin de la fenetre, donc les dernieres lignes de la fenetre sont retirees. Le
modele du fold k prevoit la fenetre de test du fold k (qui commence a la fin de sa fenetre de
selection) ; le modele du dernier fold prevoit aussi le coffre-fort. Aucun modele ne voit une
bougie de test ou du coffre-fort. Chaque prevision porte en `asof` la fin d'entrainement du
modele qui l'a produite : la regle anti-triche (`arena/externals.py`) exige ts > asof. La
fenetre de selection du premier fold n'a pas de prevision (aucun modele anterieur).

Lignes d'entrainement : une decision toutes les `train_step_min` minutes (5) ; previsions sur
la grille de 15 minutes des autres modeles du zoo. Parametres deterministes (graine fixe,
`deterministic`, un nombre de threads fixe) : memes donnees, meme modele.
"""

from __future__ import annotations

import gc
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from app.arena.bricks.external import Externals, align_asof
from app.arena.judge import Span, WindowPlan
from app.arena.market import MarketWindow, PairBars
from app.arena.signals import SignalSeries, SignalStore, decision_times
from app.arena.store import STEP_MS, FloatArray, IntArray
from app.core.logging import get_logger

log = get_logger(__name__)

MODEL_KEY = "lgbm"
FEATURES_VERSION = "f1"
HORIZON_MIN = 15
TRAIN_STEP_MIN = 5
PREDICT_STEP_MIN = 15

RETURN_LAGS = (1, 5, 15, 60, 240, 1440)
VOL_WINDOWS = (15, 60, 240, 1440)
MA_WINDOWS = (15, 60, 240, 1440)
VOLUME_WINDOWS = (1, 15, 60, 240)
VOLUME_BASE = 1440
RANGE_WINDOWS = (60, 1440)
WARMUP_BARS = 1440


@dataclass(frozen=True)
class LgbmParams:
    horizon_min: int = HORIZON_MIN
    train_step_min: int = TRAIN_STEP_MIN
    predict_step_min: int = PREDICT_STEP_MIN
    num_boost_round: int = 150
    learning_rate: float = 0.05
    num_leaves: int = 15
    min_data_in_leaf: int = 200
    feature_fraction: float = 0.8
    bagging_fraction: float = 0.8
    lambda_l2: float = 1.0
    num_threads: int = 4
    seed: int = 7
    min_rows: int = 500  # en dessous, pas de modele pour ce fold

    def booster_params(self) -> dict[str, Any]:
        return {
            "objective": "huber",
            "alpha": 0.01,
            "learning_rate": self.learning_rate,
            "num_leaves": self.num_leaves,
            "min_data_in_leaf": self.min_data_in_leaf,
            "feature_fraction": self.feature_fraction,
            "bagging_fraction": self.bagging_fraction,
            "bagging_freq": 1,
            "lambda_l2": self.lambda_l2,
            "num_threads": self.num_threads,
            "seed": self.seed,
            "deterministic": True,
            "force_row_wise": True,
            "verbosity": -1,
        }


# --- variables ----------------------------------------------------------------------------------


def feature_names(extra: Sequence[str] = ()) -> list[str]:
    names = [f"ret_{k}" for k in RETURN_LAGS]
    names += [f"vol_{k}" for k in VOL_WINDOWS] + ["hl_15"]
    names += [f"dist_ma_{k}" for k in MA_WINDOWS]
    names += [f"volume_rel_{k}" for k in VOLUME_WINDOWS]
    names += [f"range_pos_{k}" for k in RANGE_WINDOWS]
    return names + [f"ext_{e}" for e in extra]


def _rolling_mean(x: FloatArray, k: int) -> FloatArray:
    """Moyenne des k dernieres valeurs (incluse) ; NaN avant k valeurs."""
    n = x.shape[0]
    out = np.full(n, np.nan)
    if k <= n:
        c = np.concatenate(([0.0], np.cumsum(x)))
        out[k - 1 :] = (c[k:] - c[:-k]) / k
    return out


def _rolling_std(x: FloatArray, k: int) -> FloatArray:
    m = _rolling_mean(x, k)
    m2 = _rolling_mean(x * x, k)
    return np.asarray(np.sqrt(np.maximum(m2 - m * m, 0.0) * k / max(k - 1, 1)), dtype=np.float64)


def _rolling_extreme(x: FloatArray, k: int, high: bool) -> FloatArray:
    import pandas as pd

    r = pd.Series(x).rolling(k, min_periods=k)
    out = r.max() if high else r.min()
    return np.asarray(out.to_numpy(dtype=np.float64), dtype=np.float64)


def _lagged_ratio(close: FloatArray, k: int) -> FloatArray:
    out = np.full(close.shape[0], np.nan)
    if k < close.shape[0]:
        out[k:] = close[k:] / close[:-k] - 1.0
    return out


def build_features(
    bars: PairBars, extra: Mapping[str, FloatArray] | None = None
) -> NDArray[np.float32]:
    """Matrice (bougies x variables) : la ligne i ne lit que les bougies 0..i (decision a la
    cloture de la bougie i). `extra` : series deja alignees sur les bougies, sans fuite."""
    close = np.asarray(bars.close, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        logret = np.concatenate(([np.nan], np.diff(np.log(close))))
        lr0 = np.nan_to_num(logret, nan=0.0)
        cols: list[FloatArray] = [_lagged_ratio(close, k) for k in RETURN_LAGS]
        for k in VOL_WINDOWS:
            v = _rolling_std(lr0, k)
            v[:k] = np.nan
            cols.append(v)
        cols.append(_rolling_mean((bars.high - bars.low) / close, 15))
        cols += [close / _rolling_mean(close, k) - 1.0 for k in MA_WINDOWS]
        base = _rolling_mean(np.asarray(bars.volume, dtype=np.float64), VOLUME_BASE)
        vol = np.asarray(bars.volume, dtype=np.float64)
        cols += [_rolling_mean(vol, k) / base for k in VOLUME_WINDOWS]
        for k in RANGE_WINDOWS:
            hi = _rolling_extreme(np.asarray(bars.high, dtype=np.float64), k, True)
            lo = _rolling_extreme(np.asarray(bars.low, dtype=np.float64), k, False)
            width = hi - lo
            flat = np.where(np.isnan(width), np.nan, 0.5)  # canal plat : milieu
            cols.append(np.where(width > 0, (close - lo) / np.where(width > 0, width, 1.0), flat))
    for key in sorted(extra or {}):
        cols.append(np.asarray((extra or {})[key], dtype=np.float64))
    x = np.column_stack(cols).astype(np.float32)
    x[~np.isfinite(x)] = np.nan
    return np.asarray(x, dtype=np.float32)


def decision_index(ts: IntArray, times: IntArray) -> IntArray:
    """Indice de la bougie cloturee a chaque instant t (ouverte a t - 1 min), -1 si absente."""
    if ts.shape[0] == 0:
        return np.full(times.shape, -1, dtype=np.int64)
    i = np.searchsorted(ts, times - STEP_MS, side="left")
    ok = i < ts.shape[0]
    safe = np.minimum(i, ts.shape[0] - 1)
    ok &= ts[safe] == times - STEP_MS
    return np.where(ok, i, -1).astype(np.int64)


def forward_returns(ts: IntArray, close: FloatArray, horizon_min: int) -> FloatArray:
    """Etiquette de la decision a la cloture de la bougie i : close[j] / close[i] - 1, ou j est
    la bougie cloturee h minutes plus tard (NaN si elle manque)."""
    n = ts.shape[0]
    j = decision_index(ts, ts + STEP_MS + horizon_min * STEP_MS)
    out = np.full(n, np.nan)
    ok = j >= 0
    out[ok] = close[j[ok]] / close[ok] - 1.0
    return out


@dataclass(frozen=True)
class TrainingSet:
    x: NDArray[np.float32]
    y: FloatArray
    decision_ts: IntArray  # instant de decision de chaque ligne
    label_ts: IntArray  # instant de la cloture lue par l'etiquette

    def __len__(self) -> int:
        return int(self.y.shape[0])


def training_rows(
    ts: IntArray,
    close: FloatArray,
    features: NDArray[np.float32],
    span: Span,
    horizon_min: int = HORIZON_MIN,
    step_min: int = TRAIN_STEP_MIN,
) -> TrainingSet:
    """Lignes d'entrainement de la fenetre `span` : decisions t de la grille `step_min` dans
    [debut, fin), etiquette lue a t + h <= fin (les dernieres lignes sont retirees), bougie de
    decision presente, echauffement des variables passe, etiquette finie."""
    h_ms = horizon_min * STEP_MS
    times = decision_times(span.start_ms, span.end_ms - h_ms + 1, step_min * STEP_MS)
    idx = decision_index(ts, times)
    ok = (idx >= WARMUP_BARS) & (times + h_ms <= span.end_ms)
    times, idx = times[ok], idx[ok]
    y_all = forward_returns(ts, close, horizon_min)
    y = y_all[idx]
    good = np.isfinite(y)
    times, idx, y = times[good], idx[good], y[good]
    return TrainingSet(features[idx], y, times, times + h_ms)


# --- validation glissante -----------------------------------------------------------------------


@dataclass(frozen=True)
class FoldJob:
    """Un modele : entraine sur `train`, prevoit les instants de `predict`."""

    index: int
    train: Span
    predict: tuple[Span, ...]


def fold_jobs(plan: WindowPlan) -> list[FoldJob]:
    """Un modele par fold : fenetre de selection -> fenetre de test ; le dernier prevoit aussi
    le coffre-fort."""
    jobs: list[FoldJob] = []
    for k, fold in enumerate(plan.folds):
        spans = [fold.test]
        if k == len(plan.folds) - 1 and plan.vault is not None:
            spans.append(plan.vault)
        jobs.append(FoldJob(k, fold.selection, tuple(spans)))
    return jobs


def train_booster(data: TrainingSet, params: LgbmParams, names: Sequence[str]) -> Any:
    """Entraine un modele LightGBM (importe a la premiere utilisation)."""
    import lightgbm as lgb

    ds = lgb.Dataset(
        data.x, label=data.y, feature_name=list(names), free_raw_data=True,
        params={"verbosity": -1},
    )  # fmt: skip
    return lgb.train(params.booster_params(), ds, num_boost_round=params.num_boost_round)


@dataclass
class PairRun:
    pair: str
    models: int = 0
    rows: int = 0
    points: int = 0
    seconds: float = 0.0
    last_train_end: int | None = None
    importance: dict[str, float] = field(default_factory=dict)


def walk_forward_pair(
    pair: str,
    ts: IntArray,
    bars: PairBars,
    plan: WindowPlan,
    params: LgbmParams | None = None,
    extra: Mapping[str, FloatArray] | None = None,
    trainer: Any = None,
) -> tuple[SignalSeries, PairRun]:
    """Previsions sans fuite d'une paire sur les fenetres de test et le coffre-fort (voir
    l'en-tete). `ts`, `bars` : bougies de toute la periode ; `extra` : series externes alignees
    sur `ts`. `trainer(data, params, names)` remplace l'entrainement (tests). Renvoie la serie
    (ts = instant de decision, value, asof = fin d'entrainement du modele) et un compte rendu."""
    p = params or LgbmParams()
    train = trainer or train_booster
    names = feature_names(sorted(extra or {}))
    x = build_features(bars, extra)
    close = np.asarray(bars.close, dtype=np.float64)
    run = PairRun(pair)
    parts: list[SignalSeries] = []
    t0 = time.perf_counter()
    gain = np.zeros(len(names))
    for job in fold_jobs(plan):
        data = training_rows(ts, close, x, job.train, p.horizon_min, p.train_step_min)
        if len(data) < p.min_rows:
            continue
        model = train(data, p, names)
        run.models += 1
        run.rows += len(data)
        run.last_train_end = job.train.end_ms
        if hasattr(model, "feature_importance"):
            gain += np.asarray(model.feature_importance(importance_type="gain"), dtype=np.float64)
        for span in job.predict:
            times = decision_times(span.start_ms, span.end_ms, p.predict_step_min * STEP_MS)
            idx = decision_index(ts, times)
            ok = (idx >= WARMUP_BARS) & (times > job.train.end_ms)
            times, idx = times[ok], idx[ok]
            if not times.shape[0]:
                continue
            pred = np.asarray(model.predict(x[idx]), dtype=np.float64)
            parts.append(
                SignalSeries(
                    times.astype(np.int64),
                    pred,
                    np.full(times.shape, job.train.end_ms, dtype=np.int64),
                )
            )
    run.seconds = time.perf_counter() - t0
    series = SignalSeries.concat(parts)
    if len(series):
        order = np.argsort(series.ts, kind="stable")
        series = series.take(order.astype(np.int64))
    run.points = len(series)
    total = float(gain.sum())
    if total > 0:
        run.importance = {n: round(float(g / total), 4) for n, g in zip(names, gain, strict=True)}
    return series, run


# --- reentrainement nocturne --------------------------------------------------------------------


def external_features(
    ts: IntArray, pair: str, externals: Externals | None
) -> dict[str, FloatArray]:
    """Series externes de la paire alignees sans fuite sur les bougies (previsions des autres
    modeles du zoo, sentiment, funding). Les previsions de LightGBM lui-meme sont exclues."""
    if externals is None:
        return {}
    out: dict[str, FloatArray] = {}
    for (model, p), series in sorted(externals.forecasts.items()):
        if p == pair and model != MODEL_KEY:
            out[f"forecast_{model}"] = align_asof(ts, series)
    if pair in externals.sentiment:
        out["sentiment"] = align_asof(ts, externals.sentiment[pair])
    if pair in externals.funding:
        out["funding"] = align_asof(ts, externals.funding[pair])
    return {k: v for k, v in out.items() if np.isfinite(v).any()}


@dataclass
class LgbmReport:
    runs: list[PairRun] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def last_train_end(self) -> int | None:
        ends = [r.last_train_end for r in self.runs if r.last_train_end is not None]
        return max(ends) if ends else None

    def summary(self) -> dict[str, Any]:
        top: dict[str, float] = {}
        for r in self.runs:
            for k, v in r.importance.items():
                top[k] = top.get(k, 0.0) + v / max(1, len(self.runs))
        return {
            "pairs": sum(1 for r in self.runs if r.points),
            "models": sum(r.models for r in self.runs),
            "rows": sum(r.rows for r in self.runs),
            "points": sum(r.points for r in self.runs),
            "seconds": round(self.seconds, 2),
            "seconds_per_pair": {r.pair: round(r.seconds, 2) for r in self.runs},
            "last_train_end_ms": self.last_train_end,
            "importance_top": dict(sorted(top.items(), key=lambda kv: -kv[1])[:8]),
        }


def model_version(params: LgbmParams) -> str:
    return f"lightgbm/{FEATURES_VERSION}-h{params.horizon_min}"


def train_and_store(
    market: MarketWindow,
    plan: WindowPlan,
    signals: SignalStore,
    externals: Externals | None = None,
    params: LgbmParams | None = None,
) -> LgbmReport:
    """Reentrainement nocturne : pour chaque paire, un modele par fold (`walk_forward_pair`),
    puis la serie de la paire remplace celle de la nuit precedente dans `SignalStore` (modele
    `lgbm`). Les folds changent chaque nuit (fenetre glissante) : on ne garde jamais les
    previsions d'un decoupage anterieur."""
    p = params or LgbmParams()
    report = LgbmReport()
    t0 = time.perf_counter()
    for pair in market.pairs:
        extra = external_features(market.ts, pair, externals)
        series, run = walk_forward_pair(pair, market.ts, market.bars[pair], plan, p, extra)
        signals.replace(MODEL_KEY, pair, series, p.horizon_min, model_version(p))
        report.runs.append(run)
        log.info(
            "arena_lgbm_pair", pair=pair, models=run.models, rows=run.rows, points=run.points,
            seconds=round(run.seconds, 2), extra=sorted(extra),
        )  # fmt: skip
        gc.collect()
    report.seconds = time.perf_counter() - t0
    return report
