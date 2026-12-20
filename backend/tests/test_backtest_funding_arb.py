# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from app.backtest.funding_arb import FundingPoint, PairData, PriceSeries, run_backtest
from app.backtest.metrics import compute_metrics, max_drawdown, sharpe
from app.strategies.funding_arb import FundingArbParams

H8 = 8 * 3_600_000


def flat_series(n_hours: int, price: float = 100.0, start: int = 0) -> PriceSeries:
    return PriceSeries(ts=[start + i * 3_600_000 for i in range(n_hours)], close=[price] * n_hours)


def pair(name: str, rate: float, n: int, price: float = 100.0) -> PairData:
    return PairData(
        pair=name,
        funding=[FundingPoint(i * H8, rate) for i in range(n)],
        interval_hours=8.0,
        spot=flat_series(n * 8 + 1, price),
        perp=flat_series(n * 8 + 1, price),
    )


def test_metrics_basic() -> None:
    assert max_drawdown([100, 120, 90, 130]) == 90 / 120 - 1
    assert sharpe([0.0, 0.0, 0.0]) == 0.0
    m = compute_metrics([100.0] * 366)
    assert m.total_return == 0.0 and m.days == 365


def test_backtest_no_signal_keeps_capital() -> None:
    data = {"A": pair("A", 0.0, 90)}
    r = run_backtest(data, FundingArbParams(), 10_000.0)
    assert r.trades == []
    assert r.equity[-1] == 10_000.0
    assert r.total_fees == 0.0


def test_backtest_fees_and_funding_accounting() -> None:
    # Funding constant 0.05 % / 8h, prix plats : PnL = funding - frais, base nulle hors slippage
    n = 90  # 30 jours
    p = FundingArbParams(max_pairs=1, slippage=0.0)
    data = {"A": pair("A", 0.0005, n)}
    r = run_backtest(data, p, 10_000.0)
    assert len(r.trades) == 1
    t = r.trades[0]
    # entree apres 21 fundings (7 jours), notionnel 1000 par leg
    assert abs(t.notional - 1000.0) < 1e-6
    fundings_received = n - 21  # ouvert au 21e funding (index 20), encaisse a partir du suivant
    expected_funding = fundings_received * 0.0005 * t.qty * 100.0
    assert abs(t.funding - expected_funding) < 1e-6
    # frais d'entree : 2 legs x taker
    assert abs(t.fees - 2 * 1000.0 * p.taker_fee) < 1e-6
    assert t.basis_pnl == 0.0
    assert abs(r.equity[-1] - (10_000.0 + t.funding - t.fees)) < 1e-6


def test_backtest_exit_on_low_funding_closes_with_exit_fees() -> None:
    n = 90
    rates = [0.0005] * 40 + [0.0] * 50
    d = PairData(
        pair="A",
        funding=[FundingPoint(i * H8, rates[i]) for i in range(n)],
        interval_hours=8.0,
        spot=flat_series(n * 8 + 1),
        perp=flat_series(n * 8 + 1),
    )
    p = FundingArbParams(max_pairs=1, slippage=0.0)
    r = run_backtest({"A": d}, p, 10_000.0)
    assert len(r.trades) == 1
    t = r.trades[0]
    assert t.closed_ts is not None and t.exit_reason == "funding_low"
    # frais : 4 legs
    assert abs(t.fees - 4 * 1000.0 * p.taker_fee) < 1e-6
    assert abs(r.equity[-1] - (10_000.0 + t.pnl_net)) < 1e-6


def test_slippage_reduces_basis_pnl() -> None:
    n = 90
    rates = [0.0005] * 40 + [0.0] * 50
    d = PairData(
        pair="A",
        funding=[FundingPoint(i * H8, rates[i]) for i in range(n)],
        interval_hours=8.0,
        spot=flat_series(n * 8 + 1),
        perp=flat_series(n * 8 + 1),
    )
    p = FundingArbParams(max_pairs=1, slippage=0.001)
    r = run_backtest({"A": d}, p, 10_000.0)
    t = r.trades[0]
    # 4 legs x 0.1 % de slippage sur ~1000 de notionnel = ~4 USD perdus en base
    assert -4.5 < t.basis_pnl < -3.5
