# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import EngineOut, EnginePortfolio, PnlDailyOut, PortfolioOut
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.engines.registry import build_core_paper, core_capital
from app.models import EngineRow, PnlDaily, Position
from app.risk.killswitch import get_state

router = APIRouter(tags=["portfolio"])


def _pnl_since(db: Session, engine: str, days: int) -> float:
    start = (datetime.now(UTC) - timedelta(days=days)).date().isoformat()
    rows = db.execute(
        select(PnlDaily.pnl_net).where(PnlDaily.engine == engine, PnlDaily.date > start)
    ).scalars()
    return float(sum(rows))


@router.get("/engines", response_model=list[EngineOut])
def list_engines(db: Session = Depends(get_db)) -> list[EngineOut]:
    build_core_paper(db).status()  # garantit la ligne core_paper
    db.commit()
    return [
        EngineOut(
            name=r.name,
            mode=r.mode,
            status=r.status,
            last_seen=r.last_seen,
            details=json.loads(r.details_json or "{}"),
        )
        for r in db.execute(select(EngineRow).order_by(EngineRow.name)).scalars()
    ]


@router.get("/portfolio", response_model=PortfolioOut)
def portfolio(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> PortfolioOut:
    engines: list[EnginePortfolio] = []
    core = build_core_paper(db, settings)
    st = core.status()
    pnl = core.pnl()
    positions = core.positions()
    liqs = [p.liq_distance for p in positions if p.liq_distance is not None]
    engines.append(
        EnginePortfolio(
            name=core.name,
            status=st.status,
            mode=st.mode,
            equity_usd=pnl.equity_usd,
            initial_capital_usd=pnl.initial_capital_usd,
            realized=pnl.realized,
            unrealized=pnl.unrealized,
            fees=pnl.fees,
            funding=pnl.funding,
            exposure_usd=pnl.exposure_usd,
            open_positions=len(positions),
            min_liq_distance=min(liqs) if liqs else None,
        )
    )
    # moteurs externes : depuis la base (synchronises par le job)
    for row in db.execute(select(EngineRow).where(EngineRow.name != core.name)).scalars():
        open_rows = list(
            db.execute(
                select(Position).where(Position.engine == row.name, Position.status == "open")
            ).scalars()
        )
        closed_pnl = float(
            sum(
                db.execute(
                    select(Position.pnl_net).where(
                        Position.engine == row.name, Position.status == "closed"
                    )
                ).scalars()
            )
        )
        unreal = sum(json.loads(p.state_json or "{}").get("unrealized", 0.0) for p in open_rows)
        initial = (
            settings.initial_capital_usd * settings.satellite_max_pct
            if row.name == "satellite"
            else 0.0
        )
        last = (
            db.execute(
                select(PnlDaily).where(PnlDaily.engine == row.name).order_by(PnlDaily.date.desc())
            )
            .scalars()
            .first()
        )
        equity = last.equity if last else initial + closed_pnl + unreal
        engines.append(
            EnginePortfolio(
                name=row.name,
                status=row.status,
                mode=row.mode,
                equity_usd=equity,
                initial_capital_usd=initial,
                realized=closed_pnl,
                unrealized=unreal,
                fees=sum(p.fees for p in open_rows),
                funding=sum(p.funding for p in open_rows),
                exposure_usd=sum(p.notional_usd for p in open_rows),
                open_positions=len(open_rows),
                min_liq_distance=None,
            )
        )
    ks = get_state(db)
    db.commit()
    total_eq = sum(e.equity_usd for e in engines)
    total_init = sum(e.initial_capital_usd for e in engines) or core_capital(settings)
    all_liq = [e.min_liq_distance for e in engines if e.min_liq_distance is not None]
    names = [e.name for e in engines]
    first_core = (
        db.execute(
            select(PnlDaily).where(PnlDaily.engine == core.name).order_by(PnlDaily.date.asc())
        )
        .scalars()
        .first()
    )
    last_core = (
        db.execute(
            select(PnlDaily).where(PnlDaily.engine == core.name).order_by(PnlDaily.date.desc())
        )
        .scalars()
        .first()
    )
    btc_pnl = (
        last_core.btc_hold_ref - first_core.btc_hold_ref
        if first_core and last_core and first_core.btc_hold_ref
        else None
    )
    return PortfolioOut(
        mode=settings.mode,
        total_equity_usd=total_eq,
        total_initial_usd=total_init,
        pnl_total=total_eq - total_init,
        pnl_day=sum(_pnl_since(db, n, 1) for n in names),
        pnl_week=sum(_pnl_since(db, n, 7) for n in names),
        pnl_month=sum(_pnl_since(db, n, 30) for n in names),
        exposure_usd=sum(e.exposure_usd for e in engines),
        min_liq_distance=min(all_liq) if all_liq else None,
        kill_switch_active=ks.kill_switch_active,
        kill_switch_reason=ks.reason,
        engines=engines,
        btc_hold_pnl=btc_pnl,
    )


@router.get("/pnl/daily", response_model=list[PnlDailyOut])
def pnl_daily(
    engine: str | None = Query(default=None),
    days: int = Query(default=365, le=3650),
    db: Session = Depends(get_db),
) -> list[PnlDailyOut]:
    start = (datetime.now(UTC) - timedelta(days=days)).date().isoformat()
    q = select(PnlDaily).where(PnlDaily.date >= start).order_by(PnlDaily.date.asc())
    if engine:
        q = q.where(PnlDaily.engine == engine)
    return [
        PnlDailyOut(
            date=r.date,
            engine=r.engine,
            pnl_net=r.pnl_net,
            fees=r.fees,
            funding=r.funding,
            exposure=r.exposure,
            equity=r.equity,
            btc_hold_ref=r.btc_hold_ref,
        )
        for r in db.execute(q).scalars()
    ]
