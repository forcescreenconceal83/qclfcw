# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backtest des regles du conseiller Revolut X sur l'historique spot stocke (ADR-018).

Donnees : bougies 1 h spot Bybit de `make backfill` agregees en journalier (UTC), funding 7 j des
perps du meme univers pour le veto "longs surcharges". Frais taker Revolut X 0,09 % + slippage.
Les 100 premiers jours servent de chauffe aux indicateurs ; les references partent du meme jour.

Usage : uv run python scripts/backtest_revolutx_advisor.py [--capital 10000] [--days 730]
        [--fee 0.0009] [--slippage 0.0005] [--no-funding] [--variants]
Sortie : data/backtests/<run_id>/summary.json et une ligne dans backtest_runs.

--variants : recherche de signaux optionnels. Lance la reference, chaque signal seul (valeurs par
defaut), une valeur de sensibilite par signal (hors critere) et la combinaison des signaux adoptes,
puis ecrit un tableau comparatif dans data/backtests/<run_id>-variants/. Aucune ligne dans
backtest_runs pour les variantes. Le Fear & Greed Index (alternative.me) est telecharge une fois et
mis en cache dans data/fear_greed.json.

Critere d'adoption pre-declare : Sharpe ameliore sur toute la periode ET rendement total ameliore
dans les deux moities ET drawdown maximal pas degrade de plus de 5 points. Sinon rejet.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from app.backtest.data import infer_interval_hours, load_funding
from app.backtest.spot_advisor import adopt, run_advisor_backtest
from app.core.config import get_settings
from app.core.db import init_db, session_scope
from app.core.logging import configure_logging, get_logger
from app.models import BacktestRun, Ohlcv
from app.strategies.funding_arb import annualize
from app.strategies.spot_advisor import Candle, SpotAdvisorParams
from scripts._common import load_pairs

log = get_logger("backtest_revolutx_advisor")
DAY = 86_400_000
FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=0&format=json"

# signal seul, avec les valeurs par defaut des parametres
FEATURES: dict[str, dict[str, Any]] = {
    "momentum": {"momentum_filter": True},
    "rsi": {"rsi_veto": True},
    "btc_regime": {"btc_regime_filter": True},
    "vol_target": {"vol_target": True},
    "fear_greed": {"fear_greed_filter": True},
}
# une seule valeur de sensibilite par signal, affichee a titre informatif (hors critere)
SENSITIVITY: dict[str, dict[str, Any]] = {
    "momentum": {"momentum_filter": True, "momentum_days": 30},
    "rsi": {"rsi_veto": True, "rsi_max": 70.0},
    "vol_target": {"vol_target": True, "target_vol": 0.40},
    "fear_greed": {"fear_greed_filter": True, "fear_greed_max": 70},
}
_THRESHOLDS = {"momentum_days", "rsi_max", "target_vol", "fear_greed_max"}


def daily_candles(rows: list[tuple[datetime, float, float, float, float]]) -> list[Candle]:
    days: dict[int, list[tuple[datetime, float, float, float, float]]] = defaultdict(list)
    for r in rows:
        ts = r[0] if r[0].tzinfo else r[0].replace(tzinfo=UTC)
        days[int(ts.timestamp() * 1000) // DAY * DAY].append(r)
    out: list[Candle] = []
    for d in sorted(days):
        bars = days[d]
        if len(bars) < 20:  # jour incomplet
            continue
        out.append(
            Candle(
                ts=d,
                open=float(bars[0][1]),
                high=max(float(b[2]) for b in bars),
                low=min(float(b[3]) for b in bars),
                close=float(bars[-1][4]),
            )
        )
    return out


def funding_by_day(points: list[Any], days: list[int], window_days: int = 7) -> dict[int, float]:
    """Funding moyen annualise des 7 jours precedant la cloture de chaque jour (sans look-ahead)."""
    if not points:
        return {}
    interval = infer_interval_hours(points)
    out: dict[int, float] = {}
    j0 = 0
    for d in days:
        close = d + DAY
        while j0 < len(points) and points[j0].ts <= close - window_days * DAY:
            j0 += 1
        window = [p.rate for p in points[j0:] if p.ts <= close]
        if window:
            out[d] = annualize(sum(window) / len(window), interval)
    return out


def parse_fear_greed(payload: dict[str, Any]) -> dict[int, int]:
    """Reponse alternative.me -> {horodatage ms (00:00 UTC du jour de publication): valeur}."""
    out: dict[int, int] = {}
    for row in payload.get("data", []):
        ts = int(row["timestamp"]) * 1000 // DAY * DAY
        out[ts] = int(row["value"])
    return out


def load_fear_greed(cache: Path) -> dict[int, int]:
    """Historique complet, telecharge une seule fois puis relu depuis le cache."""
    if not cache.exists():
        resp = httpx.get(FEAR_GREED_URL, timeout=30.0)
        resp.raise_for_status()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(resp.text)
        log.info("fear_greed_downloaded", path=str(cache))
    points = parse_fear_greed(json.loads(cache.read_text()))
    if not points:
        raise SystemExit(f"{cache} ne contient aucune valeur de Fear & Greed")
    return points


def load_data(
    args: argparse.Namespace, params: SpotAdvisorParams
) -> tuple[dict[str, list[Candle]], dict[str, dict[int, float]]]:
    settings = get_settings()
    universe = load_pairs()
    since = datetime.fromtimestamp(time.time() - args.days * 86400, tz=UTC)
    data: dict[str, list[Candle]] = {}
    funding: dict[str, dict[int, float]] = {}
    with session_scope() as s:
        for u in universe:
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
            candles = daily_candles([tuple(r) for r in rows])  # type: ignore[misc]
            if len(candles) <= params.regime_len:
                continue
            data[u["base"]] = candles
            if not args.no_funding:
                pts = load_funding(s, settings.exchange, u["perp"])
                funding[u["base"]] = funding_by_day(pts, [c.ts for c in candles])
    if not data:
        raise SystemExit("aucune donnee : lancer make backfill")
    return data, funding


def _fmt_pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:+.1f} %"


def variant_row(name: str, kind: str, summary: dict[str, Any], decision: str) -> dict[str, Any]:
    halves = summary["periods"]
    return {
        "variant": name,
        "kind": kind,
        "total_return": summary["total_return"],
        "annualized_return": summary["annualized_return"],
        "sharpe": summary["sharpe"],
        "max_drawdown": summary["max_drawdown"],
        "n_trades": summary["n_trades"],
        "fees_usd": summary["fees_usd"],
        "half1_total_return": halves[0]["total_return"] if halves else None,
        "half2_total_return": halves[1]["total_return"] if len(halves) > 1 else None,
        "decision": decision,
    }


def render_table(rows: list[dict[str, Any]]) -> str:
    head = (
        "| Variante | Type | Total | Annualise | Sharpe | Max DD | Trades | Frais $ "
        "| Moitie 1 | Moitie 2 | Decision |"
    )
    lines = [head, "|" + "---|" * 11]
    for r in rows:
        lines.append(
            f"| {r['variant']} | {r['kind']} | {_fmt_pct(r['total_return'])} "
            f"| {_fmt_pct(r['annualized_return'])} | {r['sharpe']:.2f} "
            f"| {_fmt_pct(r['max_drawdown'])} | {r['n_trades']} | {r['fees_usd']:.0f} "
            f"| {_fmt_pct(r['half1_total_return'])} | {_fmt_pct(r['half2_total_return'])} "
            f"| {r['decision']} |"
        )
    return "\n".join(lines)


def run_variants(
    args: argparse.Namespace,
    data: dict[str, list[Candle]],
    funding: dict[str, dict[int, float]],
    start_ts: int,
) -> None:
    settings = get_settings()
    fear_greed = load_fear_greed(settings.data_dir / "fear_greed.json")

    def run(update: dict[str, Any]) -> dict[str, Any]:
        params = SpotAdvisorParams().model_copy(update=update)
        result = run_advisor_backtest(
            data,
            params,
            args.capital,
            fee=args.fee,
            slippage=args.slippage,
            funding=None if args.no_funding else funding,
            start_ts=start_ts,
            fear_greed=fear_greed,
        )
        return result.summary()

    base = run({})
    rows = [variant_row("baseline", "reference", base, "-")]
    adopted: list[str] = []
    for name, update in FEATURES.items():
        summary = run(update)
        ok = adopt(base, summary)
        if ok:
            adopted.append(name)
        rows.append(variant_row(name, "seul", summary, "adopt" if ok else "reject"))
        log.info("variant_done", variant=name, adopt=ok)
    for name, update in SENSITIVITY.items():
        label = name + " " + ",".join(f"{k}={v}" for k, v in update.items() if k in _THRESHOLDS)
        summary = run(update)
        info = "info (" + ("passerait" if adopt(base, summary) else "echouerait") + ")"
        rows.append(variant_row(label, "sensibilite", summary, info))
    if adopted:
        combo: dict[str, Any] = {}
        for name in adopted:
            combo.update(FEATURES[name])
        summary = run(combo)
        ok = adopt(base, summary)
        rows.append(
            variant_row(
                "+".join(adopted), "combinaison adoptee", summary, "adopt" if ok else "reject"
            )
        )
    else:
        combo = {k: v for update in FEATURES.values() for k, v in update.items()}
        summary = run(combo)
        info = "info (" + ("passerait" if adopt(base, summary) else "echouerait") + ")"
        rows.append(variant_row("tous les signaux", "combinaison (aucun adopte)", summary, info))

    table = render_table(rows)
    benchmarks = base["benchmarks"]
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-revolutx-advisor-variants"
    out_dir = settings.data_dir / "backtests" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    header = (
        f"Periode {base['start']} a {base['end']}, {len(data)} actifs, frais {args.fee}, "
        f"slippage {args.slippage}. Panier hold {_fmt_pct(benchmarks['basket']['total_return'])}"
        + (
            f", BTC hold {_fmt_pct(benchmarks['btc']['total_return'])}"
            if "btc" in benchmarks
            else ""
        )
        + ".\nCritere : Sharpe > reference ET total des deux moities > reference ET "
        "max DD >= reference - 5 points.\n\n"
    )
    (out_dir / "variants.md").write_text(header + table + "\n")
    (out_dir / "variants.json").write_text(
        json.dumps({"rows": rows, "adopted": adopted, "benchmarks": benchmarks}, indent=2)
    )
    log.info("variants_done", path=str(out_dir), adopted=adopted)
    # tableau lisible pour l'operateur (sortie de commande, pas un log)
    sys.stdout.write(header + table + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capital", type=float, default=10_000.0)
    parser.add_argument("--days", type=int, default=730)
    parser.add_argument("--fee", type=float, default=0.0009)
    parser.add_argument("--slippage", type=float, default=0.0005)
    parser.add_argument("--no-funding", action="store_true")
    parser.add_argument("--variants", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    params = SpotAdvisorParams()
    data, funding = load_data(args, params)
    first = min(c[0].ts for c in data.values())
    start_ts = first + params.regime_len * DAY
    log.info("data_loaded", assets=len(data), start=datetime.fromtimestamp(start_ts / 1000, UTC))

    if args.variants:
        run_variants(args, data, funding, start_ts)
        return

    result = run_advisor_backtest(
        data,
        params,
        args.capital,
        fee=args.fee,
        slippage=args.slippage,
        funding=None if args.no_funding else funding,
        start_ts=start_ts,
    )
    summary = result.summary()
    summary.update(
        {
            "assets": sorted(data),
            "exchange_data": settings.exchange,
            "fee": args.fee,
            "slippage": args.slippage,
            "funding_veto": not args.no_funding,
            "capital": args.capital,
        }
    )
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-revolutx-advisor"
    out_dir = settings.data_dir / "backtests" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(
        json.dumps(
            {
                "summary": summary,
                "params": params.model_dump(),
                "equity": [
                    {"ts": d, "advisor": e, **{k: v[i] for k, v in result.benchmark_equity.items()}}
                    for i, (d, e) in enumerate(zip(result.days, result.equity, strict=True))
                ],
            },
            indent=2,
        )
    )
    with session_scope() as s:
        s.add(
            BacktestRun(
                run_id=run_id,
                engine="revolutx_advisor",
                strategy="spot_advisor",
                params_json=json.dumps(params.model_dump()),
                metrics_json=json.dumps(summary),
                report_path=None,
            )
        )
    flat = {k: round(v, 4) for k, v in summary.items() if isinstance(v, float)}
    log.info("done", run_id=run_id, verdict=summary["verdict"], **flat)
    log.info("benchmarks", **summary["benchmarks"])


if __name__ == "__main__":
    main()
