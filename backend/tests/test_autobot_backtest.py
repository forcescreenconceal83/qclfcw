# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backtest d'AutoCryptoBot : pas de look-ahead, frais, ordres limite touches, walk-forward."""

from __future__ import annotations

import pytest

from app.backtest.autobot import (
    AutobotBacktestResult,
    daily_from_hourly,
    hold_equity,
    run_autobot_backtest,
    walk_forward,
)
from app.backtest.metrics import compute_metrics
from app.strategies.autobot import AutobotParams
from app.strategies.spot_advisor import Candle

HOUR = 3_600_000
DAY = 86_400_000
T0 = 1_700_006_400_000 // DAY * DAY


def series(start: float, growth_per_hour: float, days: int) -> list[Candle]:
    out = []
    price = start
    for i in range(days * 24):
        nxt = price * growth_per_hour
        out.append(
            Candle(T0 + i * HOUR, price, max(price, nxt) * 1.002, min(price, nxt) * 0.998, nxt)
        )
        price = nxt
    return out


def test_daily_aggregation() -> None:
    d = daily_from_hourly(series(100.0, 1.001, 3))
    assert len(d) == 3 and d[0].ts == T0 and d[1].open == pytest.approx(d[0].close)


def test_uptrend_is_bought_downtrend_is_not_and_fees_counted() -> None:
    data = {"UP": series(100.0, 1.0008, 260), "DOWN": series(100.0, 0.9992, 260)}
    start = T0 + 120 * DAY
    r = run_autobot_backtest(data, AutobotParams(), 216.0, variant="journalier", start_ts=start)
    assert r.equity[-1] > r.equity[0]
    assert r.rules.get("entry", 0) >= 1
    assert r.n_orders > 0
    # meme test au marche : des frais sont payes
    taker = AutobotParams(use_limit_orders=False)
    r2 = run_autobot_backtest(data, taker, 216.0, variant="horaire", start_ts=start)
    assert r2.n_orders > 0


def test_no_look_ahead_future_crash_does_not_change_past_equity() -> None:
    base = {"UP": series(100.0, 1.0008, 200)}
    crash = {"UP": base["UP"][: 180 * 24] + series(10.0, 0.99, 20)}
    start = T0 + 110 * DAY
    a = run_autobot_backtest(base, AutobotParams(), 216.0, variant="horaire", start_ts=start)
    b = run_autobot_backtest(crash, AutobotParams(), 216.0, variant="horaire", start_ts=start)
    k = 60  # jours avant le changement de serie
    assert a.equity[:k] == pytest.approx(b.equity[:k])


def test_hold_and_walk_forward_verdict() -> None:
    days = [T0 + i * DAY for i in range(400)]
    rising = AutobotBacktestResult(
        "horaire",
        days,
        [100 * 1.002**i for i in range(400)],
        compute_metrics([100 * 1.002**i for i in range(400)]),
    )
    flat = AutobotBacktestResult("journalier", days, [100.0] * 400, compute_metrics([100.0] * 400))
    btc = [100 * 1.001**i for i in range(400)]
    wf = walk_forward({"journalier": flat, "horaire": rising}, btc, train_days=180, test_days=90)
    assert all(w["variant"] == "horaire" for w in wf["windows"])
    assert wf["criterion_passed"] is True and wf["verdict"] == "avantage mesure"
    loser = walk_forward({"journalier": flat}, btc, train_days=180, test_days=90)
    assert loser["criterion_passed"] is False
    h = hold_equity({"UP": series(100.0, 1.001, 10)}, [T0 + DAY], 100.0, 0.0)
    assert h and h[0] == pytest.approx(100.0)
