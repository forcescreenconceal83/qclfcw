# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Tables d'AutoCryptoBot (ADR-028) : run, livres (avec IA et contrefactuel sans IA), positions,
ordres, decisions et vues IA. Mode ombre : ordres simules, aucun ordre sur Revolut X."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class AutobotRun(Base):
    __tablename__ = "autobot_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    mode: Mapped[str] = mapped_column(String(8), default="shadow")  # shadow | live
    status: Mapped[str] = mapped_column(String(12), default="running")  # running | paused | stopped
    budget_eur: Mapped[float] = mapped_column(Float)
    budget_usd: Mapped[float] = mapped_column(Float)
    eur_usd: Mapped[float] = mapped_column(Float, default=1.0)
    params_version: Mapped[int] = mapped_column(Integer, default=1)
    pause_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    no_buy_day: Mapped[str | None] = mapped_column(String(10), nullable=True)  # YYYY-MM-DD
    stopped_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    last_cycle_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    last_breakers_json: Mapped[str] = mapped_column(Text, default="[]")
    consecutive_refusals: Mapped[int] = mapped_column(Integer, default=0)


class AutobotBook(Base):
    """Livre d'un run : "ia" (decisions reelles) ou "sans_ia" (contrefactuel, IA neutre)."""

    __tablename__ = "autobot_books"

    run_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    book: Mapped[str] = mapped_column(String(8), primary_key=True)
    cash_usd: Mapped[float] = mapped_column(Float)
    fees_usd: Mapped[float] = mapped_column(Float, default=0.0)
    day: Mapped[str | None] = mapped_column(String(10), nullable=True)
    day_start_equity_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    equity_usd: Mapped[float] = mapped_column(Float, default=0.0)


class AutobotPosition(Base):
    __tablename__ = "autobot_positions"

    run_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    book: Mapped[str] = mapped_column(String(8), primary_key=True)
    asset: Mapped[str] = mapped_column(String(16), primary_key=True)
    qty: Mapped[float] = mapped_column(Float)
    avg_cost_usd: Mapped[float] = mapped_column(Float)
    tp_done: Mapped[int] = mapped_column(Integer, default=0)
    opened_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class AutobotOrder(Base):
    __tablename__ = "autobot_orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    book: Mapped[str] = mapped_column(String(8))
    decision_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    mode: Mapped[str] = mapped_column(String(8), default="shadow")
    action: Mapped[str] = mapped_column(String(4))
    asset: Mapped[str] = mapped_column(String(16))
    qty: Mapped[float] = mapped_column(Float)
    price_usd: Mapped[float] = mapped_column(Float)
    amount_usd: Mapped[float] = mapped_column(Float)
    fee_usd: Mapped[float] = mapped_column(Float, default=0.0)
    slippage_usd: Mapped[float] = mapped_column(Float, default=0.0)
    rule: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(20), default="simulated")
    realized_pnl_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    inputs_json: Mapped[str] = mapped_column(Text, default="{}")
    # ordres reels (ADR-030) : suivi des executions et des reservations du livre
    order_type: Mapped[str] = mapped_column(String(8), default="market")
    symbol: Mapped[str] = mapped_column(String(32), default="")
    client_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    venue_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reserved_usd: Mapped[float] = mapped_column(Float, default=0.0)
    applied_qty: Mapped[float] = mapped_column(Float, default=0.0)
    filled_price_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed: Mapped[bool] = mapped_column(default=True)


class AutobotDecision(Base):
    """Un cycle : scores, cibles, signaux, coupe-circuits et equity des deux livres."""

    __tablename__ = "autobot_decisions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(8))  # hourly | stops | manual
    equity_ia_usd: Mapped[float] = mapped_column(Float)
    equity_sans_ia_usd: Mapped[float] = mapped_column(Float)
    n_signals: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[bool] = mapped_column(default=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")


class AutobotAiView(Base):
    """Conviction de l'agent autobot_outlook pour un actif (stockee, jamais appelee en boucle)."""

    __tablename__ = "autobot_ai_views"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    asset: Mapped[str] = mapped_column(String(16), index=True)
    conviction: Mapped[float] = mapped_column(Float)
    horizon: Mapped[str] = mapped_column(String(12), default="jours")
    thesis: Mapped[str] = mapped_column(Text, default="")
    facts_json: Mapped[str] = mapped_column(Text, default="[]")
    llm_call_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
