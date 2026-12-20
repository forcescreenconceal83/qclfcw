# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Seuils de risk global (lus depuis strategy_params, engine='risk') et verifications pures.

Ne pas modifier les valeurs par defaut sans une entree dans docs/decisions.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session


class RiskLimits(BaseModel):
    daily_drawdown_max: float = Field(0.05, description="Drawdown journalier global -> kill switch")
    liq_distance_min: float = Field(0.20, description="Distance de liquidation core -> reduction")
    liq_reduce_fraction: float = Field(0.5, description="Fraction de position reduite")
    reconcile_tolerance: float = Field(0.01, description="Tolerance relative de reconciliation")
    satellite_drawdown_max: float = Field(0.30, description="Perte satellite sur la fenetre")
    satellite_window_days: int = Field(90, description="Fenetre de la limite satellite")


@dataclass(frozen=True)
class RiskCheck:
    type: str
    severity: str
    action: str
    details: dict[str, float | str]
    engine: str | None = None
    pair: str | None = None


def load_limits(session: Session) -> RiskLimits:
    from app.engines.registry import active_params

    return RiskLimits(**active_params(session, "risk", RiskLimits().model_dump()))


def check_daily_drawdown(
    equity_now: float, equity_day_start: float, limits: RiskLimits
) -> RiskCheck | None:
    if equity_day_start <= 0:
        return None
    dd = equity_now / equity_day_start - 1.0
    if dd <= -limits.daily_drawdown_max:
        return RiskCheck(
            type="daily_drawdown",
            severity="critical",
            action="kill_switch",
            details={
                "drawdown": dd,
                "limit": -limits.daily_drawdown_max,
                "equity_now": equity_now,
                "equity_day_start": equity_day_start,
            },
        )
    return None


def check_liq_distances(
    distances: dict[str, float], limits: RiskLimits, engine: str
) -> list[RiskCheck]:
    out: list[RiskCheck] = []
    for pair, dist in distances.items():
        if dist < limits.liq_distance_min:
            out.append(
                RiskCheck(
                    type="liq_distance",
                    severity="warning",
                    action="reduce_short",
                    details={
                        "pair": pair,
                        "liq_distance": dist,
                        "limit": limits.liq_distance_min,
                        "fraction": limits.liq_reduce_fraction,
                    },
                    engine=engine,
                    pair=pair,
                )
            )
    return out


def check_satellite_drawdown(
    equity_now: float, equity_window_start: float, limits: RiskLimits
) -> RiskCheck | None:
    if equity_window_start <= 0:
        return None
    dd = equity_now / equity_window_start - 1.0
    if dd <= -limits.satellite_drawdown_max:
        return RiskCheck(
            type="satellite_drawdown",
            severity="critical",
            action="stop_engine",
            details={"drawdown": dd, "limit": -limits.satellite_drawdown_max},
            engine="satellite",
        )
    return None
