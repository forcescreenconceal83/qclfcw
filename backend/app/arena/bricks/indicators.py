# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Indicateurs vectorises des briques techniques (numpy et pandas), purs et sans I/O.

Convention anti-fuite : la valeur d'indice i n'utilise que les bougies 0..i (le close de la bougie
i est connu a sa cloture, instant de la decision). NaN pendant la periode de chauffe, jamais
apres (sauf volume nul sur toute une fenetre pour le VWAP).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.arena.store import FloatArray


def _s(x: FloatArray) -> pd.Series:
    return pd.Series(np.asarray(x, dtype=np.float64), copy=False)


def _np(s: pd.Series) -> FloatArray:
    return np.array(s.to_numpy(dtype=np.float64), dtype=np.float64)


def sma(x: FloatArray, n: int) -> FloatArray:
    return _np(_s(x).rolling(n, min_periods=n).mean())


def ema(x: FloatArray, n: int) -> FloatArray:
    """EMA recursive (alpha = 2 / (n + 1)), definie a partir de l'indice n - 1."""
    return _np(_s(x).ewm(span=n, adjust=False, min_periods=n).mean())


def wilder(x: FloatArray, n: int) -> FloatArray:
    """Lissage de Wilder (alpha = 1 / n) ; les NaN de tete ne comptent pas dans la chauffe."""
    return _np(_s(x).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean())


def ma_cross(close: FloatArray, fast: int, slow: int, kind: str = "ema") -> FloatArray:
    """Moyenne rapide / moyenne lente - 1 : positif quand la rapide est au-dessus."""
    f = ema(close, fast) if kind == "ema" else sma(close, fast)
    s = ema(close, slow) if kind == "ema" else sma(close, slow)
    with np.errstate(divide="ignore", invalid="ignore"):
        return f / s - 1.0


def donchian_position(high: FloatArray, low: FloatArray, close: FloatArray, n: int) -> FloatArray:
    """Position du close dans le canal des n bougies precedentes (bougie courante exclue).

    0 sur le plus bas, 1 sur le plus haut ; > 1 cassure haute, < 0 cassure basse. Canal plat :
    0,5 dedans, 2 au-dessus, -1 en dessous.
    """
    hh = _np(_s(high).rolling(n, min_periods=n).max().shift(1))
    ll = _np(_s(low).rolling(n, min_periods=n).min().shift(1))
    width = hh - ll
    flat = np.where(close > hh, 2.0, np.where(close < ll, -1.0, 0.5))
    with np.errstate(divide="ignore", invalid="ignore"):
        pos = np.where(width > 0, (close - ll) / width, flat)
    pos[np.isnan(hh) | np.isnan(ll)] = np.nan
    return pos


def rsi(close: FloatArray, n: int) -> FloatArray:
    """RSI de Wilder : 100 sans perte, 0 sans gain, 50 si le prix ne bouge pas."""
    delta = np.diff(np.asarray(close, dtype=np.float64), prepend=np.nan)
    gain = wilder(np.where(np.isnan(delta), np.nan, np.maximum(delta, 0.0)), n)
    loss = wilder(np.where(np.isnan(delta), np.nan, np.maximum(-delta, 0.0)), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = 100.0 - 100.0 / (1.0 + gain / loss)
    eps = 1e-15
    out = np.where((loss <= eps) & (gain <= eps), 50.0, out)
    out = np.where((loss <= eps) & (gain > eps), 100.0, out)
    out[np.isnan(gain) | np.isnan(loss)] = np.nan
    return out


def bollinger_pctb(close: FloatArray, n: int, width: float) -> FloatArray:
    """%B : (close - bande basse) / (bande haute - bande basse), ecart-type de population."""
    s = _s(close)
    mid = _np(s.rolling(n, min_periods=n).mean())
    std = _np(s.rolling(n, min_periods=n).std(ddof=0))
    lower = mid - width * std
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(std > 1e-12 * np.abs(mid), (close - lower) / (2.0 * width * std), 0.5)
    out[np.isnan(mid)] = np.nan
    return out


def vwap_deviation(
    high: FloatArray, low: FloatArray, close: FloatArray, volume: FloatArray, n: int
) -> FloatArray:
    """close / VWAP glissant (prix typique (h + l + c) / 3 pondere par le volume) - 1."""
    typical = (high + low + close) / 3.0
    num = _np(_s(typical * volume).rolling(n, min_periods=n).sum())
    den = _np(_s(volume).rolling(n, min_periods=n).sum())
    with np.errstate(divide="ignore", invalid="ignore"):
        vwap = np.where(den > 0, num / den, np.nan)
        return close / vwap - 1.0


def volatility_std(close: FloatArray, n: int) -> FloatArray:
    """Ecart-type des n derniers rendements log (par bougie)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.diff(np.log(close), prepend=np.nan)
    return _np(_s(r).rolling(n, min_periods=n).std(ddof=1))


def atr_ratio(high: FloatArray, low: FloatArray, close: FloatArray, n: int) -> FloatArray:
    """ATR de Wilder sur n bougies, divise par le close."""
    prev = np.concatenate(([np.nan], close[:-1]))
    tr = np.maximum(high - low, np.maximum(np.abs(high - prev), np.abs(low - prev)))
    tr[0] = np.nan
    return wilder(tr, n) / close


def roc(close: FloatArray, n: int) -> FloatArray:
    """close / close d'il y a n bougies - 1."""
    out = np.full(close.shape[0], np.nan)
    if close.shape[0] > n:
        out[n:] = close[n:] / close[:-n] - 1.0
    return out
