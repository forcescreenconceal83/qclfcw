# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db

router = APIRouter(tags=["health"])


@router.get("/health")
def health(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> dict[str, object]:
    db_ok = db.execute(text("SELECT 1")).scalar() == 1
    return {
        "status": "ok" if db_ok else "degraded",
        "mode": settings.mode,
        "live_trading_env": settings.live_trading,
        "exchange": settings.exchange,
        "llm_provider": settings.llm_provider,
        "llm_available": bool(settings.active_llm_key),
        "db": "ok" if db_ok else "error",
    }
