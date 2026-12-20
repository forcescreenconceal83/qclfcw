# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Chargement des donnees de backtest depuis SQLite vers les structures du moteur."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtest.funding_arb import FundingPoint, PairData, PriceSeries
from app.models import FundingRate, Ohlcv


def _ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


def load_price_series(
    session: Session, exchange: str, market: str, pair: str, timeframe: str = "1h"
) -> PriceSeries:
    rows = session.execute(
        select(Ohlcv.ts, Ohlcv.close)
        .where(
            Ohlcv.exchange == exchange,
            Ohlcv.market == market,
            Ohlcv.pair == pair,
            Ohlcv.timeframe == timeframe,
        )
        .order_by(Ohlcv.ts)
    ).all()
    return PriceSeries(ts=[_ms(r[0]) for r in rows], close=[float(r[1]) for r in rows])


def load_funding(session: Session, exchange: str, pair: str) -> list[FundingPoint]:
    rows = session.execute(
        select(FundingRate.ts, FundingRate.rate)
        .where(FundingRate.exchange == exchange, FundingRate.pair == pair)
        .order_by(FundingRate.ts)
    ).all()
    return [FundingPoint(ts=_ms(r[0]), rate=float(r[1])) for r in rows]


def infer_interval_hours(funding: list[FundingPoint], default: float = 8.0) -> float:
    """Intervalle median entre deux fundings consecutifs, en heures."""
    if len(funding) < 3:
        return default
    gaps = sorted((b.ts - a.ts) / 3_600_000 for a, b in zip(funding[:-1], funding[1:], strict=True))
    med = gaps[len(gaps) // 2]
    return med if 0.5 <= med <= 24 else default


def load_pair_data(
    session: Session,
    exchange: str,
    universe: list[dict[str, object]],
    timeframe: str = "1h",
    since_ms: int | None = None,
) -> dict[str, PairData]:
    out: dict[str, PairData] = {}
    for u in universe:
        perp = str(u["perp"])
        spot = str(u["spot"])
        funding = load_funding(session, exchange, perp)
        if since_ms is not None:
            funding = [f for f in funding if f.ts >= since_ms]
        if not funding:
            continue
        spot_series = load_price_series(session, exchange, "spot", spot, timeframe)
        perp_series = load_price_series(session, exchange, "perp", perp, timeframe)
        if not spot_series.ts or not perp_series.ts:
            continue
        out[perp] = PairData(
            pair=perp,
            funding=funding,
            interval_hours=infer_interval_hours(funding),
            spot=spot_series,
            perp=perp_series,
        )
    return out
