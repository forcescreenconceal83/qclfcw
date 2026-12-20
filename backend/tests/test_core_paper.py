# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.core_paper import CorePaperEngine
from app.models import Order, Position
from app.risk.killswitch import activate
from app.strategies.funding_arb import FundingArbParams
from tests.fakes import FakeMarketData

UNIVERSE = [
    {"base": "AAA", "perp": "AAA/USDT:USDT", "spot": "AAA/USDT", "funding_interval_hours": 8.0},
    {"base": "BBB", "perp": "BBB/USDT:USDT", "spot": "BBB/USDT", "funding_interval_hours": 8.0},
]
PARAMS = FundingArbParams(slippage=0.0, use_taker=True)


def make_engine(session: Session, market: FakeMarketData) -> CorePaperEngine:
    return CorePaperEngine(market, UNIVERSE, PARAMS, 9_000.0).bind(session)


def high_market() -> FakeMarketData:
    return FakeMarketData(
        rates={"AAA/USDT:USDT": [0.0005] * 30, "BBB/USDT:USDT": [0.0] * 30},
        prices={"AAA/USDT:USDT": 10.0, "AAA/USDT": 10.0, "BBB/USDT:USDT": 5.0, "BBB/USDT": 5.0},
    )


def test_tick_opens_position_with_inputs_and_orders(session: Session) -> None:
    market = high_market()
    eng = make_engine(session, market)
    out = eng.tick()
    session.commit()
    assert out["signals"] == [
        {"action": "enter", "pair": "AAA/USDT:USDT", "reason": "funding_high"}
    ]
    pos = session.execute(select(Position)).scalar_one()
    assert pos.engine == "core_paper" and pos.status == "open"
    inputs = json.loads(pos.inputs_json)
    assert inputs["rule"] == "funding_arb_entry"
    assert inputs["metrics"]["net_annualized"] > 0.15
    assert len(inputs["funding_rates_window"]) == 21
    # notionnel : 20 % de 9000 = 1800 immobilises -> 900 par leg (1x)
    assert abs(pos.qty * pos.entry_price - 900.0) < 1e-6
    orders = list(session.execute(select(Order)).scalars())
    assert {(o.side, o.pair) for o in orders} == {("buy", "AAA/USDT"), ("sell", "AAA/USDT:USDT")}
    assert all(o.position_id == pos.id for o in orders)
    # cash = 9000 - 1800 - frais
    assert abs(eng.cash() - (9000.0 - 1800.0 - pos.fees)) < 1e-6


def test_tick_is_idempotent_and_accrues_funding(session: Session) -> None:
    market = high_market()
    eng = make_engine(session, market)
    eng.tick()
    session.commit()
    out = eng.tick()
    assert out["signals"] == []
    assert out["accrued_funding"] == 0.0
    market.add_funding("AAA/USDT:USDT", 0.001)
    market.add_funding("BBB/USDT:USDT", 0.0)
    out = eng.tick()
    pos = session.execute(select(Position)).scalar_one()
    assert abs(out["accrued_funding"] - 0.001 * pos.qty * 10.0) < 1e-9
    assert abs(pos.funding - 0.001 * pos.qty * 10.0) < 1e-9
    pnl = eng.pnl()
    assert abs(pnl.funding - pos.funding) < 1e-9
    assert abs(pnl.equity_usd - (9000.0 - pos.fees + pos.funding)) < 1e-6


def test_exit_on_low_funding_closes_and_records_pnl(session: Session) -> None:
    market = high_market()
    eng = make_engine(session, market)
    eng.tick()
    session.commit()
    for _ in range(9):
        market.add_funding("AAA/USDT:USDT", 0.0)
        market.add_funding("BBB/USDT:USDT", 0.0)
    out = eng.tick()
    assert out["signals"][0]["action"] == "exit"
    pos = session.execute(select(Position)).scalar_one()
    assert pos.status == "closed" and pos.exit_reason == "funding_low"
    # prix plats, pas de slippage : pnl = funding - 4 legs de frais
    expected = pos.funding - 4 * 900.0 * PARAMS.taker_fee
    assert abs(pos.pnl_net - expected) < 1e-6
    assert eng.positions() == []
    assert abs(eng.cash() - (9000.0 + pos.pnl_net)) < 1e-6


def test_kill_switch_blocks_entries(session: Session) -> None:
    from app.risk.killswitch import entries_allowed

    market = high_market()
    eng = CorePaperEngine(market, UNIVERSE, PARAMS, 9_000.0, entries_allowed).bind(session)
    activate(session, "test")
    out = eng.tick()
    assert out["signals"][0]["action"] == "blocked"
    assert session.execute(select(Position)).scalar_one_or_none() is None


def test_stopped_engine_skips_tick(session: Session) -> None:
    eng = make_engine(session, high_market())
    eng.stop()
    assert eng.tick() == {"skipped": "stopped"}
    assert eng.status().status == "stopped"


def test_reduce_short_partial(session: Session) -> None:
    market = high_market()
    eng = make_engine(session, market)
    eng.tick()
    session.commit()
    eng.reduce_short("AAA/USDT:USDT", 0.5)
    rows = list(session.execute(select(Position).order_by(Position.id)).scalars())
    assert len(rows) == 2
    parent, child = rows
    assert parent.status == "open" and abs(parent.qty * parent.entry_price - 450.0) < 1e-6
    assert child.status == "closed" and child.exit_reason == "risk_reduce"
    assert "reductions" in json.loads(parent.state_json)


def test_liq_distance_exposed(session: Session) -> None:
    market = high_market()
    eng = make_engine(session, market)
    eng.tick()
    p = eng.positions()[0]
    assert p.liq_distance is not None and p.liq_distance > 0.9


def test_tick_stores_marks_in_state(session: Session) -> None:
    market = high_market()
    eng = make_engine(session, market)
    eng.tick()
    session.commit()
    market.price_map["AAA/USDT"] = 11.0
    market.price_map["AAA/USDT:USDT"] = 11.0
    eng.tick()
    st = json.loads(session.execute(select(Position)).scalar_one().state_json)
    assert st["mark_price"] == 11.0 and "liq_distance" in st and "unrealized" in st
