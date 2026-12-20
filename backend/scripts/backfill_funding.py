# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backfill de 2 ans de funding rates pour les 20 perps les plus liquides. Idempotent.

Attention : sans `--symbols`, recalcule le top 20 et reecrit data/pairs.json. Pour une simple
mise a jour, le job horaire `funding_sync` (app/core/funding.py, ADR-037) suffit.

Usage : uv run python scripts/backfill_funding.py [--days 730] [--pairs 20] [--symbols BTC,ETH]
"""

from __future__ import annotations

import argparse
import time

from app.core.config import get_settings
from app.core.db import init_db
from app.core.exchange import make_exchange, top_perp_pairs
from app.core.funding import backfill_pair
from app.core.logging import configure_logging, get_logger
from scripts._common import save_pairs

log = get_logger("backfill_funding")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=730)
    parser.add_argument("--pairs", type=int, default=20)
    parser.add_argument("--symbols", type=str, default="", help="Bases explicites, ex: BTC,ETH")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    ex = make_exchange(settings)
    if args.symbols:
        ex.load_markets()
        universe = [
            {
                "base": b,
                "perp": f"{b}/USDT:USDT",
                "spot": f"{b}/USDT",
                "funding_interval_hours": 8.0,
                "quote_volume": 0.0,
            }
            for b in args.symbols.split(",")
        ]
    else:
        universe = top_perp_pairs(ex, n=args.pairs, min_history_days=args.days)
    save_pairs(universe)
    log.info("universe", pairs=[u["perp"] for u in universe])
    since_ms = int((time.time() - args.days * 86400) * 1000)
    for u in universe:
        t0 = time.time()
        n = backfill_pair(ex, settings.exchange, u["perp"], u["funding_interval_hours"], since_ms)
        log.info("backfilled", pair=u["perp"], rows=n, seconds=round(time.time() - t0, 1))


if __name__ == "__main__":
    main()
