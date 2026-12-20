# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Previsions historiques du zoo de l'arene et mesure du temps d'inference (ADR-031).

Ecrit uniquement des fichiers numpy dans <data_dir>/arena/signals (aucune ecriture SQLite) :
peut tourner sur l'hote pendant que la pile Docker tourne. Reprend la ou il s'est arrete.

Usage :
  uv run python scripts/arena_signals.py history --models chronos-bolt-tiny,kronos-mini
      [--pairs BTC/USDT,ETH/USDT] [--step 15] [--horizon 15] [--days 400] [--threads 4]
      [--workers 12] [--data-dir /chemin/vers/data]
  Avec --workers N, les taches (modele, paire, mois) sont reparties sur N processus de
  --threads threads torch chacun (1 par defaut) : Kronos parallelise mal ses petites operations,
  plusieurs processus a 1 thread vont plus vite qu'un processus a 6 threads.
  uv run python scripts/arena_signals.py bench --models kronos-mini [--pair BTC/USDT]
      [--batches 1,8,32,64] [--repeat 3]
La variable d'environnement ARENA_DATA_DIR remplace aussi le data_dir des settings.
Suivi : logs JSON (evenements arena_signals_*).
"""

from __future__ import annotations

import argparse
import multiprocessing
import os
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from app.arena.models.base import ForecastModel
from app.arena.models.registry import forecast_models, load_forecast_model, model_info
from app.arena.signals import (
    SignalStore,
    candle_window,
    compute_history,
    decision_times,
    window_starts,
)
from app.arena.store import CandleStore
from app.arena.universe import arena_pairs
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

log = get_logger("arena_signals")


def _split(value: str) -> list[str]:
    return [s.strip() for s in value.split(",") if s.strip()]


def month_slices(start_ms: int, end_ms: int) -> list[tuple[int, int]]:
    """Decoupe [start_ms, end_ms) aux frontieres de mois UTC : deux taches ne touchent jamais le
    meme fichier de signaux (un fichier par paire et par mois)."""
    out: list[tuple[int, int]] = []
    cur = start_ms
    while cur < end_ms:
        d = datetime.fromtimestamp(cur / 1000, tz=UTC)
        nxt = datetime(d.year + d.month // 12, d.month % 12 + 1, 1, tzinfo=UTC)
        stop = min(end_ms, int(nxt.timestamp() * 1000))
        out.append((cur, stop))
        cur = stop
    return out


_worker_models: dict[str, ForecastModel] = {}
_worker_data_dir: Path | None = None


def _init_worker(data_dir: str, threads: int, log_level: str) -> None:
    global _worker_data_dir
    import torch

    configure_logging(log_level)
    torch.set_num_threads(max(1, threads))
    _worker_data_dir = Path(data_dir)


def _run_task(task: tuple[str, str, int, int, int, int]) -> dict[str, object]:
    key, pair, start_ms, end_ms, step, horizon = task
    assert _worker_data_dir is not None
    model = _worker_models.get(key)
    if model is None:
        model = load_forecast_model(model_info(key), _worker_data_dir)
        _worker_models[key] = model
    root = _worker_data_dir / "arena"
    stats = compute_history(
        model, CandleStore(root), SignalStore(root), pair, start_ms, end_ms, step, horizon
    )
    return {
        "model": key,
        "pair": pair,
        "month": datetime.fromtimestamp(start_ms / 1000, tz=UTC).strftime("%Y-%m"),
        "computed": stats.computed,
        "written": stats.written,
        "skipped_existing": stats.skipped_existing,
        "skipped_incomplete": stats.skipped_incomplete,
        "seconds": round(stats.seconds, 1),
        "per_forecast_ms": round(1000 * stats.per_forecast_s, 2),
    }


def run_history(args: argparse.Namespace, data_dir: Path) -> None:
    candles = CandleStore(data_dir / "arena")
    keys = _split(args.models) or [m.key for m in forecast_models()]
    pairs = _split(args.pairs) or arena_pairs()
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - args.days * 86_400_000
    tasks: list[tuple[str, str, int, int, int, int]] = []
    for key in keys:
        for pair in pairs:
            first = candles.first_ts(pair)
            if first is None:
                log.warning("arena_signals_no_candles", model=key, pair=pair)
                continue
            for a, b in month_slices(max(start_ms, first), end_ms):
                tasks.append((key, pair, a, b, args.step, args.horizon))
    log.info("arena_signals_start", tasks=len(tasks), workers=args.workers)
    t0 = time.perf_counter()
    if args.workers <= 1:
        _init_worker(str(data_dir), args.threads or _threads(), get_settings().log_level)
        results = map(_run_task, tasks)
        for r in results:
            log.info("arena_signals_month_done", **r)
    else:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(
            max_workers=args.workers,
            mp_context=ctx,
            initializer=_init_worker,
            initargs=(str(data_dir), args.threads or 1, get_settings().log_level),
        ) as pool:
            for r in pool.map(_run_task, tasks):
                log.info("arena_signals_month_done", **r)
    log.info("arena_signals_end", tasks=len(tasks), wall_s=round(time.perf_counter() - t0, 1))


def run_bench(args: argparse.Namespace, data_dir: Path) -> None:
    candles = CandleStore(data_dir / "arena")
    first = candles.first_ts(args.pair)
    if first is None:
        raise SystemExit(f"aucune bougie pour {args.pair}")
    batches = [int(b) for b in _split(args.batches)]
    for key in _split(args.models) or [m.key for m in forecast_models()]:
        info = model_info(key)
        t0 = time.perf_counter()
        model = load_forecast_model(info, data_dir)
        load_s = time.perf_counter() - t0
        ctx = model.context_len
        step = 15 * 60_000
        times = decision_times(first + (ctx + 1) * 60_000, first + 40 * 86_400_000, step)
        c = candles.read(args.pair, int(times[0]) - ctx * 60_000, int(times[-1]))
        starts = window_starts(c.ts, times, ctx)
        windows = [candle_window(c, int(s), ctx) for s in starts[starts >= 0][: max(batches)]]
        model.predict_batch([(args.pair, windows[0])], args.horizon)  # echauffement
        for b in batches:
            items = [(args.pair, w) for w in windows[:b]]
            durations = []
            for _ in range(args.repeat):
                t0 = time.perf_counter()
                out = model.predict_batch(items, args.horizon)
                durations.append(time.perf_counter() - t0)
            med = statistics.median(durations)
            log.info(
                "arena_signals_bench",
                model=key,
                load_s=round(load_s, 2),
                batch=b,
                batch_ms=round(1000 * med, 1),
                per_forecast_ms=round(1000 * med / b, 2),
                threads=_threads(),
                finite=int(np.isfinite([f.value for f in out]).sum()),
            )


def _threads() -> int:
    import torch

    return int(torch.get_num_threads())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["history", "bench"])
    parser.add_argument("--models", type=str, default="")
    parser.add_argument("--pairs", type=str, default="")
    parser.add_argument("--pair", type=str, default="BTC/USDT")
    parser.add_argument("--step", type=int, default=15, help="pas en minutes")
    parser.add_argument("--horizon", type=int, default=15, help="horizon en minutes")
    parser.add_argument("--days", type=int, default=400, help="profondeur d'historique")
    parser.add_argument("--batches", type=str, default="1,8,32,64")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--threads", type=int, default=0, help="threads torch (0 : defaut)")
    parser.add_argument(
        "--workers", type=int, default=1, help="processus paralleles (taches paire x mois)"
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default=os.environ.get("ARENA_DATA_DIR", ""),
        help="dossier data/ (defaut : data_dir des settings)",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    data_dir = Path(args.data_dir) if args.data_dir else settings.data_dir
    if args.threads > 0:
        import torch

        torch.set_num_threads(args.threads)
    if args.command == "bench":
        run_bench(args, data_dir)
    else:
        run_history(args, data_dir)


if __name__ == "__main__":
    main()
