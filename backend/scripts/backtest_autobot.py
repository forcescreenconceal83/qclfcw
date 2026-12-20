# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backtest walk-forward d'AutoCryptoBot (ADR-028) sur l'historique spot stocke.

Donnees : bougies 1 h spot de `make backfill` (univers data/pairs.json). Capital 200 EUR (~216 USD).
Variantes journaliere et horaire, puis walk-forward 180 j d'apprentissage / 90 j de test.
Scores IA neutres (aucun historique). Frais taker 0,09 % + slippage 0,05 % au marche, ordres
limite sans frais seulement s'ils sont touches.
Usage : uv run python scripts/backtest_autobot.py [--capital 216] [--days 730]
Sortie : data/backtests/<run_id>/summary.json et une ligne dans backtest_runs (engine autobot).
Verdict informatif, jamais bloquant (decision du proprietaire).
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime

from sqlalchemy import select

from app.backtest.autobot import (
    DAY,
    VARIANTS,
    hold_equity,
    run_autobot_backtest,
    walk_forward,
)
from app.backtest.metrics import compute_metrics
from app.core.config import get_settings
from app.core.db import init_db, session_scope
from app.core.logging import configure_logging, get_logger
from app.models import BacktestRun, Ohlcv
from app.strategies.autobot import AutobotParams
from app.strategies.spot_advisor import Candle
from scripts._common import load_pairs

log = get_logger("backtest_autobot")


def load_hourly(days: int) -> dict[str, list[Candle]]:
    settings = get_settings()
    since = datetime.fromtimestamp(time.time() - days * 86400, tz=UTC)
    out: dict[str, list[Candle]] = {}
    with session_scope() as s:
        for u in load_pairs():
            rows = s.execute(
                select(Ohlcv.ts, Ohlcv.open, Ohlcv.high, Ohlcv.low, Ohlcv.close)
                .where(
                    Ohlcv.exchange == settings.exchange,
                    Ohlcv.market == "spot",
                    Ohlcv.pair == u["spot"],
                    Ohlcv.timeframe == "1h",
                    Ohlcv.ts >= since,
                )
                .order_by(Ohlcv.ts)
            ).all()
            bars = [
                Candle(
                    int((ts if ts.tzinfo else ts.replace(tzinfo=UTC)).timestamp() * 1000),
                    float(o),
                    float(h),
                    float(lo),
                    float(c),
                )
                for ts, o, h, lo, c in rows
            ]
            if len(bars) > 150 * 24:
                out[str(u["base"])] = bars
    if not out:
        raise SystemExit("aucune donnee : lancer make backfill")
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capital", type=float, default=216.0)
    parser.add_argument("--days", type=int, default=730)
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    params = AutobotParams()
    hourly = load_hourly(args.days)
    first = min(b[0].ts for b in hourly.values())
    start_ts = (first // DAY + 101) * DAY  # 100 jours de chauffe pour le regime EMA 100
    log.info("data_loaded", assets=len(hourly), start=datetime.fromtimestamp(start_ts / 1000, UTC))

    results = {}
    for v in VARIANTS:
        t0 = time.time()
        results[v] = run_autobot_backtest(
            hourly, params, args.capital, variant=v, start_ts=start_ts
        )
        log.info(
            "variant_done",
            variant=v,
            seconds=round(time.time() - t0, 1),
            total_return=round(results[v].metrics.total_return, 4),
            sharpe=round(results[v].metrics.sharpe, 3),
            orders=results[v].n_orders,
        )
    days = results["horaire"].days
    btc = hold_equity({"BTC": hourly["BTC"]}, days, args.capital, 0.0009) if "BTC" in hourly else []
    basket = hold_equity(hourly, days, args.capital, 0.0009)
    wf = walk_forward(results, btc)
    summary = {
        "start": datetime.fromtimestamp(days[0] / 1000, UTC).date().isoformat(),
        "end": datetime.fromtimestamp(days[-1] / 1000, UTC).date().isoformat(),
        "capital_usd": args.capital,
        "assets": sorted(hourly),
        "variants": {
            v: {
                "total_return": r.metrics.total_return,
                "annualized_return": r.metrics.annualized_return,
                "sharpe": r.metrics.sharpe,
                "max_drawdown": r.metrics.max_drawdown,
                "orders": r.n_orders,
                "unfilled": r.n_unfilled,
                "fees_usd": r.fees_usd,
                "slippage_usd": r.slippage_usd,
                "rules": r.rules,
            }
            for v, r in results.items()
        },
        "benchmarks": {
            "btc": _m(btc),
            "basket": _m(basket),
        },
        "walk_forward": wf,
        "verdict": wf["verdict"],
        "note": "Scores IA neutres (aucun historique) : l'apport de l'IA se mesure en mode ombre.",
    }
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-autobot"
    out_dir = settings.data_dir / "backtests" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(
        json.dumps(
            {
                "summary": summary,
                "params": params.model_dump(),
                "equity": [
                    {
                        "ts": d,
                        **{v: r.equity[i] for v, r in results.items()},
                        "btc": btc[i] if i < len(btc) else None,
                        "basket": basket[i] if i < len(basket) else None,
                    }
                    for i, d in enumerate(days)
                ],
            },
            indent=2,
        )
    )
    with session_scope() as s:
        s.add(
            BacktestRun(
                run_id=run_id,
                engine="autobot",
                strategy="autocryptobot",
                params_json=json.dumps(params.model_dump()),
                metrics_json=json.dumps(summary),
                report_path=None,
            )
        )
    log.info("done", run_id=run_id, verdict=summary["verdict"], oos=wf["oos"], btc=wf["oos_btc"])


def _m(eq: list[float]) -> dict[str, float] | None:
    if not eq:
        return None
    m = compute_metrics(eq)
    return {"total_return": m.total_return, "sharpe": m.sharpe, "max_drawdown": m.max_drawdown}


if __name__ == "__main__":
    main()
