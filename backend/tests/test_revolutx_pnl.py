# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""PnL Revolut X (prix de revient moyen, frais, gagnants / perdants). Tests avant implementation."""

from __future__ import annotations

import pytest

from app.revolutx.pnl import (
    FilledOrder,
    compute_stats,
    daily_trading_profit,
    fiat_transfers,
    replay,
    staking_rewards,
    transfers_summary,
)

DAY = 86_400_000
RATES = {"USD": 1.0, "USDC": 1.0, "EUR": 1.1}


def order(
    i: int,
    side: str,
    qty: float,
    price: float,
    base: str = "BTC",
    quote: str = "USD",
    fee: float = 0.0,
    fee_currency: str | None = None,
) -> FilledOrder:
    return FilledOrder(
        id=f"o{i}",
        ts=i * DAY,
        base=base,
        quote=quote,
        side=side,
        qty=qty,
        price=price,
        fee=fee,
        fee_currency=fee_currency or quote,
    )


def test_average_cost_and_realized_pnl_with_quote_fees() -> None:
    orders = [
        order(1, "buy", 1.0, 100.0, fee=1.0),
        order(2, "buy", 1.0, 200.0, fee=1.0),
        order(3, "sell", 1.0, 180.0, fee=2.0),
    ]
    trades, lots = replay(orders, RATES)
    # cout moyen = (100 + 1 + 200 + 1) / 2 = 151
    assert trades[2].cost_basis_usd == pytest.approx(151.0)
    assert trades[2].realized_pnl_usd == pytest.approx(180.0 - 2.0 - 151.0)
    assert lots["BTC"].qty == pytest.approx(1.0)
    assert lots["BTC"].cost_usd == pytest.approx(151.0)
    assert trades[0].realized_pnl_usd is None


def test_fee_in_base_reduces_received_quantity() -> None:
    trades, lots = replay([order(1, "buy", 1.0, 100.0, fee=0.01, fee_currency="BTC")], RATES)
    assert lots["BTC"].qty == pytest.approx(0.99)
    assert lots["BTC"].cost_usd == pytest.approx(100.0)
    assert trades[0].fee_usd == pytest.approx(1.0)


def test_quote_currency_converted_to_usd() -> None:
    trades, lots = replay(
        [order(1, "buy", 1.0, 100.0, quote="EUR"), order(2, "sell", 1.0, 120.0, quote="EUR")],
        RATES,
    )
    assert trades[1].realized_pnl_usd == pytest.approx(20.0 * 1.1)
    assert trades[1].value_usd == pytest.approx(132.0)


def test_sell_without_history_is_unmatched() -> None:
    trades, _ = replay(
        [order(1, "buy", 1.0, 100.0), order(2, "sell", 3.0, 150.0)],
        RATES,
    )
    t = trades[1]
    assert t.unmatched_qty == pytest.approx(2.0)
    assert t.realized_pnl_usd == pytest.approx(50.0)  # seule la partie connue compte


def test_unknown_quote_currency_is_skipped() -> None:
    trades, lots = replay([order(1, "buy", 1.0, 100.0, quote="GBP")], RATES)
    assert trades[0].skipped is True
    assert "BTC" not in lots


def test_stats_wins_losses_and_unrealized() -> None:
    orders = [
        order(1, "buy", 2.0, 100.0),
        order(2, "sell", 1.0, 150.0),  # +50
        order(3, "buy", 10.0, 10.0, base="ADA"),
        order(4, "sell", 5.0, 8.0, base="ADA"),  # -10
        order(5, "sell", 1.0, 90.0, fee=1.0),  # -11
    ]
    trades, lots = replay(orders, RATES)
    stats = compute_stats(
        trades,
        lots,
        holdings_qty={"ADA": 8.0, "BTC": 0.0},
        prices_usd={"ADA": 12.0, "BTC": 120.0},
    )
    assert stats["wins"] == 1 and stats["losses"] == 2
    assert stats["win_rate"] == pytest.approx(1 / 3)
    assert stats["realized_pnl_usd"] == pytest.approx(50.0 - 10.0 - 11.0)
    # ADA : 5 connus a 10 $, 3 sans prix de revient
    assert stats["unrealized_pnl_usd"] == pytest.approx(5 * (12.0 - 10.0))
    assert stats["unknown_cost_value_usd"] == pytest.approx(3 * 12.0)
    assert stats["best_trade"]["pnl_usd"] == pytest.approx(50.0)
    assert stats["worst_trade"]["pnl_usd"] == pytest.approx(-11.0)
    assert stats["profit_factor"] == pytest.approx(50.0 / 21.0)
    assert stats["fees_usd"] == pytest.approx(1.0)
    assert stats["n_trades"] == 5
    ada = next(a for a in stats["per_asset"] if a["asset"] == "ADA")
    assert ada["realized_pnl_usd"] == pytest.approx(-10.0)
    assert ada["avg_cost_usd"] == pytest.approx(10.0)


def test_stats_empty_history() -> None:
    stats = compute_stats([], {}, holdings_qty={"BTC": 1.0}, prices_usd={"BTC": 100.0})
    assert stats["n_trades"] == 0 and stats["win_rate"] is None
    assert stats["unknown_cost_value_usd"] == pytest.approx(100.0)


# ---------------------------------------------------------------------------
# Profit de trading journalier (ADR-019)


def closes(values: dict[int, float]) -> dict[int, float]:
    return {d * DAY: v for d, v in values.items()}


def test_daily_profit_marks_to_market_and_matches_realized_plus_unrealized() -> None:
    orders = [
        order(1, "buy", 2.0, 100.0, fee=1.0),  # jour 1
        order(3, "sell", 1.0, 130.0, fee=1.0),  # jour 3
    ]
    prices = {"BTC": closes({1: 105.0, 2: 90.0, 3: 125.0, 4: 140.0})}
    days = daily_trading_profit(orders, prices, {}, start_day=DAY, end_day=4 * DAY)
    by_day = {d.day // DAY: d for d in days}
    # jour 1 : livre 2 x 105 = 210, paye 201 -> +9
    assert by_day[1].profit_usd == pytest.approx(9.0)
    # jour 2 : livre 180 -> -30
    assert by_day[2].profit_usd == pytest.approx(-30.0)
    # jour 3 : livre 125, encaisse 129 -> 125 - 180 + 129 = 74
    assert by_day[3].profit_usd == pytest.approx(74.0)
    assert by_day[4].profit_usd == pytest.approx(15.0)
    trades, lots = replay(orders, RATES)
    realized = sum(t.realized_pnl_usd or 0.0 for t in trades)
    unrealized = lots["BTC"].qty * (140.0 - (lots["BTC"].avg_cost_usd or 0.0))
    assert days[-1].cumulative_usd == pytest.approx(realized + unrealized)
    assert by_day[3].realized_usd == pytest.approx(realized)
    assert sum(d.fees_usd for d in days) == pytest.approx(2.0)


def test_transfers_do_not_create_profit_and_unmatched_sales_are_excluded() -> None:
    # 5 BTC recus (hors trading) puis vente de 3 alors qu'un seul a ete achete
    orders = [order(1, "buy", 1.0, 100.0), order(2, "sell", 3.0, 100.0)]
    prices = {"BTC": closes({1: 100.0, 2: 100.0})}
    days = daily_trading_profit(orders, prices, {}, start_day=DAY, end_day=2 * DAY)
    assert [d.profit_usd for d in days] == pytest.approx([0.0, 0.0])
    assert days[-1].book_value_usd == pytest.approx(0.0)


def test_daily_profit_uses_fx_of_the_day_and_live_price_today() -> None:
    orders = [order(1, "buy", 1.0, 100.0, quote="EUR")]
    prices = {"BTC": closes({1: 120.0})}
    fx = {"EUR": closes({1: 1.1, 2: 1.2})}
    days = daily_trading_profit(
        orders, prices, fx, start_day=DAY, end_day=2 * DAY, live_prices_usd={"BTC": 150.0}
    )
    assert days[0].profit_usd == pytest.approx(120.0 - 110.0)
    assert days[1].profit_usd == pytest.approx(30.0)  # prix courant le dernier jour


def test_days_without_price_carry_last_close() -> None:
    orders = [order(1, "buy", 1.0, 100.0)]
    prices = {"BTC": closes({1: 100.0, 3: 110.0})}
    days = daily_trading_profit(orders, prices, {}, start_day=DAY, end_day=3 * DAY)
    assert [d.profit_usd for d in days] == pytest.approx([0.0, 0.0, 10.0])


TX = [
    {
        "id": "t1",
        "type": "receive",
        "status": "completed",
        "created_date": 1 * DAY,
        "destination": {"amount": "1000.00", "currency": "EUR"},
    },
    {
        "id": "t2",
        "type": "send",
        "status": "completed",
        "created_date": 2 * DAY,
        "source": {"amount": "200.00", "currency": "EUR"},
    },
    {
        "id": "t3",
        "type": "send",
        "status": "completed",
        "created_date": 2 * DAY,
        "source": {"amount": "50.00", "currency": "USD"},
    },
    {
        "id": "t4",
        "type": "receive",
        "status": "failed",
        "created_date": 2 * DAY,
        "destination": {"amount": "999", "currency": "EUR"},
    },
    {
        "id": "t5",
        "type": "reward",
        "status": "completed",
        "created_date": 2 * DAY,
        "destination": {"amount": "0.5", "currency": "SOL"},
    },
    {
        "id": "t6",
        "type": "receive",
        "status": "completed",
        "created_date": 2 * DAY,
        "destination": {"amount": "1", "currency": "BTC"},
    },
    {
        "id": "t7",
        "type": "buy",
        "status": "completed",
        "created_date": 2 * DAY,
        "source": {"amount": "10", "currency": "EUR"},
        "destination": {"amount": "1", "currency": "XCN"},
    },
]


def test_fiat_transfers_and_summary() -> None:
    transfers = fiat_transfers(TX)
    assert [(t.id, t.currency, t.amount) for t in transfers] == [
        ("t1", "EUR", 1000.0),
        ("t2", "EUR", -200.0),
        ("t3", "USD", -50.0),
    ]
    fx = {"EUR": closes({1: 1.1, 2: 1.2})}
    s = transfers_summary(transfers, fx, current_rates={"USD": 1.0, "EUR": 1.3})
    assert s["by_currency"] == {"EUR": pytest.approx(800.0), "USD": pytest.approx(-50.0)}
    assert s["net_usd"] == pytest.approx(1000 * 1.1 - 200 * 1.2 - 50)
    assert s["net_usd_now"] == pytest.approx(800 * 1.3 - 50)
    assert s["deposits_usd"] == pytest.approx(1100.0)
    assert s["withdrawals_usd"] == pytest.approx(290.0)


def test_staking_rewards_sum_by_asset() -> None:
    assert staking_rewards(TX) == {"SOL": pytest.approx(0.5)}


def test_start_day_after_first_order_keeps_true_cumulative() -> None:
    orders = [order(1, "buy", 1.0, 100.0)]
    prices = {"BTC": closes({1: 110.0, 2: 120.0})}
    days = daily_trading_profit(orders, prices, {}, start_day=2 * DAY, end_day=2 * DAY)
    (d,) = days
    assert d.profit_usd == pytest.approx(10.0)
    assert d.cumulative_usd == pytest.approx(20.0)
