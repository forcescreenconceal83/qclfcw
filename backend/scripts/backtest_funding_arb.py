# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backtest funding arb sur donnees reelles + grille de sensibilite. Rapport HTML.

Usage : uv run python scripts/backtest_funding_arb.py [--capital 10000] [--days 730]
        [--entry 0.15] [--exit 0.05] [--no-grid]
Sortie : data/backtests/<run_id>/report.html et summary.json, ligne dans backtest_runs.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from typing import Any

from app.backtest.data import load_pair_data, load_price_series
from app.backtest.funding_arb import BacktestResult, PairData, PriceSeries, run_backtest
from app.backtest.report import render_report
from app.core.config import get_settings
from app.core.db import init_db, session_scope
from app.core.logging import configure_logging, get_logger
from app.models import BacktestRun
from app.strategies.funding_arb import FundingArbParams
from scripts._common import load_pairs

log = get_logger("backtest_funding_arb")

ENTRY_GRID = [0.10, 0.15, 0.20, 0.30]
EXIT_GRID = [0.0, 0.05, 0.08]


def exposure_pct(result: BacktestResult) -> float:
    """Part du temps (en jours-paire) ou le capital etait investi, normalisee par max_pairs."""
    days = max(1, result.metrics.days)
    invested = sum(t.hold_days for t in result.trades)
    return invested / (days * result.params.max_pairs)


def run_grid(
    data: dict[str, PairData], base: FundingArbParams, capital: float, btc: PriceSeries | None
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for e in ENTRY_GRID:
        for x in EXIT_GRID:
            p = base.model_copy(update={"entry_threshold": e, "exit_threshold": x})
            r = run_backtest(data, p, capital, btc)
            s = r.summary()
            rows.append(
                {
                    "entry": e,
                    "exit": x,
                    "annualized_return": s["annualized_return"],
                    "sharpe": s["sharpe"],
                    "max_drawdown": s["max_drawdown"],
                    "rotations": s["rotations"],
                    "total_funding": s["total_funding"],
                    "total_fees": s["total_fees"],
                    "exposure_pct": exposure_pct(r),
                    "best": False,
                }
            )
    if rows:
        best = max(rows, key=lambda r: r["sharpe"])
        best["best"] = True
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capital", type=float, default=None)
    parser.add_argument("--days", type=int, default=730)
    parser.add_argument("--entry", type=float, default=0.15)
    parser.add_argument("--exit", type=float, default=0.05)
    parser.add_argument("--no-grid", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    capital = args.capital or settings.initial_capital_usd
    params = FundingArbParams(entry_threshold=args.entry, exit_threshold=args.exit)
    universe = load_pairs()
    since_ms = int((time.time() - args.days * 86400) * 1000)

    with session_scope() as s:
        data = load_pair_data(s, settings.exchange, universe, since_ms=since_ms)
        btc = load_price_series(s, settings.exchange, "spot", "BTC/USDT")
    if not data:
        raise SystemExit("aucune donnee : lancer make backfill")
    log.info("data_loaded", pairs=len(data), fundings=sum(len(d.funding) for d in data.values()))

    result = run_backtest(data, params, capital, btc)
    grid = [] if args.no_grid else run_grid(data, params, capital, btc)

    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-funding-arb"
    out_dir = settings.data_dir / "backtests" / run_id
    report = render_report(result, grid, run_id, settings.exchange, len(data), out_dir)
    summary = result.summary()
    (out_dir / "summary.json").write_text(
        json.dumps({"summary": summary, "grid": grid, "params": params.model_dump()}, indent=2)
    )
    with session_scope() as s:
        s.add(
            BacktestRun(
                run_id=run_id,
                engine="funding_arb",
                strategy="funding_arb",
                params_json=json.dumps(params.model_dump()),
                metrics_json=json.dumps({**summary, "grid": grid}),
                report_path=str(report.relative_to(settings.data_dir.parent)),
            )
        )
    rounded = {k: round(v, 4) if isinstance(v, float) else v for k, v in summary.items()}
    log.info("done", report=str(report), **rounded)


if __name__ == "__main__":
    main()
