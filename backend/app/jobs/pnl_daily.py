# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Calcul journalier de pnl_daily par moteur avec reference BTC hold.

pnl_net du jour = variation d'equity (realise + latent, net de frais et funding inclus).
btc_hold_ref = capital initial x (prix BTC du jour / prix BTC du premier jour enregistre).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.base import EnginePnl
from app.models import PnlDaily, Position


def realized_on(session: Session, engine: str, day: date) -> tuple[float, float, float]:
    """(pnl_net, fees, funding) des positions fermees ce jour."""
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    end = start + timedelta(days=1)
    rows = session.execute(
        select(Position).where(
            Position.engine == engine,
            Position.status == "closed",
            Position.closed_at >= start,
            Position.closed_at < end,
        )
    ).scalars()
    pnl = fees = funding = 0.0
    for p in rows:
        pnl += p.pnl_net
        fees += p.fees
        funding += p.funding
    return pnl, fees, funding


def previous_row(session: Session, engine: str, day: date) -> PnlDaily | None:
    return (
        session.execute(
            select(PnlDaily)
            .where(PnlDaily.engine == engine, PnlDaily.date < day.isoformat())
            .order_by(PnlDaily.date.desc())
        )
        .scalars()
        .first()
    )


def first_row(session: Session, engine: str) -> PnlDaily | None:
    return (
        session.execute(
            select(PnlDaily).where(PnlDaily.engine == engine).order_by(PnlDaily.date.asc())
        )
        .scalars()
        .first()
    )


def upsert_pnl_daily(
    session: Session, engine: str, day: date, pnl: EnginePnl, btc_price: float | None
) -> PnlDaily:
    initial = pnl.initial_capital_usd or pnl.equity_usd
    prev = previous_row(session, engine, day)
    prev_equity = prev.equity if prev is not None else initial
    key = (day.isoformat(), engine)
    row = session.get(PnlDaily, key)
    if row is None:
        row = PnlDaily(date=day.isoformat(), engine=engine)
        session.add(row)
    first = first_row(session, engine)
    base_price = first.btc_price if first is not None and first.btc_price else btc_price
    if btc_price and base_price:
        btc_ref = initial * btc_price / base_price
    else:
        btc_ref = row.btc_hold_ref or initial
    _, fees_today, funding_today = realized_on(session, engine, day)
    row.pnl_net = pnl.equity_usd - prev_equity
    row.fees = fees_today
    row.funding = funding_today
    row.exposure = pnl.exposure_usd
    row.equity = pnl.equity_usd
    row.btc_price = btc_price or (row.btc_price or 0.0)
    row.btc_hold_ref = btc_ref
    return row
