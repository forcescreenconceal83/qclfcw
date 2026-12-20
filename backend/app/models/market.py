# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime


class FundingRate(Base):
    __tablename__ = "funding_rates"

    exchange: Mapped[str] = mapped_column(String(16), primary_key=True)
    pair: Mapped[str] = mapped_column(String(64), primary_key=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)
    rate: Mapped[float] = mapped_column(Float)
    annualized: Mapped[float] = mapped_column(Float)


class Ohlcv(Base):
    __tablename__ = "ohlcv"

    exchange: Mapped[str] = mapped_column(String(16), primary_key=True)
    market: Mapped[str] = mapped_column(String(8), primary_key=True)  # spot | perp
    pair: Mapped[str] = mapped_column(String(64), primary_key=True)
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float)


class News(Base):
    __tablename__ = "news"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(32))
    url: Mapped[str] = mapped_column(String(512))
    title: Mapped[str] = mapped_column(String(512))
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Niveau de confiance de la source (ADR-023) : exchange, aggregator, media, newsletter...
    tier: Mapped[str | None] = mapped_column(String(16), nullable=True)
    priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Tickers rattaches par la source elle-meme (JSON, ex. ["ONDO"]) et votes (CryptoPanic)
    currencies_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    votes_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class NewsDigest(Base):
    """Resume IA des news qui nous concernent (ADR-027). Sans effet sur les regles."""

    __tablename__ = "news_digests"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    mode: Mapped[str] = mapped_column(String(16))  # llm | sans_llm
    model: Mapped[str] = mapped_column(String(64), default="")
    trigger: Mapped[str] = mapped_column(String(16), default="auto")  # auto | matin | manuel
    n_articles: Mapped[int] = mapped_column(Integer, default=0)
    article_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    output_json: Mapped[str] = mapped_column(Text, default="{}")
    llm_call_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
