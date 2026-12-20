# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from datetime import UTC, datetime, timedelta

from app.satellite.rules import (
    CandidateView,
    SatelliteParams,
    SatPosition,
    approval_expired,
    dex_slippage,
    entry_eligible,
    exit_signal,
    position_size_usd,
    slots_available,
)

P = SatelliteParams()
T0 = datetime(2026, 9, 1, tzinfo=UTC)


def pos(**kw: object) -> SatPosition:
    base = {"entry_price": 1.0, "qty": 100.0, "opened_at": T0, "high_water": 1.0, "tp_done": False}
    base.update(kw)
    return SatPosition(**base)  # type: ignore[arg-type]


def test_entry_eligibility() -> None:
    assert entry_eligible(CandidateView(80, True, "approved", True), P) == (True, "ok")
    assert entry_eligible(CandidateView(80, False, "approved", True), P)[1] == "filters_red"
    assert entry_eligible(CandidateView(69, True, "approved", True), P)[1] == "score_below_min"
    assert entry_eligible(CandidateView(80, True, "scored", False), P)[1] == "approval_required"
    assert entry_eligible(CandidateView(None, True, "scored", True), P)[1] == "score_below_min"


def test_sizing_and_slots() -> None:
    assert position_size_usd(10_000.0, P) == 200.0
    assert slots_available(3, P) == 2 and slots_available(7, P) == 0


def test_stop_loss() -> None:
    s = exit_signal(pos(), 0.59, T0 + timedelta(days=1), P)
    assert s is not None and s.reason == "stop_loss" and s.fraction == 1.0
    assert exit_signal(pos(), 0.61, T0 + timedelta(days=1), P) is None


def test_take_profit_partial_then_trailing() -> None:
    s = exit_signal(pos(), 2.0, T0 + timedelta(days=1), P)
    assert (
        s is not None and s.action == "reduce" and s.reason == "take_profit" and s.fraction == 0.5
    )
    # apres TP : trailing 30 % sous le plus haut (3.0 -> 2.1 declenche)
    after = pos(tp_done=True, high_water=3.0)
    assert exit_signal(after, 2.2, T0 + timedelta(days=2), P) is None
    s = exit_signal(after, 2.09, T0 + timedelta(days=2), P)
    assert s is not None and s.reason == "trailing_stop"
    # le plus haut est mis a jour avec le prix courant
    s = exit_signal(pos(tp_done=True, high_water=2.0), 4.0, T0, P)
    assert s is None


def test_time_exit_only_without_tp() -> None:
    s = exit_signal(pos(), 1.1, T0 + timedelta(days=60), P)
    assert s is not None and s.reason == "time_exit"
    assert exit_signal(pos(tp_done=True, high_water=2.5), 2.4, T0 + timedelta(days=90), P) is None


def test_filter_red_forces_exit() -> None:
    s = exit_signal(pos(filters_passed_now=False), 1.5, T0, P)
    assert s is not None and s.reason == "filter_red"


def test_approval_expiry_and_slippage() -> None:
    assert approval_expired(T0, T0 + timedelta(hours=1))
    assert not approval_expired(T0 + timedelta(hours=1), T0)
    assert not approval_expired(None, T0)
    assert dex_slippage(200.0, 1_000_000.0, 0.03) == 0.0002
    assert dex_slippage(200.0, None, 0.03) == 0.03
    assert dex_slippage(50_000.0, 100_000.0, 0.03) == 0.03
