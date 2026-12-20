# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regles pures du conseiller spot (page Revolut X). Tests ecrits avant l'implementation."""

from __future__ import annotations

import pytest

from app.strategies.indicators import donchian_state, ema, rate_of_change, realized_vol, rsi
from app.strategies.spot_advisor import (
    AdvisorContext,
    AssetState,
    Candle,
    Holding,
    SpotAdvisorParams,
    TrendSignals,
    Wallet,
    assess,
    recommend,
    trend_signals,
    trend_signals_series,
)

DAY = 86_400_000


def candles_from_closes(closes: list[float]) -> list[Candle]:
    return [
        Candle(ts=i * DAY, open=c, high=c * 1.001, low=c * 0.999, close=c)
        for i, c in enumerate(closes)
    ]


def bull() -> TrendSignals:
    return TrendSignals(ema_trend=1, donchian=1, regime=1, close=100.0, history_days=300)


def bear() -> TrendSignals:
    return TrendSignals(ema_trend=-1, donchian=-1, regime=-1, close=100.0, history_days=300)


def mixed(ema_t: int, don: int, reg: int) -> TrendSignals:
    return TrendSignals(ema_trend=ema_t, donchian=don, regime=reg, close=100.0, history_days=300)


def state(asset: str, trend: TrendSignals | None, price: float = 100.0, **kw: object) -> AssetState:
    return AssetState(asset=asset, price_usd=price, trend=trend, **kw)  # type: ignore[arg-type]


def holding(asset: str, qty: float, cost: float | None = 100.0) -> Holding:
    return Holding(
        asset=asset,
        qty=qty,
        available_qty=qty,
        cost_basis_usd=cost,
        known_qty=qty if cost is not None else 0.0,
    )


OPEN = AdvisorContext(entries_allowed=True)
P = SpotAdvisorParams()


# ---------------------------------------------------------------------------
# Indicateurs


def test_ema_seeds_with_sma_then_smooths() -> None:
    out = ema([1.0, 2.0, 3.0, 4.0], 3)
    assert out[:2] == [None, None]
    assert out[2] == pytest.approx(2.0)
    assert out[3] == pytest.approx(2.0 + 0.5 * (4.0 - 2.0))


def test_donchian_state_breakout_then_breakdown_and_carry() -> None:
    highs = [10.0] * 5 + [12.0, 11.0, 11.0, 7.0, 8.0]
    lows = [9.0] * 5 + [11.0, 10.0, 10.0, 6.0, 7.5]
    closes = [9.5] * 5 + [12.0, 10.5, 10.5, 6.5, 7.8]
    st = donchian_state(highs, lows, closes, entry_len=5, exit_len=3)
    assert st[:5] == [None] * 5
    assert st[5] == 1  # cassure du plus haut des 5 jours precedents
    assert st[6] == 1 and st[7] == 1  # etat conserve dans le canal
    assert st[8] == -1  # cloture sous le plus bas des 3 jours precedents
    assert st[9] == -1


def test_trend_signals_need_regime_history() -> None:
    params = SpotAdvisorParams(ema_fast=3, ema_slow=5, regime_len=10, donchian_entry=5)
    params = params.model_copy(update={"donchian_exit": 3})
    short = candles_from_closes([100.0 + i for i in range(8)])
    sig = trend_signals(short, params)
    assert sig is not None and sig.regime is None
    rising = candles_from_closes([100.0 + i for i in range(30)])
    sig = trend_signals(rising, params)
    assert sig is not None
    assert (sig.ema_trend, sig.donchian, sig.regime) == (1, 1, 1)
    falling = candles_from_closes([130.0 - i for i in range(30)])
    sig = trend_signals(falling, params)
    assert sig is not None
    assert (sig.ema_trend, sig.donchian, sig.regime) == (-1, -1, -1)


def test_series_has_no_look_ahead() -> None:
    params = SpotAdvisorParams(ema_fast=3, ema_slow=5, regime_len=10, donchian_entry=5)
    closes = [100.0 + i for i in range(20)] + [80.0 - i for i in range(20)]
    series = trend_signals_series(candles_from_closes(closes), params)
    for i in (15, 25, 39):
        prefix = trend_signals(candles_from_closes(closes[: i + 1]), params)
        assert series[i] == prefix


# ---------------------------------------------------------------------------
# Evaluation d'un actif


def test_assess_score_and_stance() -> None:
    a = assess(state("BTC", bull()), None, 1000.0, P, OPEN)
    assert a.score == pytest.approx(1.0) and a.stance == "strong_buy"
    assert a.target_weight == pytest.approx(P.max_weight)
    a = assess(state("BTC", mixed(1, 0, 1)), None, 1000.0, P, OPEN)
    assert a.stance == "buy" and a.target_weight == pytest.approx(P.max_weight / 2)
    a = assess(state("BTC", mixed(1, 0, -1)), None, 1000.0, P, OPEN)
    assert a.stance == "hold" and a.target_weight is None
    a = assess(state("BTC", mixed(-1, 1, -1)), None, 1000.0, P, OPEN)
    assert a.stance == "reduce"
    assert a.target_weight == pytest.approx(P.max_weight * P.defensive_fraction)
    a = assess(state("BTC", bear()), None, 1000.0, P, OPEN)
    assert a.stance == "exit" and a.target_weight == 0.0


def test_assess_unknown_without_regime() -> None:
    t = TrendSignals(ema_trend=1, donchian=1, regime=None, close=1.0, history_days=60)
    a = assess(state("NEW", t), None, 1000.0, P, OPEN)
    assert a.score is None and a.stance == "unknown"


def test_sentiment_shifts_score_in_both_mode() -> None:
    both = P.model_copy(update={"sentiment_mode": "both"})
    a = assess(state("BTC", mixed(1, 0, 1), sentiment=0.8), None, 1000.0, both, OPEN)
    assert a.score == pytest.approx(2 / 3 + P.sentiment_weight * 0.8)
    assert "sentiment" in a.components


# ---------------------------------------------------------------------------
# Recommandations


def test_bullish_asset_bought_with_cash_reserve_and_fees() -> None:
    wallet = Wallet(holdings={}, cash_usd=1000.0, cash_total_usd=1000.0)
    advice = recommend({"BTC": state("BTC", bull(), spread=0.002)}, wallet, OPEN, P)
    assert len(advice.recommendations) == 1
    r = advice.recommendations[0]
    assert r.action == "buy" and r.asset == "BTC" and r.rule == "trend_buy"
    assert r.amount_usd == pytest.approx(350.0)  # poids max 35 % du wallet
    assert r.est_fee_usd == pytest.approx(350.0 * P.taker_fee)
    assert r.est_slippage_usd == pytest.approx(350.0 * 0.001)
    assert r.inputs["score"] == pytest.approx(1.0)
    assert r.reasons


def test_budget_respects_min_cash_and_ranks_by_score() -> None:
    wallet = Wallet(holdings={}, cash_usd=500.0, cash_total_usd=500.0)
    assets = {
        "ETH": state("ETH", mixed(1, 0, 1)),
        "BTC": state("BTC", bull()),
        "SOL": state("SOL", bull()),
    }
    advice = recommend(assets, wallet, OPEN, P)
    buys = [r for r in advice.recommendations if r.action == "buy"]
    spent = sum(r.amount_usd for r in buys)
    assert spent <= 500.0 * (1 - P.min_cash_pct) + 1e-6
    assert buys[0].asset in {"BTC", "SOL"}
    assert all(r.amount_usd >= P.min_order_usd for r in buys)


def test_bearish_holding_sold_entirely() -> None:
    wallet = Wallet(holdings={"SOL": holding("SOL", 5.0)}, cash_usd=100.0, cash_total_usd=100.0)
    advice = recommend({"SOL": state("SOL", bear())}, wallet, OPEN, P)
    (r,) = advice.recommendations
    assert r.action == "sell" and r.rule == "trend_exit"
    assert r.qty == pytest.approx(5.0) and r.amount_usd == pytest.approx(500.0)
    assert r.fraction_of_holding == pytest.approx(1.0)


def test_kill_switch_blocks_buys_not_sells() -> None:
    ctx = AdvisorContext(entries_allowed=False)
    wallet = Wallet(holdings={"SOL": holding("SOL", 5.0)}, cash_usd=1000.0, cash_total_usd=1000.0)
    advice = recommend({"SOL": state("SOL", bear()), "BTC": state("BTC", bull())}, wallet, ctx, P)
    assert [r.action for r in advice.recommendations] == ["sell"]
    btc = advice.assessments["BTC"]
    assert any("kill switch" in v.lower() for v in btc.vetoes)


def test_concentration_trimmed_even_when_bullish() -> None:
    wallet = Wallet(holdings={"BTC": holding("BTC", 9.0)}, cash_usd=100.0, cash_total_usd=100.0)
    advice = recommend({"BTC": state("BTC", bull())}, wallet, OPEN, P)
    (r,) = advice.recommendations
    assert r.action == "sell" and r.rule == "concentration"
    assert r.amount_usd == pytest.approx(900.0 - 0.35 * 1000.0)


def test_hard_stop_and_stop_loss() -> None:
    wallet = Wallet(
        holdings={"ADA": holding("ADA", 10.0, cost=100.0)}, cash_usd=900.0, cash_total_usd=900.0
    )
    # -45 % avec tendance haussiere : stop dur quand meme
    advice = recommend({"ADA": state("ADA", bull(), price=55.0)}, wallet, OPEN, P)
    assert advice.recommendations[0].rule == "hard_stop"
    # -30 % avec score negatif (mais pas sortie de tendance) : stop loss
    advice = recommend({"ADA": state("ADA", mixed(-1, 1, -1), price=70.0)}, wallet, OPEN, P)
    assert advice.recommendations[0].rule == "stop_loss"
    # -30 % avec score positif : pas de stop
    advice = recommend({"ADA": state("ADA", mixed(1, 0, 1), price=70.0)}, wallet, OPEN, P)
    assert all(r.rule not in {"stop_loss", "hard_stop"} for r in advice.recommendations)


def test_unknown_cost_basis_disables_stops() -> None:
    wallet = Wallet(
        holdings={"ADA": holding("ADA", 1.0, cost=None)}, cash_usd=900.0, cash_total_usd=900.0
    )
    advice = recommend({"ADA": state("ADA", mixed(-1, 1, -1), price=10.0)}, wallet, OPEN, P)
    assert advice.recommendations == []


def test_vetoes_funding_crowded_and_bad_sentiment() -> None:
    wallet = Wallet(holdings={}, cash_usd=1000.0, cash_total_usd=1000.0)
    assets = {
        "DOGE": state("DOGE", bull(), funding_annualized=0.45),
        "XRP": state("XRP", bull(), sentiment=-0.6),
        "LTC": state("LTC", bull(), tradable=False),
    }
    advice = recommend(assets, wallet, OPEN, P)
    assert advice.recommendations == []
    assert advice.assessments["DOGE"].vetoes and advice.assessments["XRP"].vetoes


def test_satellite_candidate_bought_small() -> None:
    wallet = Wallet(holdings={}, cash_usd=1000.0, cash_total_usd=1000.0)
    advice = recommend({"NEW": state("NEW", None, satellite_approved=True)}, wallet, OPEN, P)
    (r,) = advice.recommendations
    assert r.rule == "satellite_buy" and r.amount_usd == pytest.approx(20.0)


def test_sell_limited_to_available_quantity() -> None:
    h = Holding(asset="SOL", qty=5.0, available_qty=2.0, cost_basis_usd=100.0, known_qty=5.0)
    wallet = Wallet(holdings={"SOL": h}, cash_usd=100.0, cash_total_usd=100.0)
    advice = recommend({"SOL": state("SOL", bear())}, wallet, OPEN, P)
    (r,) = advice.recommendations
    assert r.qty == pytest.approx(2.0)


def apply(wallet: Wallet, assets: dict[str, AssetState], advice_recs: list[object]) -> Wallet:
    holdings = dict(wallet.holdings)
    cash = wallet.cash_usd
    for r in advice_recs:
        price = assets[r.asset].price_usd  # type: ignore[attr-defined]
        h = holdings.get(r.asset)  # type: ignore[attr-defined]
        qty = h.qty if h else 0.0
        if r.action == "buy":  # type: ignore[attr-defined]
            qty += r.amount_usd / price  # type: ignore[attr-defined]
            cash -= r.amount_usd  # type: ignore[attr-defined]
        else:
            qty -= r.qty  # type: ignore[attr-defined]
            cash += r.qty * price  # type: ignore[attr-defined]
        cost = h.cost_basis_usd if h else price
        holdings[r.asset] = Holding(  # type: ignore[attr-defined]
            asset=r.asset,  # type: ignore[attr-defined]
            qty=qty,
            available_qty=qty,
            cost_basis_usd=cost,
            known_qty=qty,
        )
    return Wallet(holdings=holdings, cash_usd=cash, cash_total_usd=cash)


@pytest.mark.parametrize(
    "trends",
    [
        {"BTC": bull(), "ETH": mixed(1, 0, 1), "SOL": bear()},
        {"BTC": mixed(-1, 1, -1), "ETH": bull(), "SOL": mixed(1, 0, 1)},
    ],
)
def test_rules_are_idempotent(trends: dict[str, TrendSignals]) -> None:
    assets = {a: state(a, t) for a, t in trends.items()}
    wallet = Wallet(
        holdings={"BTC": holding("BTC", 6.0), "SOL": holding("SOL", 2.0)},
        cash_usd=300.0,
        cash_total_usd=300.0,
    )
    first = recommend(assets, wallet, OPEN, P)
    assert first.recommendations
    after = apply(wallet, assets, list(first.recommendations))
    second = recommend(assets, after, OPEN, P)
    assert second.recommendations == []


def test_summary_reports_weights() -> None:
    wallet = Wallet(holdings={"BTC": holding("BTC", 2.0)}, cash_usd=800.0, cash_total_usd=800.0)
    advice = recommend({"BTC": state("BTC", mixed(1, 0, -1))}, wallet, OPEN, P)
    assert advice.summary["total_value_usd"] == pytest.approx(1000.0)
    assert advice.summary["cash_weight"] == pytest.approx(0.8)
    assert advice.assessments["BTC"].current_weight == pytest.approx(0.2)


def test_assets_outside_backtested_majors_are_capped() -> None:
    wallet = Wallet(holdings={}, cash_usd=1000.0, cash_total_usd=1000.0)
    advice = recommend({"VTHO": state("VTHO", bull(), major=False)}, wallet, OPEN, P)
    (r,) = advice.recommendations
    assert r.amount_usd == pytest.approx(P.alt_max_weight * 1000.0)
    assert any("majeures" in reason for reason in r.reasons)
    # un alt deja trop lourd est ramene a son plafond
    heavy = Wallet(holdings={"TON": holding("TON", 3.0)}, cash_usd=700.0, cash_total_usd=700.0)
    advice = recommend({"TON": state("TON", bull(), major=False)}, heavy, OPEN, P)
    (r,) = advice.recommendations
    assert r.rule == "concentration"
    assert r.amount_usd == pytest.approx(300.0 - P.alt_max_weight * 1000.0)


def test_thin_revolutx_volume_blocks_buys() -> None:
    wallet = Wallet(holdings={}, cash_usd=1000.0, cash_total_usd=1000.0)
    advice = recommend(
        {"BTC": state("BTC", bull(), volume_24h_usd=P.min_volume_usd / 2)}, wallet, OPEN, P
    )
    assert advice.recommendations == []
    assert any("volume" in v.lower() for v in advice.assessments["BTC"].vetoes)


# ---------------------------------------------------------------------------
# Indicateurs des signaux optionnels (recherche ADR-018)


def test_rsi_wilder_smoothing() -> None:
    out = rsi([1.0, 2.0, 1.0, 2.0, 3.0], 3)
    assert out[:3] == [None, None, None]
    # gains/pertes moyens amorces par la moyenne simple des 3 premieres variations
    assert out[3] == pytest.approx(100 - 100 / (1 + (2 / 3) / (1 / 3)))
    # lissage de Wilder : (moyenne * (n - 1) + variation) / n
    gain, loss = (2 / 3 * 2 + 1) / 3, (1 / 3 * 2 + 0) / 3
    assert out[4] == pytest.approx(100 - 100 / (1 + gain / loss))


def test_rsi_extremes_and_short_history() -> None:
    assert rsi([1.0, 2.0], 14) == [None, None]
    assert rsi([float(i) for i in range(1, 20)], 14)[-1] == pytest.approx(100.0)
    assert rsi([float(20 - i) for i in range(19)], 14)[-1] == pytest.approx(0.0)
    assert rsi([5.0] * 20, 14)[-1] == pytest.approx(50.0)


def test_rate_of_change_and_realized_vol() -> None:
    closes = [100.0, 110.0, 99.0, 108.9]
    roc = rate_of_change(closes, 2)
    assert roc[:2] == [None, None]
    assert roc[2] == pytest.approx(99.0 / 100.0 - 1)
    assert roc[3] == pytest.approx(108.9 / 110.0 - 1)
    vol = realized_vol(closes, 3, periods_per_year=365)
    assert vol[:3] == [None, None, None]
    rets = [0.1, -0.1, 0.1]
    mean = sum(rets) / 3
    std = (sum((r - mean) ** 2 for r in rets) / 2) ** 0.5
    assert vol[3] == pytest.approx(std * 365**0.5)
    assert realized_vol([100.0] * 10, 5)[-1] == pytest.approx(0.0)


def test_series_new_inputs_have_no_look_ahead() -> None:
    params = SpotAdvisorParams(
        ema_fast=3, ema_slow=5, regime_len=10, donchian_entry=5, momentum_days=7, rsi_len=5
    )
    params = params.model_copy(update={"donchian_exit": 3, "vol_window": 6})
    closes = [100.0 + (i % 5) * 3 + i for i in range(25)] + [120.0 - 2 * i for i in range(20)]
    series = trend_signals_series(candles_from_closes(closes), params)
    assert series[6].momentum is None and series[7].momentum is not None
    assert series[4].rsi is None and series[5].rsi is not None
    assert series[5].realized_vol is None and series[6].realized_vol is not None
    for i in (8, 20, 30, 44):
        prefix = trend_signals(candles_from_closes(closes[: i + 1]), params)
        assert prefix is not None
        assert series[i] == prefix
        assert series[i].momentum == pytest.approx(closes[i] / closes[i - 7] - 1)


# ---------------------------------------------------------------------------
# Signaux optionnels : desactives par defaut, effet isole quand actives


def sig(
    momentum: float | None = None, rsi_value: float | None = None, vol: float | None = None
) -> TrendSignals:
    return TrendSignals(
        ema_trend=1,
        donchian=1,
        regime=1,
        close=100.0,
        history_days=300,
        momentum=momentum,
        rsi=rsi_value,
        realized_vol=vol,
    )


def cash(amount: float = 10_000.0) -> Wallet:
    return Wallet(holdings={}, cash_usd=amount, cash_total_usd=amount)


SMALL = SpotAdvisorParams(max_weight=0.2, min_cash_pct=0.0)


def bought(advice: object) -> set[str]:
    return {r.asset for r in advice.recommendations if r.action == "buy"}  # type: ignore[attr-defined]


def test_new_features_disabled_by_default() -> None:
    p = SpotAdvisorParams()
    assert not p.momentum_filter and not p.rsi_veto and not p.btc_regime_filter
    assert not p.vol_target and not p.fear_greed_filter
    assert (p.momentum_days, p.rsi_len, p.rsi_max) == (90, 14, 80.0)
    assert (p.target_vol, p.vol_window, p.fear_greed_max) == (0.60, 60, 80)
    assets = {"BTC": state("BTC", sig(momentum=-0.5, rsi_value=95.0, vol=3.0))}
    ctx = AdvisorContext(entries_allowed=True, btc_regime=-1, fear_greed=95)
    advice = recommend(assets, cash(1000.0), ctx, P)
    (r,) = advice.recommendations
    assert r.amount_usd == pytest.approx(350.0)


def test_momentum_filter_keeps_top_half_only() -> None:
    assets = {
        "AAA": state("AAA", sig(momentum=0.5)),
        "BBB": state("BBB", sig(momentum=0.3)),
        "CCC": state("CCC", sig(momentum=0.1)),
        "DDD": state("DDD", sig(momentum=-0.2)),
        "EEE": state("EEE", sig(momentum=None)),
    }
    off = recommend(assets, cash(), OPEN, SMALL)
    assert bought(off) == {"AAA", "BBB", "CCC", "DDD", "EEE"}
    on = SMALL.model_copy(update={"momentum_filter": True})
    advice = recommend(assets, cash(), OPEN, on)
    assert bought(advice) == {"AAA", "BBB"}
    assert advice.assessments["CCC"].buy_blocks
    assert advice.assessments["EEE"].buy_blocks  # momentum inconnu : pas d'achat de tendance
    assert not advice.assessments["AAA"].buy_blocks


def test_momentum_filter_does_not_block_sells_or_satellite() -> None:
    on = SMALL.model_copy(update={"momentum_filter": True})
    wallet = Wallet(holdings={"SOL": holding("SOL", 5.0)}, cash_usd=1000.0, cash_total_usd=1000.0)
    bear_sol = TrendSignals(
        ema_trend=-1, donchian=-1, regime=-1, close=100.0, history_days=300, momentum=-0.9
    )
    assets = {
        "SOL": state("SOL", bear_sol),
        "TOP": state("TOP", sig(momentum=0.9)),
        "NEW": state("NEW", None, satellite_approved=True),
    }
    advice = recommend(assets, wallet, OPEN, on)
    rules = {r.asset: r.rule for r in advice.recommendations}
    assert rules == {"SOL": "trend_exit", "TOP": "trend_buy", "NEW": "satellite_buy"}


def test_rsi_veto_blocks_overbought_buys() -> None:
    on = P.model_copy(update={"rsi_veto": True})
    assets = {"BTC": state("BTC", sig(rsi_value=85.0)), "ETH": state("ETH", sig(rsi_value=75.0))}
    advice = recommend(assets, cash(1000.0), OPEN, on)
    assert bought(advice) == {"ETH"}
    assert any("RSI" in v for v in advice.assessments["BTC"].vetoes)
    assert bought(recommend(assets, cash(1000.0), OPEN, P)) == {"BTC", "ETH"}


def test_btc_regime_filter_blocks_alt_trend_buys() -> None:
    on = SMALL.model_copy(update={"btc_regime_filter": True})
    assets = {"BTC": state("BTC", sig()), "ETH": state("ETH", sig())}
    bear_btc = AdvisorContext(entries_allowed=True, btc_regime=-1)
    advice = recommend(assets, cash(), bear_btc, on)
    assert bought(advice) == {"BTC"}
    assert advice.assessments["ETH"].buy_blocks
    bull_btc = AdvisorContext(entries_allowed=True, btc_regime=1)
    assert bought(recommend(assets, cash(), bull_btc, on)) == {"BTC", "ETH"}
    unknown = AdvisorContext(entries_allowed=True, btc_regime=None)
    assert bought(recommend(assets, cash(), unknown, on)) == {"BTC", "ETH"}
    assert bought(recommend(assets, cash(), bear_btc, SMALL)) == {"BTC", "ETH"}


def test_vol_target_scales_trend_target() -> None:
    on = P.model_copy(update={"vol_target": True})
    wild = {"BTC": state("BTC", sig(vol=1.2))}
    (r,) = recommend(wild, cash(1000.0), OPEN, on).recommendations
    assert r.amount_usd == pytest.approx(350.0 * 0.60 / 1.2)
    calm = {"BTC": state("BTC", sig(vol=0.3))}
    (r,) = recommend(calm, cash(1000.0), OPEN, on).recommendations
    assert r.amount_usd == pytest.approx(350.0)  # jamais de levier
    (r,) = recommend(wild, cash(1000.0), OPEN, P).recommendations
    assert r.amount_usd == pytest.approx(350.0)


def test_vol_target_rules_stay_idempotent() -> None:
    on = P.model_copy(update={"vol_target": True})
    assets = {"BTC": state("BTC", sig(vol=1.2)), "SOL": state("SOL", bear())}
    wallet = Wallet(holdings={"SOL": holding("SOL", 2.0)}, cash_usd=800.0, cash_total_usd=800.0)
    first = recommend(assets, wallet, OPEN, on)
    assert first.recommendations
    after = apply(wallet, assets, list(first.recommendations))
    assert recommend(assets, after, OPEN, on).recommendations == []


def test_fear_greed_filter_blocks_buys_in_extreme_greed() -> None:
    on = P.model_copy(update={"fear_greed_filter": True})
    wallet = Wallet(holdings={"SOL": holding("SOL", 5.0)}, cash_usd=1000.0, cash_total_usd=1000.0)
    assets = {"SOL": state("SOL", bear()), "BTC": state("BTC", sig())}
    greed = AdvisorContext(entries_allowed=True, fear_greed=85)
    advice = recommend(assets, wallet, greed, on)
    assert [r.action for r in advice.recommendations] == ["sell"]
    assert any("Fear" in v for v in advice.assessments["BTC"].vetoes)
    calm = AdvisorContext(entries_allowed=True, fear_greed=79)
    assert bought(recommend(assets, wallet, calm, on)) == {"BTC"}
    assert bought(recommend(assets, wallet, greed, P)) == {"BTC"}


def test_sentiment_risk_only_never_adds_exposure() -> None:
    # defaut : un sentiment positif n'augmente pas le score, un negatif le baisse
    pos = assess(state("BTC", mixed(1, 0, 1), sentiment=0.8), None, 1000.0, P, OPEN)
    assert pos.score == pytest.approx(2 / 3)
    assert pos.components["sentiment"] == pytest.approx(0.8)
    neg = assess(state("BTC", mixed(1, 0, 1), sentiment=-0.8), None, 1000.0, P, OPEN)
    assert neg.score == pytest.approx(2 / 3 - P.sentiment_weight * 0.8)
    # un sentiment positif n'empeche pas une reduction
    red = assess(state("BTC", mixed(-1, 1, -1), sentiment=1.0), None, 1000.0, P, OPEN)
    assert red.stance == "reduce"


def test_negative_sentiment_on_one_asset_never_reallocates_to_another() -> None:
    # cash limite : sans news, BTC (plus gros volume, liste en premier) est achete avant XRP
    tight = P.model_copy(update={"min_cash_pct": 0.6})  # budget 160 $ : un seul achat complet
    wallet = Wallet(holdings={}, cash_usd=400.0, cash_total_usd=400.0)
    base = {"BTC": state("BTC", bull()), "XRP": state("XRP", bull())}
    before = recommend(base, wallet, OPEN, tight)
    news = {"BTC": state("BTC", bull(), sentiment=-0.3), "XRP": state("XRP", bull(), sentiment=0.9)}
    after = recommend(news, wallet, OPEN, tight)
    assert {r.asset: r.amount_usd for r in before.recommendations} == {"BTC": 140.0, "XRP": 20.0}
    spent_before = {r.asset: r.amount_usd for r in before.recommendations}
    spent_after = {r.asset: r.amount_usd for r in after.recommendations}
    for asset, amount in spent_after.items():
        assert amount <= spent_before.get(asset, 0.0) + 1e-9


def test_opportunity_buy_is_small_and_after_trend_buys() -> None:
    wallet = Wallet(holdings={}, cash_usd=1000.0, cash_total_usd=1000.0)
    assets = {
        "BTC": state("BTC", bull()),
        "ONDO": state("ONDO", bull(), major=False, opportunity=True, opportunity_score=78.0),
    }
    advice = recommend(assets, wallet, OPEN, P)
    rules = [(r.asset, r.rule, r.amount_usd) for r in advice.recommendations]
    assert rules[0][:2] == ("BTC", "trend_buy")
    onde = next(r for r in advice.recommendations if r.asset == "ONDO")
    # tendance forte mais opportunite speculative : 2 %, jamais le plafond alt de 10 %
    assert onde.rule == "opportunity_buy" and onde.amount_usd == pytest.approx(20.0)
    assert "78" in onde.headline
    assert advice.assessments["ONDO"].target_source == "opportunity"


def test_opportunity_blocked_by_vetoes_and_negative_trend() -> None:
    wallet = Wallet(holdings={}, cash_usd=1000.0, cash_total_usd=1000.0)
    ctx = AdvisorContext(entries_allowed=False)
    op = state("ONDO", bull(), major=False, opportunity=True, opportunity_score=80.0)
    assert recommend({"ONDO": op}, wallet, ctx, P).recommendations == []
    weak = state("ONDO", mixed(-1, -1, 1), major=False, opportunity=True, opportunity_score=80.0)
    assert recommend({"ONDO": weak}, wallet, OPEN, P).recommendations == []


def test_opportunity_idempotent_once_held() -> None:
    op = state("ONDO", bull(), major=False, opportunity=True, opportunity_score=80.0)
    wallet = Wallet(holdings={"ONDO": holding("ONDO", 0.2)}, cash_usd=980.0, cash_total_usd=980.0)
    assert recommend({"ONDO": op}, wallet, OPEN, P).recommendations == []
