# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class Position(Base):
    """Position declaree par un moteur. inputs_json obligatoire (regle 4)."""

    __tablename__ = "positions"
    __table_args__ = (Index("ix_positions_engine_status", "engine", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    engine: Mapped[str] = mapped_column(String(32), index=True)
    strategy: Mapped[str] = mapped_column(String(64))
    pair: Mapped[str] = mapped_column(String(64), index=True)
    side: Mapped[str] = mapped_column(String(16), default="delta_neutral")
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | closed
    external_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    opened_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    entry_price: Mapped[float] = mapped_column(Float)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    qty: Mapped[float] = mapped_column(Float)
    notional_usd: Mapped[float] = mapped_column(Float, default=0.0)
    pnl_net: Mapped[float] = mapped_column(Float, default=0.0)
    fees: Mapped[float] = mapped_column(Float, default=0.0)
    funding: Mapped[float] = mapped_column(Float, default=0.0)
    inputs_json: Mapped[str] = mapped_column(Text)
    explanation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_explanation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state_json: Mapped[str] = mapped_column(Text, default="{}")  # etat moteur (trailing, TP...)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class Order(Base):
    """Journal des ordres (paper ou live)."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    engine: Mapped[str] = mapped_column(String(32), index=True)
    position_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    pair: Mapped[str] = mapped_column(String(64))
    side: Mapped[str] = mapped_column(String(8))  # buy | sell
    order_type: Mapped[str] = mapped_column(String(8), default="limit")
    qty: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    fill_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    fees: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(16), default="filled")
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    details_json: Mapped[str] = mapped_column(Text, default="{}")


class PnlDaily(Base):
    __tablename__ = "pnl_daily"

    date: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD
    engine: Mapped[str] = mapped_column(String(32), primary_key=True)
    pnl_net: Mapped[float] = mapped_column(Float, default=0.0)
    fees: Mapped[float] = mapped_column(Float, default=0.0)
    funding: Mapped[float] = mapped_column(Float, default=0.0)
    exposure: Mapped[float] = mapped_column(Float, default=0.0)
    equity: Mapped[float] = mapped_column(Float, default=0.0)
    btc_hold_ref: Mapped[float] = mapped_column(Float, default=0.0)
    btc_price: Mapped[float] = mapped_column(Float, default=0.0)
