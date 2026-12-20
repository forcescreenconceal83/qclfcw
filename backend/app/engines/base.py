# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Interface commune des moteurs d'execution (regle : aucun LLM ici)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EnginePosition(BaseModel):
    external_id: str
    pair: str
    strategy: str
    side: str = "delta_neutral"
    qty: float
    entry_price: float
    mark_price: float
    notional_usd: float
    unrealized_pnl: float = 0.0
    funding: float = 0.0
    fees: float = 0.0
    opened_at: datetime
    inputs: dict[str, Any] = Field(default_factory=dict)
    liq_distance: float | None = None


class EnginePnl(BaseModel):
    realized: float = 0.0
    unrealized: float = 0.0
    fees: float = 0.0
    funding: float = 0.0
    exposure_usd: float = 0.0
    equity_usd: float = 0.0
    initial_capital_usd: float = 0.0
    # faux si la lecture ne reflete pas la valeur reelle (prix manquants, API injoignable) :
    # le monitor de risque garde alors la derniere equity fiable (ADR-043)
    equity_reliable: bool = True


class EngineStatus(BaseModel):
    name: str
    mode: str = "paper"
    status: str = "unknown"  # running | stopped | offline | error | unknown
    last_seen: datetime | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class Engine(ABC):
    name: str

    @abstractmethod
    def status(self) -> EngineStatus: ...

    @abstractmethod
    def positions(self) -> list[EnginePosition]: ...

    @abstractmethod
    def pnl(self) -> EnginePnl: ...

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    def reduce_short(self, pair: str, fraction: float) -> None:
        """Reduction du short (action risk). Par defaut : non supporte."""
        raise NotImplementedError(f"{self.name} ne supporte pas reduce_short")

    def close_position(self, external_id: str, reason: str) -> None:
        raise NotImplementedError(f"{self.name} ne supporte pas close_position")
