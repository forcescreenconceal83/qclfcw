# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import notify
from app.engines.base import EnginePnl
from app.engines.core_paper import CorePaperEngine
from app.models import EngineRow, PnlDaily, Position, RiskEvent
from app.risk import killswitch
from app.risk.limits import (
    RiskLimits,
    check_daily_drawdown,
    check_liq_distances,
    check_satellite_drawdown,
)
from app.risk.monitor import run_monitor
from app.strategies.funding_arb import FundingArbParams
from tests.fakes import FakeEngine, FakeMarketData
from tests.test_core_paper import UNIVERSE, high_market

L = RiskLimits()


def test_check_daily_drawdown() -> None:
    assert check_daily_drawdown(9600.0, 10_000.0, L) is None
    chk = check_daily_drawdown(9490.0, 10_000.0, L)
    assert chk is not None and chk.action == "kill_switch" and chk.severity == "critical"
    assert check_daily_drawdown(100.0, 0.0, L) is None


def test_check_liq_distances() -> None:
    out = check_liq_distances({"A": 0.5, "B": 0.19}, L, "core_paper")
    assert [c.pair for c in out] == ["B"] and out[0].action == "reduce_short"


def test_check_satellite_drawdown() -> None:
    assert check_satellite_drawdown(800.0, 1000.0, L) is None
    chk = check_satellite_drawdown(690.0, 1000.0, L)
    assert chk is not None and chk.action == "stop_engine"


def _core(session: Session, market: FakeMarketData) -> CorePaperEngine:
    return CorePaperEngine(
        market, UNIVERSE, FundingArbParams(slippage=0.0), 9_000.0, killswitch.entries_allowed
    ).bind(session)


def test_monitor_drawdown_triggers_killswitch_and_notification(session: Session) -> None:
    fake = notify.NullNotifier()
    notify.set_notifier(fake)
    market = high_market()
    core = _core(session, market)
    core.tick()
    session.commit()
    now = datetime(2026, 9, 13, 10, tzinfo=UTC)
    report = run_monitor(session, core, [], now=now)
    assert report["actions"] == []
    # Delta neutre : un mouvement commun spot/perp ne cree pas de drawdown. On simule une
    # dislocation de base : perp +55 % sans le spot -> le short perd 495 USD (5,5 % de 9 000).
    market.price_map["AAA/USDT:USDT"] = 15.5
    core._refresh_prices()
    report = run_monitor(session, core, [], now=now)
    assert "kill_switch" in report["actions"]
    assert killswitch.get_state(session).kill_switch_active is True
    ev = session.execute(select(RiskEvent).where(RiskEvent.type == "daily_drawdown")).scalar_one()
    assert ev.action == "kill_switch"
    assert any("KILL SWITCH ACTIVE" in t for t in fake.sent)
    # entree bloquee ensuite
    market.price_map["AAA/USDT:USDT"] = 10.0
    market.rates["BBB/USDT:USDT"] = [0.001] * 30
    out = core.tick()
    assert any(s["action"] == "blocked" for s in out["signals"])
    notify.set_notifier(None)


def test_monitor_liq_distance_reduces_short(session: Session) -> None:
    notify.set_notifier(notify.NullNotifier())
    market = high_market()
    core = _core(session, market)
    core.tick()
    session.commit()
    # perp x1.7 : distance de liquidation ~17 % < 20 %
    market.price_map["AAA/USDT:USDT"] = 17.0
    market.price_map["AAA/USDT"] = 17.0
    core._refresh_prices()
    # equity de depart memorisee avant le mouvement pour ne pas declencher le DD
    st = killswitch.get_state(session)
    st.day_start_date = "2026-09-13"
    st.day_start_equity = core.pnl().equity_usd
    report = run_monitor(session, core, [], now=datetime(2026, 9, 13, 10, tzinfo=UTC))
    assert report["actions"] == ["reduce_short:AAA/USDT:USDT"]
    rows = list(session.execute(select(Position).order_by(Position.id)).scalars())
    assert rows[0].status == "open" and abs(rows[0].qty - 45.0) < 1e-9
    assert rows[1].exit_reason == "risk_reduce"
    ev = session.execute(select(RiskEvent).where(RiskEvent.type == "liq_distance")).scalar_one()
    assert ev.severity == "warning"
    notify.set_notifier(None)


def test_monitor_satellite_drawdown_stops_engine(session: Session) -> None:
    notify.set_notifier(notify.NullNotifier())
    session.add(EngineRow(name="satellite", status="running"))
    session.add(PnlDaily(date="2026-08-01", engine="satellite", equity=1000.0))
    session.add(PnlDaily(date="2026-09-12", engine="satellite", equity=650.0))
    session.flush()
    core = _core(session, high_market())
    report = run_monitor(session, core, [], now=datetime(2026, 9, 13, 10, tzinfo=UTC))
    assert "stop_satellite" in report["actions"]
    row = session.execute(select(EngineRow).where(EngineRow.name == "satellite")).scalar_one()
    assert row.status == "stopped"
    notify.set_notifier(None)


def test_killswitch_api(client: TestClient) -> None:
    notify.set_notifier(notify.NullNotifier())
    assert client.get("/risk/killswitch").json()["active"] is False
    r = client.post("/risk/killswitch", json={"active": True, "reason": "test manuel"})
    assert r.json()["active"] is True and r.json()["reason"] == "test manuel"
    events = client.get("/risk/events").json()
    assert events[0]["type"] == "kill_switch_manual"
    r = client.post("/risk/killswitch", json={"active": False})
    assert r.json()["active"] is False
    assert client.get("/risk/limits").json()["daily_drawdown_max"] == 0.05
    notify.set_notifier(None)


class _FlakyEngine(FakeEngine):
    """Moteur externe dont la lecture d'equity peut devenir inexploitable."""

    def __init__(self) -> None:
        super().__init__("freqtrade")
        self.reading = EnginePnl(equity_usd=1000.0)

    def pnl(self) -> EnginePnl:
        return self.reading


def test_monitor_ignores_unreliable_or_offline_engine_readings(session: Session) -> None:
    notify.set_notifier(notify.NullNotifier())
    market = high_market()
    core = _core(session, market)
    core.tick()
    session.commit()
    now = datetime(2026, 9, 13, 10, tzinfo=UTC)
    ft = _FlakyEngine()
    report = run_monitor(session, core, [ft], now=now)
    start = report["day_start"]
    assert report["actions"] == []
    # panne de prix : Freqtrade valorise ses positions a 0 (1000 -> 190 USD), lecture marquee
    ft.reading = EnginePnl(equity_usd=190.0, equity_reliable=False)
    report = run_monitor(session, core, [ft], now=now)
    assert report["actions"] == [] and report["equity"] == start
    assert report["degraded"] == ["freqtrade"]
    # moteur injoignable : sa derniere equity fiable reste comptee
    ft._status = "offline"
    report = run_monitor(session, core, [ft], now=now)
    assert report["actions"] == [] and report["equity"] == start
    assert killswitch.get_state(session).kill_switch_active is False
    # une vraie perte lue de facon fiable declenche toujours le kill switch
    ft._status = "running"
    ft.reading = EnginePnl(equity_usd=400.0)
    report = run_monitor(session, core, [ft], now=now)
    assert "kill_switch" in report["actions"]
    notify.set_notifier(None)
