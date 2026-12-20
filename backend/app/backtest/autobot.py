# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backtest d'AutoCryptoBot (ADR-028). Fonctions pures, aucun I/O.

- Donnees : bougies 1 h spot ; bougies journalieres agregees (UTC) pour les signaux de tendance,
  toujours celles du dernier jour cloture (aucun look-ahead).
- Variantes : "journalier" (une decision par jour, sans tendance horaire) et "horaire" (decision a
  chaque cloture horaire, tendance horaire EMA 20/50).
- Execution a l'heure suivante : stops, sorties et liquidations au marche (frais taker +
  slippage) ; entrees, reequilibrages et prises de profit en ordre limite au prix de cloture,
  sans frais, rempli seulement si l'heure suivante le touche (sinon abandonne).
- Scores IA neutres : aucun historique de convictions ni de sentiment n'existe.
- Walk-forward : sur chaque fenetre, la variante au meilleur Sharpe sur l'apprentissage est
  retenue pour le test suivant ; les rendements de test sont chaines (hors echantillon).
Critere declare avant les runs : Sharpe hors echantillon > 0 ET rendement >= BTC hold sur la
periode de test et dans chaque moitie. Verdict informatif, jamais bloquant (decision du
proprietaire).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.backtest.metrics import PerfMetrics, compute_metrics
from app.strategies.autobot import (
    AssetView,
    AutobotParams,
    BotContext,
    Pocket,
    apply_signals,
    decide,
)
from app.strategies.indicators import ema
from app.strategies.spot_advisor import (
    Candle,
    SpotAdvisorParams,
    TrendSignals,
    trend_signals_series,
)

HOUR = 3_600_000
DAY = 86_400_000
VARIANTS = ("journalier", "horaire")
MARKET_RULES = frozenset({"hard_stop", "stop_loss", "exit"})


@dataclass
class AutobotBacktestResult:
    variant: str
    days: list[int]
    equity: list[float]  # equity a la cloture de chaque jour
    metrics: PerfMetrics
    n_orders: int = 0
    n_unfilled: int = 0
    fees_usd: float = 0.0
    slippage_usd: float = 0.0
    rules: dict[str, int] = field(default_factory=dict)


def daily_from_hourly(bars: list[Candle]) -> list[Candle]:
    by_day: dict[int, list[Candle]] = defaultdict(list)
    for b in bars:
        by_day[b.ts // DAY * DAY].append(b)
    out = []
    for d in sorted(by_day):
        day = by_day[d]
        if len(day) < 20:
            continue
        out.append(
            Candle(d, day[0].open, max(x.high for x in day), min(x.low for x in day), day[-1].close)
        )
    return out


def run_autobot_backtest(
    hourly: dict[str, list[Candle]],
    params: AutobotParams,
    capital: float,
    *,
    variant: str = "horaire",
    start_ts: int | None = None,
    taker_fee: float = 0.0009,
    slippage: float = 0.0005,
) -> AutobotBacktestResult:
    if variant not in VARIANTS:
        raise ValueError(f"variante inconnue : {variant}")
    advisor = SpotAdvisorParams()
    by_ts = {a: {b.ts: b for b in bars} for a, bars in hourly.items()}
    daily_sig: dict[str, dict[int, TrendSignals]] = {}
    hourly_tr: dict[str, dict[int, int | None]] = {}
    for a, bars in hourly.items():
        dbars = daily_from_hourly(bars)
        daily_sig[a] = dict(
            zip((c.ts for c in dbars), trend_signals_series(dbars, advisor), strict=True)
        )
        closes = [b.close for b in bars]
        fast, slow = ema(closes, 20), ema(closes, 50)
        hourly_tr[a] = {
            b.ts: (None if f is None or s is None else (1 if f > s else -1))
            for b, f, s in zip(bars, fast, slow, strict=True)
        }
    hours = sorted({b.ts for bars in hourly.values() for b in bars})
    if start_ts is not None:
        hours = [h for h in hours if h >= start_ts]
    if not hours:
        raise ValueError("aucune bougie a backtester")

    pocket = Pocket(cash_usd=capital, positions={})
    last_close: dict[str, float] = {}
    pending: list[Any] = []
    days: list[int] = []
    equity: list[float] = []
    fees = slip = 0.0
    n_orders = n_unfilled = 0
    rules: dict[str, int] = {}
    for idx, h in enumerate(hours):
        # 1. execution a l'heure h des decisions prises a la cloture precedente
        if pending:
            fills = []
            prices: dict[str, float] = {}
            for s in pending:
                bar = by_ts[s.asset].get(h)
                if bar is None:
                    n_unfilled += 1
                    continue
                if s.rule in MARKET_RULES or s.rule == "liquidation":
                    # prix d'ouverture ; le slippage est deduit par apply_signals
                    fee = s.qty * bar.open * taker_fee
                    fills.append(_refill(s, bar.open, fee, s.qty * bar.open * slippage))
                else:
                    touched = (
                        bar.low <= s.price_usd if s.action == "buy" else bar.high >= s.price_usd
                    )
                    if not touched:
                        n_unfilled += 1
                        continue
                    fills.append(_refill(s, s.price_usd, 0.0, 0.0))
                prices[s.asset] = fills[-1].price_usd
            pocket = apply_signals(pocket, fills, prices, params)
            for f in fills:
                fees += f.est_fee_usd
                slip += f.est_slippage_usd
                rules[f.rule] = rules.get(f.rule, 0) + 1
            n_orders += len(fills)
            pending = []

        # 2. cloture de l'heure h : prix, equity, decision
        for a in hourly:
            bar = by_ts[a].get(h)
            if bar is not None:
                last_close[a] = bar.close
        closing_day = (h + HOUR) % DAY == 0
        if closing_day:
            days.append(h // DAY * DAY)
            equity.append(
                pocket.cash_usd
                + sum(
                    p.qty * last_close.get(a, p.avg_cost_usd) for a, p in pocket.positions.items()
                )
            )
        decide_now = variant == "horaire" or closing_day
        if not decide_now or idx == len(hours) - 1:
            continue
        today = h // DAY * DAY
        views: dict[str, AssetView] = {}
        for a in hourly:
            if a not in last_close or by_ts[a].get(h) is None:
                continue
            # signal journalier du dernier jour cloture a cette heure
            ref_day = today if closing_day else today - DAY
            sig = daily_sig[a].get(ref_day)
            views[a] = AssetView(
                asset=a,
                price_usd=last_close[a],
                daily=sig,
                hourly_trend=hourly_tr[a].get(h) if variant == "horaire" else None,
                spread=None,
            )
        pending = decide(views, pocket, BotContext(use_ai=False), params).signals

    return AutobotBacktestResult(
        variant=variant,
        days=days,
        equity=equity,
        metrics=compute_metrics(equity),
        n_orders=n_orders,
        n_unfilled=n_unfilled,
        fees_usd=fees,
        slippage_usd=slip,
        rules=rules,
    )


def _refill(s: Any, price: float, fee: float, slippage_usd: float) -> Any:
    from dataclasses import replace

    qty = s.qty
    if s.action == "buy":
        qty = s.amount_usd / price
    return replace(
        s,
        price_usd=price,
        qty=qty,
        est_fee_usd=fee,
        est_slippage_usd=slippage_usd,
    )


def hold_equity(
    hourly: dict[str, list[Candle]], days: list[int], capital: float, fee: float
) -> list[float]:
    """Achat a la premiere cloture du premier jour et conservation (reference)."""
    daily = {a: {c.ts: c for c in daily_from_hourly(b)} for a, b in hourly.items()}
    members = [a for a in hourly if days and days[0] in daily[a]]
    if not members:
        return []
    alloc = capital / len(members)
    qty = {a: alloc * (1 - fee) / daily[a][days[0]].close for a in members}
    last = {a: daily[a][days[0]].close for a in members}
    out = []
    for d in days:
        for a in members:
            if d in daily[a]:
                last[a] = daily[a][d].close
        out.append(sum(qty[a] * last[a] for a in members))
    return out


def walk_forward(
    results: dict[str, AutobotBacktestResult],
    btc_equity: list[float],
    train_days: int = 180,
    test_days: int = 90,
) -> dict[str, Any]:
    """Choix de variante sur l'apprentissage, rendements de test chaines (hors echantillon)."""
    ref = next(iter(results.values()))
    n = len(ref.days)
    windows: list[dict[str, Any]] = []
    oos_returns: list[float] = []
    btc_returns: list[float] = []
    start = train_days
    while start + 1 < n:
        end = min(start + test_days, n - 1)
        best = max(
            results,
            key=lambda v: compute_metrics(results[v].equity[start - train_days : start + 1]).sharpe,
        )
        eq = results[best].equity
        test = compute_metrics(eq[start : end + 1])
        btc = compute_metrics(btc_equity[start : end + 1]) if btc_equity else None
        windows.append(
            {
                "train_start": ref.days[start - train_days],
                "test_start": ref.days[start],
                "test_end": ref.days[end],
                "variant": best,
                "test_return": test.total_return,
                "test_sharpe": test.sharpe,
                "btc_return": btc.total_return if btc else None,
            }
        )
        oos_returns += [eq[i + 1] / eq[i] - 1 for i in range(start, end)]
        if btc_equity:
            btc_returns += [btc_equity[i + 1] / btc_equity[i] - 1 for i in range(start, end)]
        start = end
    oos_eq = _chain(oos_returns)
    btc_eq = _chain(btc_returns)
    half = len(oos_eq) // 2
    halves: list[dict[str, float | None]] = []
    beats_each_half = bool(btc_eq)
    for lo, hi in ((0, half + 1), (half, len(oos_eq))):
        m = compute_metrics(oos_eq[lo:hi])
        b = compute_metrics(btc_eq[lo:hi]) if btc_eq else None
        halves.append({"return": m.total_return, "btc_return": b.total_return if b else None})
        if b is None or m.total_return < b.total_return:
            beats_each_half = False
    oos = compute_metrics(oos_eq)
    btc_m = compute_metrics(btc_eq) if btc_eq else None
    passed = (
        oos.sharpe > 0
        and btc_m is not None
        and oos.total_return >= btc_m.total_return
        and beats_each_half
    )
    return {
        "windows": windows,
        "oos": _perf(oos),
        "oos_btc": _perf(btc_m) if btc_m else None,
        "halves": halves,
        "criterion_passed": passed,
        "verdict": "avantage mesure" if passed else "aucun avantage mesure",
    }


def _chain(returns: list[float]) -> list[float]:
    eq = [1.0]
    for r in returns:
        eq.append(eq[-1] * (1 + r))
    return eq


def _perf(m: PerfMetrics) -> dict[str, float | int]:
    return {
        "total_return": m.total_return,
        "annualized_return": m.annualized_return,
        "sharpe": m.sharpe,
        "max_drawdown": m.max_drawdown,
        "days": m.days,
    }
