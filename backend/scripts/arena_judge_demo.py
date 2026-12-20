# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Demonstration du juge de l'arene sur les vraies bougies minute : passe rapide, passe fine,
juge en deux passages (voisins et coffre-fort pour les seuls candidats).

Production : `app/arena/nightly.py` (run nocturne) reprend cet enchainement et le persiste ;
`scripts/arena_nightly.py` le lance a la main dans une base designee.

Lecture seule : lit data/arena/ohlcv (aucune ecriture, ni fichiers ni SQLite). Les parametres du
juge sont les valeurs par defaut de `JudgeParams` (rien n'est lu ni ecrit en base).

Deroulement :
1. paires completes (meme couverture que BTC/USDT), periode commune, plan des fenetres
   (selection 60 j, test 15 j contigus, coffre-fort des 30 derniers jours) ;
2. passe rapide (vectorbt) sur la premiere fenetre de selection seulement, top N vers la passe
   fine : toutes les fenetres de test sont posterieures a cette selection ;
3. passe fine sur chaque fenetre de test (briques echauffees sur les jours precedents) ;
4. juge, premier passage ; candidats = agents non tues ;
5. voisins (`genome.neighbors`) simules sur les fenetres de test et coffre-fort evalue une fois
   par candidat ; juge, second passage.

Usage : uv run python scripts/arena_judge_demo.py [--size 1000] [--top 500] [--seed 0]
        [--pairs BTC/USDT,ETH/USDT,...] [--neighbors 6]
Suivi : logs JSON sur la sortie standard (evenements arena_judge_*).
"""

from __future__ import annotations

import argparse
import gc
import statistics
import time
from collections import Counter
from collections.abc import Sequence

import numpy as np

from app.arena.bricks.compute import PairContext
from app.arena.genome import AnyGenome, neighbors, witness_genome
from app.arena.judge import (
    AgentRecord,
    JudgeParams,
    VaultPerf,
    WindowPerf,
    classify_regimes,
    judge_generation,
    oos_sharpe,
    plan_from_params,
)
from app.arena.market import load_market_window
from app.arena.nightly import Evaluator, Regimes, merge_regimes
from app.arena.population import generate_population
from app.arena.simulate import BTC_PAIR
from app.arena.store import STEP_MS, CandleStore
from app.arena.sweep import SweepParams, fast_pass, select_top
from app.arena.universe import arena_pairs
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

log = get_logger("arena_judge_demo")
DAY_MS = 86_400_000


def complete_pairs(store: CandleStore, requested: Sequence[str] | None) -> list[str]:
    """Paires dont la couverture egale celle de BTC/USDT a un jour pres."""
    ref_first, ref_last = store.first_ts(BTC_PAIR), store.last_ts(BTC_PAIR)
    if ref_first is None or ref_last is None:
        return []
    out: list[str] = []
    for pair in requested or arena_pairs():
        first, last = store.first_ts(pair), store.last_ts(pair)
        if first is None or last is None:
            continue
        if first <= ref_first + DAY_MS and last >= ref_last - DAY_MS:
            out.append(pair)
    if BTC_PAIR not in out:
        out.insert(0, BTC_PAIR)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--top", type=int, default=500)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--pairs", type=str, default="")
    parser.add_argument("--neighbors", type=int, default=0, help="0 : valeur des parametres")
    parser.add_argument("--warmup-days", type=float, default=2.0)
    parser.add_argument("--cache", type=int, default=512, help="series par paire, passe fine")
    parser.add_argument("--fast-cache", type=int, default=128, help="series par paire, rapide")
    args = parser.parse_args()
    configure_logging(get_settings().log_level)
    t_start = time.perf_counter()

    params = JudgeParams()
    k_neighbors = args.neighbors or params.neighbors_k
    store = CandleStore()
    requested = [p.strip() for p in args.pairs.split(",") if p.strip()] or None
    pairs = complete_pairs(store, requested)
    firsts = [store.first_ts(p) for p in pairs]
    lasts = [store.last_ts(p) for p in pairs]
    if not pairs or any(x is None for x in firsts + lasts):
        log.error("arena_judge_no_data", pairs=pairs)
        return
    start = max(x for x in firsts if x is not None)
    start = (start + DAY_MS - 1) // DAY_MS * DAY_MS  # minuit UTC suivant
    end = min(x for x in lasts if x is not None) + STEP_MS
    plan = plan_from_params(start, end, params)
    if not plan.folds or plan.vault is None:
        log.error("arena_judge_period_too_short", days=(end - start) / DAY_MS)
        return
    market = load_market_window(store, pairs, start, end)
    log.info(
        "arena_judge_start",
        pairs=pairs,
        days=round((end - start) / DAY_MS, 1),
        bars=len(market),
        folds=len(plan.folds),
        vault_days=plan.vault.days,
        agents=args.size,
        params=params.model_dump(mode="json"),
    )

    # 1. passe rapide sur la premiere fenetre de selection
    population = generate_population(seed=args.seed, size=args.size, pairs=pairs)
    genomes = [m.genome for m in population]
    sel = plan.folds[0].selection
    i0 = int(np.searchsorted(market.ts, sel.start_ms))
    i1 = int(np.searchsorted(market.ts, sel.end_ms))
    sel_market = market.slice(i0, i1)
    t1 = time.perf_counter()
    contexts = {
        p: PairContext(p, sel_market.ts, sel_market.bars[p], max_cached=args.fast_cache)
        for p in pairs
    }
    fast = fast_pass(genomes, sel_market, SweepParams(), contexts=contexts)
    top = select_top(fast, args.top)
    del contexts, fast
    gc.collect()
    t_fast = time.perf_counter() - t1
    rules = [i for i in top if not population[i].is_witness]
    log.info("arena_judge_fast_done", seconds=round(t_fast, 1), selected=len(rules))

    # 2. passe fine sur les fenetres de test
    labels = classify_regimes(
        market.bars[BTC_PAIR].close, params.regime_ma_minutes, params.regime_vol_mult
    )
    share = {k: round(float(np.mean(labels == v)), 3) for k, v in (("bull", 1), ("bear", -1),
                                                                    ("range", 0))}  # fmt: skip
    log.info("arena_judge_regimes", share=share)
    ev = Evaluator(market, labels, params, args.warmup_days, args.cache)
    hold = witness_genome("btc_hold")
    t2 = time.perf_counter()
    per_agent: dict[int, list[tuple[WindowPerf, Regimes]]] = {i: [] for i in rules}
    btc_windows: list[WindowPerf] = []
    for fold in plan.folds:
        res = ev.run([genomes[i] for i in rules] + [hold], fold.test)
        for i, r in zip(rules, res[:-1], strict=True):
            per_agent[i].append(r)
        btc_windows.append(res[-1][0])
        gc.collect()
    t_fine = time.perf_counter() - t2
    records = [
        AgentRecord(
            population[i].genome_hash,
            tuple(w for w, _ in per_agent[i]),
            *merge_regimes([r for _, r in per_agent[i]]),
        )
        for i in rules
    ]
    log.info(
        "arena_judge_fine_done",
        seconds=round(t_fine, 1),
        agents=len(records),
        windows=len(plan.folds),
        btc_hold_windows=[round(w.net_return, 4) for w in btc_windows],
    )

    # 3. juge, premier passage
    n_trials = sum(1 for m in population if not m.is_witness)
    t3 = time.perf_counter()
    first = judge_generation(records, btc_windows, params, n_trials=n_trials)
    t_judge1 = time.perf_counter() - t3
    by_hash = {population[i].genome_hash: i for i in rules}
    cands = first.candidates()
    log.info(
        "arena_judge_first_pass",
        seconds=round(t_judge1, 1),
        counts=first.counts(),
        candidates=len(cands),
        generation_pbo=first.pbo,
    )

    # 4. voisins et coffre-fort des candidats (une seule evaluation du coffre-fort chacun)
    t4 = time.perf_counter()
    neigh_genomes: dict[str, list[AnyGenome]] = {
        h: list(neighbors(genomes[by_hash[h]], k_neighbors, seed=args.seed)) for h in cands
    }
    flat = [(h, g) for h, gs in neigh_genomes.items() for g in gs]
    neigh_windows: list[list[WindowPerf]] = [[] for _ in flat]
    for fold in plan.folds:
        res = ev.run([g for _, g in flat], fold.test)
        for k, (wp, _) in enumerate(res):
            neigh_windows[k].append(wp)
        gc.collect()
    neigh_sharpe: dict[str, list[float]] = {h: [] for h in cands}
    for (h, _), ws in zip(flat, neigh_windows, strict=True):
        neigh_sharpe[h].append(oos_sharpe(ws, params.period_minutes))
    vault: dict[str, VaultPerf] = {}
    if cands:
        vres = ev.run([genomes[by_hash[h]] for h in cands] + [hold], plan.vault)
        btc_vault = vres[-1][0].net_return
        for h, (wp, _) in zip(cands, vres[:-1], strict=True):
            vault[h] = VaultPerf(wp.net_return, wp.max_drawdown, wp.n_trades, btc_vault)
    t_extra = time.perf_counter() - t4

    # 5. juge, second passage
    final = judge_generation(
        records, btc_windows, params, n_trials=n_trials, neighbors=neigh_sharpe, vault=vault
    )
    verdicts = final.verdicts
    codes: Counter[str] = Counter()
    first_elim: Counter[str] = Counter()
    for v in verdicts:
        codes.update({r.code for r in v.reasons})
        if v.eliminated_by:
            first_elim[v.eliminated_by] += 1
    best = sorted(verdicts, key=lambda v: -v.score)[:10]
    nets = [v.metrics.net_return for v in verdicts]
    log.info(
        "arena_judge_done",
        counts=final.counts(),
        generation_pbo=final.pbo,
        reasons=dict(codes.most_common(12)),
        first_eliminatory=dict(first_elim.most_common()),
        btc_hold_test=round(final.btc_hold_return, 4),
        btc_hold_vault=round(next(iter(vault.values())).btc_hold_return, 4) if vault else None,
        median_net=round(statistics.median(nets), 4) if nets else None,
        positive_net=sum(x > 0 for x in nets),
        above_btc_hold=sum(x > final.btc_hold_return for x in nets),
        neighbors_simulated=len(flat),
        vault_evaluated=len(vault),
        best=[
            {
                "hash": v.genome_hash[:10],
                "verdict": v.verdict,
                "score": round(v.score, 3),
                "net": round(v.metrics.net_return, 4),
                "dd": round(v.metrics.max_drawdown, 4),
                "trades": v.metrics.n_trades,
                "sharpe": round(v.metrics.sharpe, 2),
                "dsr": round(v.metrics.dsr, 3),
                "loo": None if v.metrics.loo_sharpe is None else round(v.metrics.loo_sharpe, 2),
                "pbo": None if v.metrics.pbo is None else round(v.metrics.pbo, 3),
                "robustness": (
                    None if v.metrics.robustness is None else round(v.metrics.robustness, 2)
                ),
                "vault": v.vault_state,
                "reasons": v.reason_text,
            }
            for v in best
        ],
        seconds={
            "fast": round(t_fast, 1),
            "fine": round(t_fine, 1),
            "judge_first": round(t_judge1, 1),
            "neighbors_vault": round(t_extra, 1),
            "total": round(time.perf_counter() - t_start, 1),
        },
    )


if __name__ == "__main__":
    main()
