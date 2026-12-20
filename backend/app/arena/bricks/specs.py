# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Vocabulaire fixe des briques du genome (ADR-031, P5) : chaque brique declare ses parametres
bornes et la plage de seuils qu'un predicat peut lui appliquer.

Chaque brique produit une serie reelle alignee sur les bougies minute d'une paire ; un predicat du
genome compare cette serie a un seuil (au-dessus, en dessous, croisement). Les bornes forment
l'espace de recherche de la population, de l'evolution et de l'AI-Engine.

Briques techniques (calculees depuis les bougies) :
- ma_cross : moyenne rapide / moyenne lente - 1 (croisement au seuil 0)
- donchian : position du close dans le canal des `period` bougies precedentes (> 1 : cassure haute)
- rsi : RSI de Wilder, 0 a 100
- bollinger : %B, (close - bande basse) / (bande haute - bande basse)
- vwap : close / VWAP glissant - 1
- volatility : ecart-type des rendements log ou ATR / close
- roc : rendement sur `period` bougies

Briques externes (series fournies en entree, alignees sans fuite du futur) :
- model_forecast : prevision de rendement d'un modele du zoo, cle "model_forecast:<model_id>"
- sentiment : sentiment date de l'actif, -1 a 1
- funding : taux de funding de l'actif
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# periodes en minutes (bougies) : de quelques minutes a deux jours
MAX_PERIOD = 2880


class _Brick(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MaCross(_Brick):
    """Moyenne rapide / moyenne lente - 1."""

    brick: Literal["ma_cross"] = "ma_cross"
    fast: Annotated[int, Field(ge=2, le=720)]
    slow: Annotated[int, Field(ge=5, le=MAX_PERIOD)]
    kind: Literal["sma", "ema"] = "ema"

    @model_validator(mode="after")
    def _fast_below_slow(self) -> MaCross:
        if self.fast >= self.slow:
            raise ValueError("la moyenne rapide doit etre plus courte que la lente (fast < slow)")
        return self


class Donchian(_Brick):
    """Position du close dans le canal [plus bas, plus haut] des `period` bougies precedentes."""

    brick: Literal["donchian"] = "donchian"
    period: Annotated[int, Field(ge=5, le=MAX_PERIOD)]


class Rsi(_Brick):
    brick: Literal["rsi"] = "rsi"
    period: Annotated[int, Field(ge=2, le=240)]


class Bollinger(_Brick):
    """%B de Bollinger : 0 sur la bande basse, 1 sur la bande haute."""

    brick: Literal["bollinger"] = "bollinger"
    period: Annotated[int, Field(ge=5, le=MAX_PERIOD)]
    width: Annotated[float, Field(ge=1.0, le=4.0)] = 2.0


class Vwap(_Brick):
    """Ecart du close au VWAP glissant sur `period` bougies."""

    brick: Literal["vwap"] = "vwap"
    period: Annotated[int, Field(ge=5, le=MAX_PERIOD)]


class Volatility(_Brick):
    """Volatilite par bougie : ecart-type des rendements log ou ATR normalise par le close."""

    brick: Literal["volatility"] = "volatility"
    period: Annotated[int, Field(ge=5, le=MAX_PERIOD)]
    method: Literal["std", "atr"] = "std"


class Roc(_Brick):
    """Momentum : close / close d'il y a `period` bougies - 1."""

    brick: Literal["roc"] = "roc"
    period: Annotated[int, Field(ge=1, le=MAX_PERIOD)]


class ModelForecast(_Brick):
    """Prevision de rendement d'un modele du zoo (lot 10.3), calculee ailleurs et stockee."""

    brick: Literal["model_forecast"] = "model_forecast"
    model_id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,47}$")]


class Sentiment(_Brick):
    brick: Literal["sentiment"] = "sentiment"


class Funding(_Brick):
    brick: Literal["funding"] = "funding"


BrickSpec = Annotated[
    MaCross
    | Donchian
    | Rsi
    | Bollinger
    | Vwap
    | Volatility
    | Roc
    | ModelForecast
    | Sentiment
    | Funding,
    Field(discriminator="brick"),
]

BrickName = Literal[
    "ma_cross",
    "donchian",
    "rsi",
    "bollinger",
    "vwap",
    "volatility",
    "roc",
    "model_forecast",
    "sentiment",
    "funding",
]

TECHNICAL_BRICKS: tuple[str, ...] = (
    "ma_cross",
    "donchian",
    "rsi",
    "bollinger",
    "vwap",
    "volatility",
    "roc",
)
EXTERNAL_BRICKS: tuple[str, ...] = ("model_forecast", "sentiment", "funding")

# plage de seuils admise par predicat, par brique (bornes incluses)
THRESHOLD_BOUNDS: dict[str, tuple[float, float]] = {
    "ma_cross": (-0.05, 0.05),
    "donchian": (-1.0, 2.0),
    "rsi": (0.0, 100.0),
    "bollinger": (-1.0, 2.0),
    "vwap": (-0.1, 0.1),
    "volatility": (0.0, 0.05),
    "roc": (-0.3, 0.3),
    "model_forecast": (-0.1, 0.1),
    "sentiment": (-1.0, 1.0),
    "funding": (-0.005, 0.005),
}

# plage de seuils "typique" utilisee pour tirer la population de depart (sous-ensemble de la
# plage admise, la ou les regles usuelles placent leurs seuils)
TYPICAL_THRESHOLDS: dict[str, tuple[float, float]] = {
    "ma_cross": (-0.003, 0.003),
    "donchian": (0.0, 1.0),
    "rsi": (15.0, 85.0),
    "bollinger": (-0.2, 1.2),
    "vwap": (-0.01, 0.01),
    "volatility": (0.0002, 0.003),
    "roc": (-0.02, 0.02),
    "model_forecast": (-0.005, 0.005),
    "sentiment": (-0.5, 0.5),
    "funding": (-0.0003, 0.0003),
}

AnyBrick = (
    MaCross
    | Donchian
    | Rsi
    | Bollinger
    | Vwap
    | Volatility
    | Roc
    | ModelForecast
    | Sentiment
    | Funding
)


def brick_key(spec: AnyBrick) -> str:
    """Cle canonique lisible : rsi(period=14), ma_cross(fast=20,kind=ema,slow=100),
    model_forecast:kronos-mini."""
    if isinstance(spec, ModelForecast):
        return f"model_forecast:{spec.model_id}"
    params = spec.model_dump(exclude={"brick"})
    if not params:
        return spec.brick
    inner = ",".join(f"{k}={params[k]}" for k in sorted(params))
    return f"{spec.brick}({inner})"


def warmup_bars(spec: AnyBrick) -> int:
    """Nombre de bougies avant la premiere valeur definie (0 pour les briques externes)."""
    if isinstance(spec, MaCross):
        return spec.slow - 1
    if isinstance(spec, Donchian | Rsi | Roc):
        return spec.period
    if isinstance(spec, Volatility):
        return spec.period
    if isinstance(spec, Bollinger | Vwap):
        return spec.period - 1
    return 0
