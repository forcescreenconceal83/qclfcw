# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regles d'entree et de sortie mecaniques du satellite (spec 5.1 etapes 4 et 5). Pures."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from pydantic import BaseModel, Field


class SatelliteParams(BaseModel):
    min_score: float = Field(70.0)
    pct_per_token: float = Field(0.02, description="Part du capital total par token")
    max_tokens: int = Field(5)
    stop_loss: float = Field(-0.40)
    take_profit: float = Field(1.00, description="+100 % declenche le TP partiel")
    take_profit_fraction: float = Field(0.50)
    trailing_stop: float = Field(0.30, description="Trailing 30 % sous le plus haut apres TP")
    max_hold_days: int = Field(60)
    approval_ttl_hours: int = Field(24)
    dex_fee: float = Field(0.003)
    max_slippage: float = Field(0.03)


@dataclass(frozen=True)
class CandidateView:
    score: float | None
    filters_passed: bool | None
    status: str
    approved: bool


@dataclass(frozen=True)
class SatPosition:
    entry_price: float
    qty: float
    opened_at: datetime
    high_water: float
    tp_done: bool
    filters_passed_now: bool | None = True


@dataclass(frozen=True)
class SatSignal:
    action: str  # exit | reduce
    reason: str  # stop_loss | take_profit | trailing_stop | filter_red | time_exit
    fraction: float
    metrics: dict[str, float] = field(default_factory=dict)


def entry_eligible(c: CandidateView, params: SatelliteParams) -> tuple[bool, str]:
    if c.filters_passed is not True:
        return False, "filters_red"
    if c.score is None or c.score < params.min_score:
        return False, "score_below_min"
    if not c.approved:
        return False, "approval_required"
    return True, "ok"


def position_size_usd(total_capital: float, params: SatelliteParams) -> float:
    return total_capital * params.pct_per_token


def slots_available(open_count: int, params: SatelliteParams) -> int:
    return max(0, params.max_tokens - open_count)


def exit_signal(
    pos: SatPosition, price: float, now: datetime, params: SatelliteParams
) -> SatSignal | None:
    ret = price / pos.entry_price - 1.0
    high = max(pos.high_water, price)
    if pos.filters_passed_now is False:
        return SatSignal("exit", "filter_red", 1.0, {"return": ret})
    if ret <= params.stop_loss:
        return SatSignal("exit", "stop_loss", 1.0, {"return": ret, "stop": params.stop_loss})
    if not pos.tp_done and ret >= params.take_profit:
        return SatSignal(
            "reduce",
            "take_profit",
            params.take_profit_fraction,
            {"return": ret, "target": params.take_profit},
        )
    if pos.tp_done:
        drawdown = price / high - 1.0
        if drawdown <= -params.trailing_stop:
            return SatSignal(
                "exit",
                "trailing_stop",
                1.0,
                {"return": ret, "high_water": high, "drawdown_from_high": drawdown},
            )
    if not pos.tp_done and now - pos.opened_at >= timedelta(days=params.max_hold_days):
        return SatSignal("exit", "time_exit", 1.0, {"return": ret, "days": params.max_hold_days})
    return None


def approval_expired(approval_expires_at: datetime | None, now: datetime) -> bool:
    return approval_expires_at is not None and now >= approval_expires_at


def dex_slippage(order_usd: float, liquidity_usd: float | None, cap: float) -> float:
    """Slippage DEX approximatif d'un AMM x*y=k : impact ~ taille / liquidite, borne a `cap`."""
    if not liquidity_usd or liquidity_usd <= 0:
        return cap
    return min(cap, order_usd / liquidity_usd)
