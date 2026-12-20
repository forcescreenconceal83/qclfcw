# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Mesure de la passe rapide puis de la passe fine de l'arene sur les vraies bougies minute.

Lecture seule : lit data/arena/ohlcv (aucune ecriture, ni fichiers ni SQLite), genere la
population de depart (graine fixe), lance la passe rapide (vectorbt) sur toute la population,
selectionne le top N et lance le simulateur fin dessus. Les durees et un resume sont journalises.

Usage : uv run python scripts/arena_fast_pass.py [--days 90] [--size 1000] [--top 500]
        [--pairs BTC/USDT,ETH/USDT,SOL/USDT] [--seed 0] [--fine]
Suivi : logs JSON sur la sortie standard (evenements arena_sweep_*).
"""

from __future__ import annotations

import argparse
import statistics
import time

from app.arena.bricks.compute import PairContext
from app.arena.market import load_market_window
from app.arena.population import generate_population
from app.arena.simulate import SimParams, simulate
from app.arena.store import STEP_MS, CandleStore
from app.arena.sweep import SweepParams, fast_pass, rank, select_top
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

log = get_logger("arena_fast_pass")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=float, default=90.0)
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--top", type=int, default=500)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--pairs", type=str, default="BTC/USDT,ETH/USDT,SOL/USDT")
    parser.add_argument("--chunk", type=int, default=4, help="agents par lot vectorbt")
    parser.add_argument("--fine", action="store_true", help="lancer aussi la passe fine")
    parser.add_argument("--cache", type=int, default=512, help="series de briques par paire")
    args = parser.parse_args()
    configure_logging(get_settings().log_level)

    pairs = [p.strip() for p in args.pairs.split(",") if p.strip()]
    store = CandleStore()
    last = [store.last_ts(p) for p in pairs]
    if any(x is None for x in last):
        log.error("arena_sweep_no_data", pairs=pairs)
        return
    end = min(x for x in last if x is not None) + STEP_MS
    start = end - int(args.days * 86_400_000)

    t0 = time.perf_counter()
    market = load_market_window(store, pairs, start, end)
    t_load = time.perf_counter() - t0
    population = generate_population(seed=args.seed, size=args.size, pairs=pairs)
    genomes = [m.genome for m in population]
    log.info("arena_sweep_start", bars=len(market), agents=len(genomes), load_s=round(t_load, 2))

    contexts = {p: PairContext(p, market.ts, market.bars[p], max_cached=args.cache) for p in pairs}
    t1 = time.perf_counter()
    fast = fast_pass(
        genomes,
        market,
        SweepParams(agents_per_chunk=args.chunk),
        contexts=contexts,
        progress=lambda done, total: log.info("arena_sweep_progress", done=done, total=total),
    )
    t_fast = time.perf_counter() - t1
    ranked = rank(fast)
    top = select_top(fast, args.top)
    log.info(
        "arena_sweep_fast_done",
        seconds=round(t_fast, 1),
        agents=len(fast),
        median_return=round(statistics.median(r.net_return for r in fast), 5),
        best=[(r.genome_hash[:10], round(r.net_return, 4), r.n_trades) for r in ranked[:5]],
        witnesses=[(r.genome_hash[:10], round(r.net_return, 4)) for r in fast if r.is_witness],
        selected=len(top),
    )
    if not args.fine:
        return
    t2 = time.perf_counter()
    fine = {i: simulate(genomes[i], market, SimParams(), contexts=contexts) for i in top}
    t_fine = time.perf_counter() - t2
    hold = next(
        (fine[i].net_return for i in top if population[i].family == "witness:btc_hold"), None
    )
    rules = [fine[i] for i in top if not population[i].is_witness]
    log.info(
        "arena_sweep_fine_done",
        seconds=round(t_fine, 1),
        agents=len(fine),
        median_return=round(statistics.median(r.net_return for r in rules), 5) if rules else None,
        btc_hold=hold,
        beats_btc_hold=sum(hold is not None and r.net_return > hold for r in rules),
        positive=sum(r.net_return > 0 for r in rules),
    )


if __name__ == "__main__":
    main()
