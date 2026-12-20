# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Tables du conseiller Revolut X (ADR-018). Aucun secret ici : les cles restent dans le store."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class RevolutXOrder(Base):
    """Ordre execute (au moins partiellement) sur Revolut X, synchronise depuis l'API."""

    __tablename__ = "revolutx_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # venue order id
    symbol: Mapped[str] = mapped_column(String(32), index=True)  # BTC/USD
    base: Mapped[str] = mapped_column(String(16), index=True)
    quote: Mapped[str] = mapped_column(String(16))
    side: Mapped[str] = mapped_column(String(8))  # buy | sell
    order_type: Mapped[str] = mapped_column(String(16), default="")
    status: Mapped[str] = mapped_column(String(24), default="")
    qty: Mapped[float] = mapped_column(Float)  # quantite executee (base)
    price: Mapped[float] = mapped_column(Float)  # prix moyen d'execution (quote)
    amount_quote: Mapped[float | None] = mapped_column(Float, nullable=True)
    fee: Mapped[float | None] = mapped_column(Float, nullable=True)
    fee_currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fee_checked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    executed_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    raw_json: Mapped[str] = mapped_column(Text, default="{}")
    synced_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class RevolutXSnapshot(Base):
    """Calcul du conseiller : wallet, recommandations, signaux et inputs au moment du calcul."""

    __tablename__ = "revolutx_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    total_value_usd: Mapped[float] = mapped_column(Float, default=0.0)
    cash_usd: Mapped[float] = mapped_column(Float, default=0.0)
    invested_usd: Mapped[float] = mapped_column(Float, default=0.0)
    realized_pnl_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    unrealized_pnl_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    n_recommendations: Mapped[int] = mapped_column(Integer, default=0)
    params_version: Mapped[int] = mapped_column(Integer, default=1)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")


class RevolutXTransaction(Base):
    """Operation du compte (achat, vente, transfert, staking), synchronisee depuis l'API."""

    __tablename__ = "revolutx_transactions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    type: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    source_currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    destination_currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    destination_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[str] = mapped_column(Text, default="{}")


class RevolutXCandle(Base):
    """Bougie journaliere cloturee d'une paire Revolut X (BTC/USD)."""

    __tablename__ = "revolutx_candles"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # debut du jour UTC, ms
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)  # en devise de base


class RevolutXCandleRange(Base):
    """Debut de l'historique deja demande pour une paire (evite de redemander le passe)."""

    __tablename__ = "revolutx_candle_ranges"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    fetched_from_ms: Mapped[int] = mapped_column(BigInteger)


class RevolutXExecution(Base):
    """Ordre envoye depuis la page sur clic humain (ADR-021). Cle : client_order_id (idempotent)."""

    __tablename__ = "revolutx_executions"

    client_order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(8))
    asset: Mapped[str] = mapped_column(String(16))
    symbol: Mapped[str] = mapped_column(String(32), default="")
    order_type: Mapped[str] = mapped_column(String(8), default="market")
    est_amount_usd: Mapped[float] = mapped_column(Float, default=0.0)
    fraction: Mapped[float] = mapped_column(Float, default=1.0)
    # recommendation (conseil, ADR-021) | manual_opportunity (decision humaine, ADR-026)
    source: Mapped[str] = mapped_column(String(24), default="recommendation")
    status: Mapped[str] = mapped_column(String(24), default="sending")
    venue_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_json: Mapped[str] = mapped_column(Text, default="{}")
    response_json: Mapped[str] = mapped_column(Text, default="{}")
    inputs_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)


class AssetSentiment(Base):
    """Score de sentiment des news par actif, produit par un LLM (ADR-022). Entree prudente."""

    __tablename__ = "asset_sentiment"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    asset: Mapped[str] = mapped_column(String(16), index=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    score: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    n_news: Mapped[int] = mapped_column(Integer, default=0)
    rationale: Mapped[str] = mapped_column(Text, default="")
    facts_json: Mapped[str] = mapped_column(Text, default="[]")


class OpportunityStudy(Base):
    """Etude IA d'une opportunite speculative (ADR-023). Catalyseurs verifies cote serveur."""

    __tablename__ = "opportunity_studies"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    asset: Mapped[str] = mapped_column(String(16), index=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    potential: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    thesis: Mapped[str] = mapped_column(Text, default="")
    horizon: Mapped[str] = mapped_column(String(32), default="")
    catalysts_json: Mapped[str] = mapped_column(Text, default="[]")
    risks_json: Mapped[str] = mapped_column(Text, default="[]")


class RevolutXExplanation(Base):
    """Analyse LLM d'une recommandation, mise en cache par calcul (sans effet sur l'ordre)."""

    __tablename__ = "revolutx_explanations"

    key: Mapped[str] = mapped_column(String(96), primary_key=True)  # snapshot:action:asset
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")


class RevolutXSyncState(Base):
    """Avancement de la synchronisation des ordres (une seule ligne, id=1)."""

    __tablename__ = "revolutx_sync"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    synced_until_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    backfill_from_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    backfill_done: Mapped[bool] = mapped_column(Boolean, default=False)
    tx_synced_until_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tx_backfill_from_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tx_backfill_done: Mapped[bool] = mapped_column(Boolean, default=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
