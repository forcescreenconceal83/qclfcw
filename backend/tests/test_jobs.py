# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.base import EnginePnl
from app.jobs.pnl_daily import upsert_pnl_daily
from app.jobs.sync_engines import run_sync
from app.models import EngineRow, PnlDaily, Position, RiskEvent, StrategyParams
from app.reconcile.compare import compare_positions
from app.reconcile.job import run_reconcile
from app.risk.limits import RiskLimits
from tests.fakes import FakeEngine, ext_position


def test_sync_creates_updates_and_closes(session: Session) -> None:
    eng = FakeEngine("hummingbot")
    eng.set_positions([ext_position("BTC/USDT:USDT", 0.1), ext_position("ETH/USDT:USDT", 1.0)])
    report = run_sync(session, [eng])
    assert report["hummingbot"] == {"status": "running", "created": 2, "updated": 0, "closed": 0}
    row = session.execute(select(EngineRow)).scalar_one()
    assert row.name == "hummingbot" and row.status == "running"
    eng.set_positions([ext_position("BTC/USDT:USDT", 0.2, unreal=5.0)])
    report = run_sync(session, [eng])
    assert report["hummingbot"]["updated"] == 1 and report["hummingbot"]["closed"] == 1
    eth = session.execute(select(Position).where(Position.pair == "ETH/USDT:USDT")).scalar_one()
    assert eth.status == "closed" and eth.exit_reason == "engine_closed"
    btc = session.execute(select(Position).where(Position.pair == "BTC/USDT:USDT")).scalar_one()
    assert btc.qty == 0.2


def test_sync_offline_engine_does_not_touch_positions(session: Session) -> None:
    eng = FakeEngine("hummingbot", status="offline")
    assert run_sync(session, [eng]) == {"hummingbot": {"status": "offline"}}


def test_sync_skips_position_without_inputs(session: Session) -> None:
    eng = FakeEngine("hummingbot")
    p = ext_position("BTC/USDT:USDT", 0.1)
    p.inputs = {}
    eng.set_positions([p])
    report = run_sync(session, [eng])
    assert report["hummingbot"]["created"] == 0


def test_compare_positions() -> None:
    declared = {"A": 1.0, "B": 2.0, "C": 3.0}
    actual = {"A": 1.0, "B": 2.5, "D": 1.0}
    kinds = {d.pair: d.kind for d in compare_positions(declared, actual)}
    assert kinds == {"B": "qty_mismatch", "C": "missing_on_exchange", "D": "unexpected_on_exchange"}
    assert compare_positions({"A": 1.0}, {"A": 1.005}) == []


def test_reconcile_writes_events_and_stops_engine(session: Session) -> None:
    session.add(EngineRow(name="hummingbot", status="running"))
    session.add(
        Position(
            engine="hummingbot",
            strategy="funding_arb",
            pair="BTC/USDT:USDT",
            qty=0.1,
            entry_price=100.0,
            inputs_json="{}",
            opened_at=datetime.now(UTC),
        )
    )
    session.flush()
    report = run_reconcile(session, fetch_actual=lambda _s: {"BTC/USDT:USDT": 0.05})
    assert report["hummingbot"] == {"discrepancies": 1}
    ev = session.execute(select(RiskEvent)).scalar_one()
    assert ev.type == "reconcile_mismatch" and ev.severity == "critical"
    assert session.execute(select(EngineRow)).scalar_one().status == "stopped"


def test_reconcile_uses_risk_tolerance(session: Session) -> None:
    session.add(EngineRow(name="hummingbot", status="running"))
    session.add(
        StrategyParams(
            engine="risk",
            version=1,
            params_json=json.dumps({**RiskLimits().model_dump(), "reconcile_tolerance": 0.10}),
            active=True,
        )
    )
    session.add(
        Position(
            engine="hummingbot",
            strategy="funding_arb",
            pair="BTC/USDT:USDT",
            qty=0.1,
            entry_price=100.0,
            inputs_json="{}",
            opened_at=datetime.now(UTC),
        )
    )
    session.flush()
    # ecart de 5 % : au-dela du 1 % par defaut, sous la tolerance configuree de 10 %
    report = run_reconcile(session, fetch_actual=lambda _s: {"BTC/USDT:USDT": 0.105})
    assert report["hummingbot"] == {"discrepancies": 0}


def test_reconcile_skips_paper_engines(session: Session) -> None:
    session.add(EngineRow(name="core_paper", status="running"))
    session.flush()
    assert run_reconcile(session, fetch_actual=lambda _s: {})["core_paper"] == {"skipped": "paper"}


def test_pnl_daily_equity_delta_and_btc_ref(session: Session) -> None:
    d1, d2 = date(2026, 9, 1), date(2026, 9, 2)
    upsert_pnl_daily(
        session,
        "core_paper",
        d1,
        EnginePnl(equity_usd=9000.0, initial_capital_usd=9000.0),
        100_000.0,
    )
    row2 = upsert_pnl_daily(
        session,
        "core_paper",
        d2,
        EnginePnl(equity_usd=9010.0, initial_capital_usd=9000.0),
        110_000.0,
    )
    session.flush()
    r1 = session.get(PnlDaily, (d1.isoformat(), "core_paper"))
    assert r1 is not None and r1.pnl_net == 0.0 and r1.btc_hold_ref == 9000.0
    assert row2.pnl_net == 10.0
    assert abs(row2.btc_hold_ref - 9900.0) < 1e-6
    # idempotent : recalcul du meme jour
    row2b = upsert_pnl_daily(
        session,
        "core_paper",
        d2,
        EnginePnl(equity_usd=9020.0, initial_capital_usd=9000.0),
        110_000.0,
    )
    assert row2b.pnl_net == 20.0
    assert len(list(session.execute(select(PnlDaily)).scalars())) == 2
