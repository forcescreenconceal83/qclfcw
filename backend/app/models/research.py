# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Tables de la recherche de marche (ADR-023) : marches vus par exchange, donnees par actif."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class ExchangeMarketSeen(Base):
    """Marche spot deja observe sur un exchange (detection des nouveaux listings par difference)."""

    __tablename__ = "exchange_markets_seen"

    exchange: Mapped[str] = mapped_column(String(16), primary_key=True)  # coinbase | kraken
    symbol: Mapped[str] = mapped_column(String(64), primary_key=True)  # BASE/QUOTE normalise
    first_seen: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class ResearchAssetData(Base):
    """Derniere donnee connue d'une source pour un actif (une ligne par actif et source)."""

    __tablename__ = "research_asset_data"

    asset: Mapped[str] = mapped_column(String(32), primary_key=True)  # ticker en majuscules
    source: Mapped[str] = mapped_column(String(32), primary_key=True)  # ex. defillama_protocols
    ts: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    data_json: Mapped[str] = mapped_column(Text, default="{}")
