# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.scheduler import job_core_paper_tick, jobs_info
from app.engines.registry import build_core_paper, external_engines

router = APIRouter(prefix="/engines", tags=["engines"])


@router.post("/{name}/start")
def start_engine(name: str, db: Session = Depends(get_db)) -> dict[str, str]:
    if name == "core_paper":
        build_core_paper(db).start()
        db.commit()
        return {"status": "running"}
    for e in external_engines():
        if e.name == name:
            e.start()
            return {"status": "start_requested"}
    raise HTTPException(404, "moteur inconnu")


@router.post("/{name}/stop")
def stop_engine(name: str, db: Session = Depends(get_db)) -> dict[str, str]:
    if name == "core_paper":
        build_core_paper(db).stop()
        db.commit()
        return {"status": "stopped"}
    for e in external_engines():
        if e.name == name:
            e.stop()
            return {"status": "stop_requested"}
    raise HTTPException(404, "moteur inconnu")


@router.post("/core_paper/tick")
def tick_core_paper() -> dict[str, str]:
    """Force un pas du moteur paper (debug / demo)."""
    job_core_paper_tick()
    return {"status": "ok"}


@router.get("/jobs")
def scheduler_jobs() -> list[dict[str, object]]:
    return jobs_info()
