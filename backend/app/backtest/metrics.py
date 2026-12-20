# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Metriques de performance a partir d'une courbe d'equity journaliere. Fonctions pures."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class PerfMetrics:
    total_return: float
    annualized_return: float
    sharpe: float
    max_drawdown: float
    days: int
    volatility: float


def daily_returns(equity: list[float]) -> list[float]:
    out: list[float] = []
    for prev, cur in zip(equity[:-1], equity[1:], strict=True):
        out.append(cur / prev - 1.0 if prev > 0 else 0.0)
    return out


def max_drawdown(equity: list[float]) -> float:
    peak = -math.inf
    worst = 0.0
    for v in equity:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, v / peak - 1.0)
    return worst


def sharpe(returns: list[float], periods_per_year: int = 365) -> float:
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    std = math.sqrt(var)
    if std == 0:
        return 0.0
    return mean / std * math.sqrt(periods_per_year)


def compute_metrics(equity: list[float]) -> PerfMetrics:
    if len(equity) < 2 or equity[0] <= 0:
        return PerfMetrics(0.0, 0.0, 0.0, 0.0, len(equity), 0.0)
    rets = daily_returns(equity)
    days = len(rets)
    total = equity[-1] / equity[0] - 1.0
    years = days / 365.0
    ann = (1.0 + total) ** (1.0 / years) - 1.0 if years > 0 and total > -1 else total
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / max(1, len(rets) - 1)) * math.sqrt(365)
    return PerfMetrics(
        total_return=total,
        annualized_return=ann,
        sharpe=sharpe(rets),
        max_drawdown=max_drawdown(equity),
        days=days,
        volatility=vol,
    )
