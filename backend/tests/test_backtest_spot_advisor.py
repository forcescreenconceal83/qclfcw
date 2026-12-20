# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Backtest du conseiller spot : execution a l'ouverture suivante, frais, pas de look-ahead."""

from __future__ import annotations

import pytest

from app.backtest.spot_advisor import adopt, fear_greed_by_day, run_advisor_backtest, verdict
from app.strategies.spot_advisor import Candle, SpotAdvisorParams

DAY = 86_400_000
FAST = SpotAdvisorParams(
    ema_fast=3, ema_slow=8, regime_len=15, donchian_entry=10, donchian_exit=5, min_cash_pct=0.0
)


def bars(closes: list[float], start: int = 0) -> list[Candle]:
    out: list[Candle] = []
    prev = closes[0]
    for i, c in enumerate(closes):
        out.append(
            Candle(
                ts=(start + i) * DAY,
                open=prev,
                high=max(prev, c) * 1.001,
                low=min(prev, c) * 0.999,
                close=c,
            )
        )
        prev = c
    return out


def rally_then_crash() -> list[float]:
    return [100.0 * 1.02**i for i in range(60)] + [100.0 * 1.02**59 * 0.97**i for i in range(60)]


def test_trend_rules_cut_losses_in_a_crash() -> None:
    data = {"AAA": bars(rally_then_crash())}
    r = run_advisor_backtest(data, FAST, capital=1000.0, fee=0.0009, slippage=0.0005)
    hold_total = r.benchmarks["basket"].total_return
    assert r.metrics.total_return > hold_total
    assert r.n_trades >= 2
    assert r.fees_usd > 0
    assert r.equity[0] == pytest.approx(1000.0)


def test_fees_reduce_performance() -> None:
    data = {"AAA": bars(rally_then_crash()), "BBB": bars([50.0 + (i % 7) for i in range(120)])}
    free = run_advisor_backtest(data, FAST, capital=1000.0, fee=0.0, slippage=0.0)
    costly = run_advisor_backtest(data, FAST, capital=1000.0, fee=0.01, slippage=0.005)
    assert costly.equity[-1] < free.equity[-1]


def test_no_look_ahead_equity_prefix() -> None:
    closes = rally_then_crash()
    full = run_advisor_backtest({"AAA": bars(closes)}, FAST, capital=1000.0)
    cut = run_advisor_backtest({"AAA": bars(closes[:90])}, FAST, capital=1000.0)
    n = len(cut.equity)
    assert full.equity[:n] == pytest.approx(cut.equity)


ALL_FEATURES = FAST.model_copy(
    update={
        "momentum_filter": True,
        "momentum_days": 10,
        "rsi_veto": True,
        "rsi_len": 5,
        "btc_regime_filter": True,
        "vol_target": True,
        "vol_window": 10,
        "fear_greed_filter": True,
    }
)


def universe(n: int = 120) -> dict[str, list[Candle]]:
    closes = rally_then_crash()[:n]
    wave = [80.0 + 10 * ((i % 23) / 23) + i * 0.3 for i in range(n)]
    btc = [200.0 * 1.01**i if i < 50 else 200.0 * 1.01**49 * 0.99 ** (i - 49) for i in range(n)]
    return {"AAA": bars(closes), "BBB": bars(wave), "BTC": bars(btc)}


def greed_index(n: int = 120) -> dict[int, int]:
    return {i * DAY: 50 + (35 if i % 9 < 3 else 0) for i in range(n)}


def test_fear_greed_by_day_uses_only_published_values() -> None:
    points = {0: 10, DAY: 90, 3 * DAY: 40}
    out = fear_greed_by_day(points, [0, DAY, 2 * DAY, 3 * DAY, 4 * DAY])
    # la valeur horodatee d est publiee a 00:00 UTC du jour d, donc connue a sa cloture
    assert out == {0: 10, DAY: 90, 2 * DAY: 90, 3 * DAY: 40, 4 * DAY: 40}
    # une valeur publiee apres le debut du jour d n'est pas utilisee pour la decision du jour d
    assert fear_greed_by_day({DAY + 1: 99}, [0, DAY]) == {}
    assert fear_greed_by_day({}, [0]) == {}


def test_parse_fear_greed_payload() -> None:
    from scripts.backtest_revolutx_advisor import parse_fear_greed

    payload = {
        "data": [
            {"value": "72", "value_classification": "Greed", "timestamp": "1757721600"},
            {"value": "15", "value_classification": "Extreme Fear", "timestamp": "1757635200"},
        ]
    }
    assert parse_fear_greed(payload) == {1757721600000: 72, 1757635200000: 15}


def test_features_off_match_baseline() -> None:
    data = universe()
    base = run_advisor_backtest(data, FAST, capital=1000.0)
    same = run_advisor_backtest(data, FAST, capital=1000.0, fear_greed=greed_index())
    assert base.equity == pytest.approx(same.equity)


def test_features_change_the_run() -> None:
    data = universe()
    base = run_advisor_backtest(data, FAST, capital=1000.0)
    feat = run_advisor_backtest(data, ALL_FEATURES, capital=1000.0, fear_greed=greed_index())
    assert feat.equity != pytest.approx(base.equity)


FEATURES = ["momentum_filter", "rsi_veto", "btc_regime_filter", "vol_target", "fear_greed_filter"]


def one_feature(name: str) -> SpotAdvisorParams:
    windows = {"momentum_days": 10, "rsi_len": 5, "vol_window": 10, "target_vol": 0.3}
    return FAST.model_copy(update={name: True, **windows})


@pytest.mark.parametrize("name", [*FEATURES, "all"])
def test_no_look_ahead_with_features(name: str) -> None:
    params = ALL_FEATURES if name == "all" else one_feature(name)
    full_data = universe()
    cut_data = {a: bars_[:90] for a, bars_ in full_data.items()}
    full = run_advisor_backtest(full_data, params, capital=1000.0, fear_greed=greed_index())
    cut = run_advisor_backtest(cut_data, params, capital=1000.0, fear_greed=greed_index(90))
    assert full.equity[: len(cut.equity)] == pytest.approx(cut.equity)


@pytest.mark.parametrize("name", ["fear_greed_filter", "all"])
def test_future_fear_greed_does_not_change_past_equity(name: str) -> None:
    params = ALL_FEATURES if name == "all" else one_feature(name)
    data = universe()
    index = greed_index()
    t = 70
    altered = {ts: (95 if ts > t * DAY else v) for ts, v in index.items()}
    a = run_advisor_backtest(data, params, capital=1000.0, fear_greed=index)
    b = run_advisor_backtest(data, params, capital=1000.0, fear_greed=altered)
    # equity du jour j = decisions des jours < j : identique jusqu'au jour t + 1 inclus
    assert a.equity[: t + 2] == pytest.approx(b.equity[: t + 2])
    if name != "all":  # le changement futur a bien un effet (sinon le test ne prouve rien)
        assert a.equity != pytest.approx(b.equity)


def test_adoption_criterion() -> None:
    def s(sharpe: float, h1: float, h2: float, mdd: float) -> dict[str, object]:
        return {
            "sharpe": sharpe,
            "max_drawdown": mdd,
            "periods": [{"total_return": h1}, {"total_return": h2}],
        }

    base = s(0.1, -0.10, -0.05, -0.40)
    assert adopt(base, s(0.2, -0.05, 0.00, -0.44))
    assert not adopt(base, s(0.2, -0.05, 0.00, -0.46))  # drawdown degrade de plus de 5 points
    assert not adopt(base, s(0.1, -0.05, 0.00, -0.30))  # Sharpe non ameliore
    assert not adopt(base, s(0.3, -0.12, 0.10, -0.30))  # premiere moitie degradee
    assert not adopt(base, s(0.3, 0.10, -0.06, -0.30))  # seconde moitie degradee


def test_verdict_labels() -> None:
    assert verdict(sharpe=1.4, total=0.5, basket=0.2, mdd=-0.2, basket_mdd=-0.5) == "positive"
    assert verdict(sharpe=0.3, total=-0.1, basket=-0.4, mdd=-0.2, basket_mdd=-0.6) == "defensive"
    assert verdict(sharpe=0.3, total=-0.5, basket=-0.4, mdd=-0.6, basket_mdd=-0.6) == "negative"
