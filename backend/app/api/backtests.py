# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtest.freqtrade_results import list_results
from app.core.config import REPO_ROOT, Settings, get_settings
from app.core.db import get_db
from app.models import BacktestRun

router = APIRouter(prefix="/backtests", tags=["backtests"])


class BacktestOut(BaseModel):
    id: int
    run_id: str
    engine: str
    strategy: str
    created_at: datetime
    params: dict[str, Any]
    metrics: dict[str, Any]
    report_url: str | None


class FreqtradeRawOut(BaseModel):
    strategy: str
    file: str
    start: str
    end: str
    trades: int
    profit_total: float
    profit_total_abs: float
    sharpe: float
    sortino: float
    max_drawdown: float
    winrate: float
    market_change: float
    raw: dict[str, Any]


def _out(r: BacktestRun) -> BacktestOut:
    return BacktestOut(
        id=r.id,
        run_id=r.run_id,
        engine=r.engine,
        strategy=r.strategy,
        created_at=r.created_at,
        params=json.loads(r.params_json or "{}"),
        metrics=json.loads(r.metrics_json or "{}"),
        report_url=f"/backtests/{r.run_id}/report" if r.report_path else None,
    )


@router.get("", response_model=list[BacktestOut])
def list_backtests(
    engine: str | None = Query(default=None), db: Session = Depends(get_db)
) -> list[BacktestOut]:
    q = select(BacktestRun).order_by(BacktestRun.created_at.desc())
    if engine:
        q = q.where(BacktestRun.engine == engine)
    return [_out(r) for r in db.execute(q).scalars()]


@router.get("/freqtrade/raw", response_model=list[FreqtradeRawOut])
def freqtrade_raw(settings: Settings = Depends(get_settings)) -> list[FreqtradeRawOut]:
    results_dir = REPO_ROOT / settings.freqtrade_user_data / "backtest_results"
    return [FreqtradeRawOut(**r.__dict__) for r in list_results(results_dir)]


@router.get("/{run_id}", response_model=BacktestOut)
def get_backtest(run_id: str, db: Session = Depends(get_db)) -> BacktestOut:
    r = db.execute(select(BacktestRun).where(BacktestRun.run_id == run_id)).scalar_one_or_none()
    if r is None:
        raise HTTPException(404, "run inconnu")
    return _out(r)


@router.get("/{run_id}/report")
def get_report(run_id: str, db: Session = Depends(get_db)) -> FileResponse:
    r = db.execute(select(BacktestRun).where(BacktestRun.run_id == run_id)).scalar_one_or_none()
    if r is None or not r.report_path:
        raise HTTPException(404, "rapport absent")
    path = Path(r.report_path)
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.exists():
        raise HTTPException(404, "fichier de rapport introuvable")
    return FileResponse(path, media_type="text/html")
