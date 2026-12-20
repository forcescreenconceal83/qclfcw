# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backfill de bougies 1h spot et perp sur l'univers de scripts/backfill_funding.py. Idempotent.

Usage : uv run python scripts/backfill_ohlcv.py [--days 730] [--timeframe 1h]
"""

from __future__ import annotations

import argparse
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from app.core.config import get_settings
from app.core.db import init_db, session_scope
from app.core.exchange import make_exchange
from app.core.logging import configure_logging, get_logger
from app.models import Ohlcv
from scripts._common import load_pairs

log = get_logger("backfill_ohlcv")

TIMEFRAME_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}


def last_ts(exchange_id: str, market: str, pair: str, timeframe: str) -> datetime | None:
    with session_scope() as s:
        val = s.execute(
            select(func.max(Ohlcv.ts)).where(
                Ohlcv.exchange == exchange_id,
                Ohlcv.market == market,
                Ohlcv.pair == pair,
                Ohlcv.timeframe == timeframe,
            )
        ).scalar()
    if val is None:
        return None
    return val if val.tzinfo else val.replace(tzinfo=UTC)


def upsert(
    exchange_id: str, market: str, pair: str, timeframe: str, rows: list[list[float]]
) -> int:
    values = [
        {
            "exchange": exchange_id,
            "market": market,
            "pair": pair,
            "timeframe": timeframe,
            "ts": datetime.fromtimestamp(r[0] / 1000, tz=UTC),
            "open": r[1],
            "high": r[2],
            "low": r[3],
            "close": r[4],
            "volume": r[5],
        }
        for r in rows
    ]
    if not values:
        return 0
    with session_scope() as s:
        for i in range(0, len(values), 500):
            stmt = insert(Ohlcv).values(values[i : i + 500])
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["exchange", "market", "pair", "timeframe", "ts"]
            )
            s.execute(stmt)
    return len(values)


def backfill_series(
    ex: Any, exchange_id: str, market: str, pair: str, timeframe: str, since_ms: int
) -> int:
    resume = last_ts(exchange_id, market, pair, timeframe)
    cursor = max(since_ms, int(resume.timestamp() * 1000) + 1) if resume else since_ms
    step = TIMEFRAME_MS[timeframe]
    total = 0
    now_ms = int(time.time() * 1000)
    while cursor < now_ms - step:
        rows = ex.fetch_ohlcv(pair, timeframe, since=cursor, limit=1000)
        if not rows:
            break
        total += upsert(exchange_id, market, pair, timeframe, rows)
        newest = int(max(r[0] for r in rows))
        if newest < cursor:
            break
        cursor = newest + step
        if len(rows) < 2:
            break
    return total


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=730)
    parser.add_argument("--timeframe", type=str, default="1h")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    ex = make_exchange(settings)
    ex.load_markets()
    since_ms = int((time.time() - args.days * 86400) * 1000)
    for u in load_pairs():
        for market, symbol in (("spot", u["spot"]), ("perp", u["perp"])):
            t0 = time.time()
            n = backfill_series(ex, settings.exchange, market, symbol, args.timeframe, since_ms)
            log.info(
                "backfilled",
                market=market,
                pair=symbol,
                rows=n,
                seconds=round(time.time() - t0, 1),
            )


if __name__ == "__main__":
    main()
