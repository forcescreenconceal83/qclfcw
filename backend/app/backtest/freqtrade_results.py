# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Lecture des resultats de backtest Freqtrade (user_data/backtest_results, json ou zip)."""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class FreqtradeResult:
    strategy: str
    file: str
    start: str
    end: str
    trades: int
    profit_total: float  # fraction
    profit_total_abs: float
    sharpe: float
    sortino: float
    max_drawdown: float  # fraction, positif
    winrate: float
    market_change: float  # buy and hold moyen des paires, fraction
    raw: dict[str, Any]


def _load_json_any(path: Path) -> dict[str, Any]:
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            names = [
                n for n in z.namelist() if n.endswith(".json") and not n.endswith(".meta.json")
            ]
            if not names:
                raise FileNotFoundError(f"aucun json dans {path}")
            data: dict[str, Any] = json.loads(z.read(names[0]))
            return data
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


def parse_result_file(path: Path) -> list[FreqtradeResult]:
    data = _load_json_any(path)
    out: list[FreqtradeResult] = []
    for name, s in (data.get("strategy") or {}).items():
        out.append(
            FreqtradeResult(
                strategy=name,
                file=path.name,
                start=str(s.get("backtest_start", "")),
                end=str(s.get("backtest_end", "")),
                trades=int(s.get("total_trades", 0)),
                profit_total=float(s.get("profit_total", 0.0)),
                profit_total_abs=float(s.get("profit_total_abs", 0.0)),
                sharpe=float(s.get("sharpe", 0.0) or 0.0),
                sortino=float(s.get("sortino", 0.0) or 0.0),
                max_drawdown=float(
                    s.get("max_drawdown_account", s.get("max_relative_drawdown", 0.0)) or 0.0
                ),
                winrate=float(s.get("winrate", 0.0) or 0.0),
                market_change=float(s.get("market_change", 0.0) or 0.0),
                raw={
                    k: s.get(k)
                    for k in (
                        "profit_mean",
                        "profit_factor",
                        "expectancy",
                        "calmar",
                        "holding_avg",
                        "wins",
                        "losses",
                        "draws",
                        "stake_currency",
                        "starting_balance",
                        "final_balance",
                    )
                },
            )
        )
    return out


def latest_result_file(results_dir: Path) -> Path | None:
    marker = results_dir / ".last_result.json"
    if marker.exists():
        name = str(json.loads(marker.read_text()).get("latest_backtest") or "")
        if name and (results_dir / name).exists():
            return results_dir / name
    files = sorted(
        [p for p in results_dir.glob("backtest-result-*") if p.suffix in {".json", ".zip"}],
        key=lambda p: p.stat().st_mtime,
    )
    return files[-1] if files else None


def list_results(results_dir: Path) -> list[FreqtradeResult]:
    out: list[FreqtradeResult] = []
    if not results_dir.exists():
        return out
    for p in sorted(results_dir.glob("backtest-result-*")):
        if p.suffix not in {".json", ".zip"} or p.name.endswith(".meta.json"):
            continue
        try:
            out.extend(parse_result_file(p))
        except (ValueError, KeyError, FileNotFoundError, zipfile.BadZipFile):
            continue
    return out
