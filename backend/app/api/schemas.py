# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Schemas Pydantic des reponses API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class EngineOut(BaseModel):
    name: str
    mode: str
    status: str
    last_seen: datetime | None
    details: dict[str, Any]


class PositionOut(BaseModel):
    id: int
    engine: str
    strategy: str
    pair: str
    side: str
    status: str
    opened_at: datetime
    closed_at: datetime | None
    entry_price: float
    exit_price: float | None
    qty: float
    notional_usd: float
    pnl_net: float
    fees: float
    funding: float
    exit_reason: str | None
    explanation_text: str | None
    exit_explanation_text: str | None
    unrealized_pnl: float | None = None
    liq_distance: float | None = None


class PositionDetailOut(PositionOut):
    inputs: dict[str, Any]
    state: dict[str, Any]
    orders: list[OrderOut]
    timeline: list[TimelineEvent]


class OrderOut(BaseModel):
    id: int
    engine: str
    position_id: int | None
    pair: str
    side: str
    order_type: str
    qty: float
    price: float
    fill_price: float | None
    fees: float
    status: str
    ts: datetime
    details: dict[str, Any]


class TimelineEvent(BaseModel):
    ts: datetime
    kind: str
    label: str
    details: dict[str, Any] = {}


class PnlDailyOut(BaseModel):
    date: str
    engine: str
    pnl_net: float
    fees: float
    funding: float
    exposure: float
    equity: float
    btc_hold_ref: float


class EnginePortfolio(BaseModel):
    name: str
    status: str
    mode: str
    equity_usd: float
    initial_capital_usd: float
    realized: float
    unrealized: float
    fees: float
    funding: float
    exposure_usd: float
    open_positions: int
    min_liq_distance: float | None


class PortfolioOut(BaseModel):
    mode: str
    total_equity_usd: float
    total_initial_usd: float
    pnl_total: float
    pnl_day: float
    pnl_week: float
    pnl_month: float
    exposure_usd: float
    min_liq_distance: float | None
    kill_switch_active: bool
    kill_switch_reason: str | None
    engines: list[EnginePortfolio]
    btc_hold_pnl: float | None


class RiskEventOut(BaseModel):
    id: int
    ts: datetime
    type: str
    severity: str
    engine: str | None
    details: dict[str, Any]
    action: str


class KillSwitchOut(BaseModel):
    active: bool
    activated_at: datetime | None
    reason: str | None
    activated_by: str | None
