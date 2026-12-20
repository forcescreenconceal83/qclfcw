# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class Candidate(Base):
    """Fiche token du pipeline satellite. Dedup par (chain, contract)."""

    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("chain", "contract", name="uq_candidate_chain_contract"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(32), index=True)  # symbole
    name: Mapped[str] = mapped_column(String(128), default="")
    chain: Mapped[str] = mapped_column(String(32))
    contract: Mapped[str] = mapped_column(String(128))
    source: Mapped[str] = mapped_column(String(32))
    sources_json: Mapped[str] = mapped_column(Text, default="[]")
    first_seen: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    launched_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    market_json: Mapped[str] = mapped_column(Text, default="{}")
    filters_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    filters_passed: Mapped[bool | None] = mapped_column(nullable=True)
    filters_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    llm_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    llm_reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    scored_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    # sourced | rejected | filtered | scored | eligible | pending_approval | approved
    # | expired | entered | closed
    status: Mapped[str] = mapped_column(String(24), default="sourced", index=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    approval_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)
