# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Walk-forward Freqtrade : hyperopt sur 12 mois, test sur les 3 mois suivants, fenetre glissante.

Usage : uv run python scripts/freqtrade_walkforward.py --strategy TrendEmaCross
        [--train-months 12] [--test-months 3] [--epochs 40] [--start 2023-10-01] [--end 2026-09-01]
Pre-requis : make ft-download (donnees 1h dans infra/freqtrade/user_data/data/bybit).
Sans Docker : FREQTRADE_BIN=/chemin/vers/freqtrade (venv natif avec TA-Lib).
Sortie : data/backtests/<run_id>/summary.json, ligne backtest_runs (engine=freqtrade).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
from datetime import UTC, date, datetime
from typing import Any

from app.backtest.freqtrade_results import latest_result_file, parse_result_file
from app.core.config import REPO_ROOT, get_settings
from app.core.db import init_db, session_scope
from app.core.logging import configure_logging, get_logger
from app.models import BacktestRun

log = get_logger("freqtrade_walkforward")

FT_IMAGE = "freqtradeorg/freqtrade:stable"
FT_DIR = REPO_ROOT / "infra" / "freqtrade"
USER_DATA = FT_DIR / "user_data"
CONFIG = FT_DIR / "config.dryrun.json"


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    return date(d.year + y, m + 1, 1)


FT_BIN = os.environ.get("FREQTRADE_BIN", "")


def ft(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Lance freqtrade via Docker, ou en natif si FREQTRADE_BIN pointe vers un binaire."""
    if FT_BIN:
        native = [a.replace("/freqtrade/config.dryrun.json", str(CONFIG)) for a in args]
        cmd = [FT_BIN, *native, "--userdir", str(USER_DATA)]
    else:
        cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{USER_DATA}:/freqtrade/user_data",
            "-v",
            f"{CONFIG}:/freqtrade/config.dryrun.json:ro",
            FT_IMAGE,
            *args,
        ]
    log.info("freqtrade_cmd", args=" ".join(args), native=bool(FT_BIN))
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def window_metrics(strategy: str) -> dict[str, Any]:
    latest = latest_result_file(USER_DATA / "backtest_results")
    if latest is None:
        raise RuntimeError("aucun resultat de backtest")
    res = [r for r in parse_result_file(latest) if r.strategy == strategy]
    if not res:
        raise RuntimeError(f"strategie {strategy} absente de {latest}")
    r = res[0]
    return {
        "file": r.file,
        "start": r.start,
        "end": r.end,
        "trades": r.trades,
        "profit_total": r.profit_total,
        "profit_total_abs": r.profit_total_abs,
        "sharpe": r.sharpe,
        "sortino": r.sortino,
        "max_drawdown": r.max_drawdown,
        "winrate": r.winrate,
        "market_change": r.market_change,
    }


# Espaces hyperopt par strategie (une strategie sans parametre "sell" fait echouer hyperopt)
SPACES: dict[str, list[str]] = {
    "TrendEmaCross": ["buy"],
    "TrendDonchian": ["buy", "sell"],
    "NewsSentiment": ["buy", "sell"],
}


def run_window(
    strategy: str, train_start: date, train_end: date, test_end: date, epochs: int
) -> dict[str, Any]:
    params_file = USER_DATA / "strategies" / f"{strategy}.json"
    params_file.unlink(missing_ok=True)
    fmt = "%Y%m%d"
    train_range = f"{train_start.strftime(fmt)}-{train_end.strftime(fmt)}"
    test_range = f"{train_end.strftime(fmt)}-{test_end.strftime(fmt)}"
    hp = ft(
        [
            "hyperopt",
            "--config",
            "/freqtrade/config.dryrun.json",
            "--strategy",
            strategy,
            "--timeframe",
            "1h",
            "--timerange",
            train_range,
            "--epochs",
            str(epochs),
            "--spaces",
            *SPACES.get(strategy, ["buy", "sell"]),
            "--hyperopt-loss",
            "SharpeHyperOptLoss",
            "-j",
            "4",
        ]
    )
    if hp.returncode != 0:
        raise RuntimeError(f"hyperopt failed: {hp.stderr[-1500:]}\n{hp.stdout[-1500:]}")
    params = json.loads(params_file.read_text()) if params_file.exists() else {}
    bt = ft(
        [
            "backtesting",
            "--config",
            "/freqtrade/config.dryrun.json",
            "--strategy",
            strategy,
            "--timeframe",
            "1h",
            "--timerange",
            test_range,
            "--export",
            "trades",
        ]
    )
    if bt.returncode != 0:
        raise RuntimeError(f"backtest failed: {bt.stderr[-1500:]}\n{bt.stdout[-1500:]}")
    m = window_metrics(strategy)
    m["train"] = train_range
    m["test"] = test_range
    m["params"] = params.get("params", params)
    log.info(
        "window_done",
        strategy=strategy,
        test=test_range,
        profit=m["profit_total"],
        sharpe=m["sharpe"],
    )
    return m


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", required=True)
    parser.add_argument("--train-months", type=int, default=12)
    parser.add_argument("--test-months", type=int, default=3)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--start", type=str, default="2023-10-01")
    parser.add_argument("--end", type=str, default="2026-09-01")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    windows: list[dict[str, Any]] = []
    train_start = start
    while True:
        train_end = add_months(train_start, args.train_months)
        test_end = add_months(train_end, args.test_months)
        if test_end > end:
            break
        windows.append(run_window(args.strategy, train_start, train_end, test_end, args.epochs))
        train_start = add_months(train_start, args.test_months)

    if not windows:
        raise SystemExit("aucune fenetre : verifier --start/--end")
    profits = [w["profit_total"] for w in windows]
    market = [w["market_change"] for w in windows]
    compounded = 1.0
    for p in profits:
        compounded *= 1.0 + p
    hold = 1.0
    for m in market:
        hold *= 1.0 + m
    years = len(windows) * args.test_months / 12.0
    summary = {
        "strategy": args.strategy,
        "windows_count": len(windows),
        "train_months": args.train_months,
        "test_months": args.test_months,
        "epochs": args.epochs,
        "oos_total_return": compounded - 1.0,
        "oos_annualized": (compounded ** (1.0 / years) - 1.0) if years > 0 else 0.0,
        "oos_sharpe_mean": statistics.fmean(w["sharpe"] for w in windows),
        "oos_sharpe_median": statistics.median(w["sharpe"] for w in windows),
        "oos_max_drawdown": max(w["max_drawdown"] for w in windows),
        "oos_trades": sum(w["trades"] for w in windows),
        "windows_positive": sum(1 for p in profits if p > 0),
        "market_hold_return": hold - 1.0,
        "beats_hold": compounded > hold,
        "fee": 0.001,
        "verdict": "candidate"
        if (compounded > hold and statistics.fmean(w["sharpe"] for w in windows) > 1.0)
        else "rejected",
    }
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + f"-freqtrade-{args.strategy}"
    out_dir = settings.data_dir / "backtests" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(
        json.dumps({"summary": summary, "windows": windows}, indent=2)
    )
    # copie du dernier fichier de resultats pour trace
    latest = latest_result_file(USER_DATA / "backtest_results")
    if latest is not None:
        shutil.copy(latest, out_dir / latest.name)
    with session_scope() as s:
        s.add(
            BacktestRun(
                run_id=run_id,
                engine="freqtrade",
                strategy=args.strategy,
                params_json=json.dumps(
                    {
                        "train_months": args.train_months,
                        "test_months": args.test_months,
                        "epochs": args.epochs,
                        "start": args.start,
                        "end": args.end,
                    }
                ),
                metrics_json=json.dumps({**summary, "windows": windows}),
                report_path=None,
            )
        )
    log.info("done", run_id=run_id, **{k: v for k, v in summary.items() if not isinstance(v, list)})


if __name__ == "__main__":
    main()
