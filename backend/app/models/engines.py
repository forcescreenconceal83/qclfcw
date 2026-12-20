# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime


class EngineRow(Base):
    """Etat d'un moteur d'execution (hummingbot, freqtrade, satellite)."""

    __tablename__ = "engines"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    mode: Mapped[str] = mapped_column(String(8), default="paper")  # paper | live
    status: Mapped[str] = mapped_column(String(16), default="unknown")
    last_seen: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    details_json: Mapped[str] = mapped_column(String, default="{}")
