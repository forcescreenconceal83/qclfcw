# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from app.strategies.funding_arb import (
    FundingArbParams,
    OpenPosition,
    PairSnapshot,
    Portfolio,
    annualize,
    entry_signals,
    evaluate,
    exit_signals,
    fee_drag_annualized,
    liquidation_distance,
    liquidation_price,
    mean_annualized,
    notional_per_leg,
    round_trip_cost,
    window_size,
)

P = FundingArbParams()


def snap(
    pair: str, rate: float, n: int = 30, spot: float = 100.0, perp: float = 100.0
) -> PairSnapshot:
    return PairSnapshot(pair, tuple([rate] * n), 8.0, spot, perp)


def test_annualize_8h() -> None:
    # 0.01 % par 8 h = 3 fundings/jour -> 10.95 % par an
    assert abs(annualize(0.0001, 8.0) - 0.1095) < 1e-6


def test_window_size() -> None:
    assert window_size(7, 8.0) == 21
    assert window_size(3, 8.0) == 9
    assert window_size(7, 4.0) == 42


def test_mean_annualized_requires_history() -> None:
    assert mean_annualized((0.001,) * 5, 8.0, 7) is None
    assert mean_annualized((0.001,) * 21, 8.0, 7) is not None


def test_round_trip_cost_and_drag() -> None:
    # 4 legs x (0.055 % + 0.05 %) = 0.42 %
    assert abs(round_trip_cost(P) - 0.0042) < 1e-9
    # amorti sur 30 jours : 0.42 % * 365/30 = 5.11 % annualise
    assert abs(fee_drag_annualized(P) - 0.0511) < 1e-6


def test_liquidation_distance_1x_short() -> None:
    liq = liquidation_price(100.0, 1.0, 0.005)
    assert abs(liq - 199.5) < 1e-9
    pos = OpenPosition("X", 100.0, 100.0, 1.0, 0, 100.0)
    assert liquidation_distance(pos, 100.0, P) > 0.99
    # prix x1.6 : distance ~ 24.7 % < 25 % -> sortie
    assert liquidation_distance(pos, 160.0, P) < P.liq_min


def test_notional_per_leg_1x() -> None:
    # 20 % de 10 000 = 2 000 immobilises, soit 1 000 spot + 1 000 marge
    assert abs(notional_per_leg(10_000.0, P) - 1000.0) < 1e-9


def test_entry_when_funding_above_threshold() -> None:
    # 0.05 % / 8 h = 54.75 % annualise, largement > 15 % + drag
    snaps = {"A": snap("A", 0.0005), "B": snap("B", 0.00001)}
    pf = Portfolio(capital=10_000.0, cash=10_000.0)
    sigs = entry_signals(snaps, pf, P)
    assert [s.pair for s in sigs] == ["A"]
    assert sigs[0].reason == "funding_high"
    assert sigs[0].metrics["net_annualized"] > P.entry_threshold


def test_entry_respects_max_pairs_and_ranks_by_funding() -> None:
    snaps = {f"P{i}": snap(f"P{i}", 0.0003 + i * 0.0001) for i in range(8)}
    pf = Portfolio(capital=10_000.0, cash=10_000.0)
    sigs = entry_signals(snaps, pf, P)
    assert len(sigs) == P.max_pairs
    assert sigs[0].pair == "P7"


def test_entry_blocked_without_cash() -> None:
    snaps = {"A": snap("A", 0.0005)}
    pf = Portfolio(capital=10_000.0, cash=500.0)
    assert entry_signals(snaps, pf, P) == []


def test_exit_when_funding_low() -> None:
    pos = OpenPosition("A", 100.0, 100.0, 10.0, 0, 1000.0)
    pf = Portfolio(capital=10_000.0, cash=8_000.0, positions={"A": pos})
    snaps = {"A": snap("A", 0.0)}
    sigs = exit_signals(snaps, pf, P)
    assert len(sigs) == 1 and sigs[0].reason == "funding_low"


def test_exit_when_liq_distance_low() -> None:
    pos = OpenPosition("A", 100.0, 100.0, 10.0, 0, 1000.0)
    pf = Portfolio(capital=10_000.0, cash=8_000.0, positions={"A": pos})
    snaps = {"A": snap("A", 0.001, spot=170.0, perp=170.0)}
    sigs = exit_signals(snaps, pf, P)
    assert len(sigs) == 1 and sigs[0].reason == "liq_distance"


def test_no_exit_when_funding_still_good() -> None:
    pos = OpenPosition("A", 100.0, 100.0, 10.0, 0, 1000.0)
    pf = Portfolio(capital=10_000.0, cash=8_000.0, positions={"A": pos})
    assert exit_signals({"A": snap("A", 0.0005)}, pf, P) == []


def test_evaluate_rotates_slot() -> None:
    # A sort (funding nul), B entre sur le slot libere alors que max_pairs=1
    p = P.model_copy(update={"max_pairs": 1})
    pos = OpenPosition("A", 100.0, 100.0, 10.0, 0, 1000.0)
    pf = Portfolio(capital=10_000.0, cash=8_000.0, positions={"A": pos})
    sigs = evaluate({"A": snap("A", 0.0), "B": snap("B", 0.0005)}, pf, p)
    assert [(s.action, s.pair) for s in sigs] == [("exit", "A"), ("enter", "B")]


def test_pure_no_mutation() -> None:
    pos = OpenPosition("A", 100.0, 100.0, 10.0, 0, 1000.0)
    positions = {"A": pos}
    pf = Portfolio(capital=10_000.0, cash=8_000.0, positions=positions)
    evaluate({"A": snap("A", 0.0)}, pf, P)
    assert positions == {"A": pos}


def test_no_entry_when_exit_window_already_low() -> None:
    # 7 jours : 21 fundings, les 12 premiers eleves, les 9 derniers nuls
    rates = tuple([0.001] * 12 + [0.0] * 9)
    s = PairSnapshot("A", rates, 8.0, 100.0, 100.0)
    pf = Portfolio(capital=10_000.0, cash=10_000.0)
    assert entry_signals({"A": s}, pf, P) == []
