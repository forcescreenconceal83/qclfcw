# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backfill des bougies 1 minute spot Bybit (public) de l'univers de l'arene (ADR-031).

Ecrit uniquement des fichiers numpy dans data/arena/ohlcv (aucune ecriture SQLite) : il peut
tourner sur l'hote pendant que la pile Docker tourne. Reprend la ou il s'est arrete et
complete vers le passe si --days augmente. Rate limit : celui de ccxt (enableRateLimit).

Usage : uv run python scripts/backfill_arena_1m.py [--days 365] [--pairs BTC/USDT,ETH/USDT]
        [--fill-gaps]
Suivi : logs JSON sur la sortie standard (evenements arena_1m_*).
"""

from __future__ import annotations

import argparse
import time

from app.arena.ingest import backfill_pair, fill_gaps, wall_clock_ms
from app.arena.store import CandleStore
from app.arena.universe import arena_pairs
from app.core.config import get_settings
from app.core.exchange import make_exchange
from app.core.logging import configure_logging, get_logger

log = get_logger("backfill_arena_1m")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=365, help="profondeur d'historique")
    parser.add_argument("--pairs", type=str, default="", help="sous-ensemble, separe par virgules")
    parser.add_argument(
        "--fill-gaps", action="store_true", help="redemander les minutes manquantes"
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    store = CandleStore()
    pairs = [p.strip() for p in args.pairs.split(",") if p.strip()] or arena_pairs()
    ex = make_exchange(settings)
    markets = ex.load_markets()
    since_ms = wall_clock_ms() - args.days * 86_400_000
    log.info("arena_1m_start", pairs=len(pairs), days=args.days, root=str(store.root))
    t_all = time.time()
    for pair in pairs:
        if pair not in markets or not markets[pair].get("spot"):
            log.warning("arena_1m_pair_missing", pair=pair, exchange=settings.exchange)
            continue
        t0 = time.time()
        try:
            added = backfill_pair(ex, store, pair, since_ms, wall_clock_ms())
            if args.fill_gaps:
                added += fill_gaps(ex, store, pair, wall_clock_ms())
        except Exception as exc:  # noqa: BLE001
            # une paire en echec n'arrete pas les autres ; la relance reprend ou on s'est arrete
            log.error("arena_1m_pair_failed", pair=pair, error=str(exc)[:300])
            continue
        cov = store.coverage(pair, wall_clock_ms())
        log.info(
            "arena_1m_pair_done",
            pair=pair,
            added=added,
            rows=cov.rows,
            missing_minutes=cov.missing_minutes,
            gaps=len(cov.gaps),
            seconds=round(time.time() - t0, 1),
        )
    log.info("arena_1m_done", seconds=round(time.time() - t_all, 1))


if __name__ == "__main__":
    main()
