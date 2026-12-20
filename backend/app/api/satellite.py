# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.satellite.jobs import job_execution, job_filters, job_scoring, job_sourcing

router = APIRouter(prefix="/satellite", tags=["satellite"])


@router.post("/run/{step}")
def run_step(step: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Force une etape du pipeline (sourcing | filters | scoring | execution). Debug / demo."""
    steps: dict[str, Callable[[], dict[str, Any]]] = {
        "sourcing": lambda: job_sourcing(db),
        "filters": lambda: job_filters(db),
        "scoring": lambda: job_scoring(db),
        "execution": lambda: job_execution(db),
    }
    if step not in steps:
        return {"error": f"etape inconnue: {step}", "steps": sorted(steps)}
    result = steps[step]()
    db.commit()
    return {"step": step, "result": result}
