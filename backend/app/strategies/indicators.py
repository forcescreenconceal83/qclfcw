# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Indicateurs techniques purs (listes Python, aucune dependance). Pas de look-ahead."""

from __future__ import annotations

import math
from collections.abc import Sequence


def ema(values: Sequence[float], n: int) -> list[float | None]:
    """EMA de periode n, amorcee par la moyenne simple des n premieres valeurs."""
    out: list[float | None] = [None] * len(values)
    if n <= 0 or len(values) < n:
        return out
    alpha = 2.0 / (n + 1)
    current = sum(values[:n]) / n
    out[n - 1] = current
    for i in range(n, len(values)):
        current = current + alpha * (values[i] - current)
        out[i] = current
    return out


def donchian_state(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    entry_len: int,
    exit_len: int,
) -> list[int | None]:
    """Etat de tendance facon Donchian (reprise de TrendDonchian) a chaque bougie.

    +1 apres une cloture au-dessus du plus haut des `entry_len` bougies precedentes, -1 apres une
    cloture sous le plus bas des `exit_len` bougies precedentes, sinon l'etat precedent est
    conserve (0 tant qu'aucun evenement). None tant que l'historique est insuffisant.
    """
    start = max(entry_len, exit_len)
    out: list[int | None] = [None] * len(closes)
    current = 0
    for i in range(start, len(closes)):
        prior_high = max(highs[i - entry_len : i])
        prior_low = min(lows[i - exit_len : i])
        if closes[i] > prior_high:
            current = 1
        elif closes[i] < prior_low:
            current = -1
        out[i] = current
    return out


def rsi(closes: Sequence[float], n: int) -> list[float | None]:
    """RSI de periode n avec lissage de Wilder.

    Gains et pertes moyens amorces par la moyenne simple des n premieres variations (premiere
    valeur a l'index n), puis moyenne = (moyenne * (n - 1) + variation) / n. 100 si aucune perte,
    50 si le prix n'a pas bouge.
    """
    out: list[float | None] = [None] * len(closes)
    if n <= 0 or len(closes) <= n:
        return out
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gain = sum(max(c, 0.0) for c in changes[:n]) / n
    loss = sum(max(-c, 0.0) for c in changes[:n]) / n
    out[n] = _rsi_value(gain, loss)
    for i in range(n + 1, len(closes)):
        c = changes[i - 1]
        gain = (gain * (n - 1) + max(c, 0.0)) / n
        loss = (loss * (n - 1) + max(-c, 0.0)) / n
        out[i] = _rsi_value(gain, loss)
    return out


def _rsi_value(gain: float, loss: float) -> float:
    if loss == 0:
        return 50.0 if gain == 0 else 100.0
    return 100.0 - 100.0 / (1.0 + gain / loss)


def rate_of_change(closes: Sequence[float], n: int) -> list[float | None]:
    """Rendement sur n bougies : close[i] / close[i - n] - 1. None tant que l'historique manque."""
    out: list[float | None] = [None] * len(closes)
    if n <= 0:
        return out
    for i in range(n, len(closes)):
        prev = closes[i - n]
        out[i] = closes[i] / prev - 1.0 if prev > 0 else None
    return out


def realized_vol(
    closes: Sequence[float], window: int, periods_per_year: int = 365
) -> list[float | None]:
    """Volatilite realisee annualisee : ecart type (echantillon) des `window` derniers rendements
    simples, fois la racine du nombre de periodes par an. Premiere valeur a l'index `window`."""
    out: list[float | None] = [None] * len(closes)
    if window < 2:
        return out
    rets = [
        closes[i] / closes[i - 1] - 1.0 if closes[i - 1] > 0 else 0.0 for i in range(1, len(closes))
    ]
    for i in range(window, len(closes)):
        chunk = rets[i - window : i]
        mean = sum(chunk) / window
        var = sum((r - mean) ** 2 for r in chunk) / (window - 1)
        out[i] = math.sqrt(var) * math.sqrt(periods_per_year)
    return out
