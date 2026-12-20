# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import KillSwitchOut, RiskEventOut
from app.core.db import get_db
from app.models import RiskEvent, RiskState
from app.risk import killswitch
from app.risk.events import emit
from app.risk.limits import RiskLimits, load_limits

router = APIRouter(prefix="/risk", tags=["risk"])


class KillSwitchIn(BaseModel):
    active: bool = True
    reason: str = "manuel"
    by: str = "human"


def _ks_out(st: RiskState) -> KillSwitchOut:
    return KillSwitchOut(
        active=st.kill_switch_active,
        activated_at=st.activated_at,
        reason=st.reason,
        activated_by=st.activated_by,
    )


@router.get("/killswitch", response_model=KillSwitchOut)
def get_killswitch(db: Session = Depends(get_db)) -> KillSwitchOut:
    st = killswitch.get_state(db)
    db.commit()
    return _ks_out(st)


@router.post("/killswitch", response_model=KillSwitchOut)
def set_killswitch(body: KillSwitchIn, db: Session = Depends(get_db)) -> KillSwitchOut:
    if body.active:
        st = killswitch.activate(db, body.reason, body.by)
        emit(
            db,
            "kill_switch_manual",
            "critical",
            {"reason": body.reason, "by": body.by},
            action="kill_switch",
        )
    else:
        st = killswitch.deactivate(db, body.by)
        emit(db, "kill_switch_released", "warning", {"by": body.by}, action="release")
    db.commit()
    return _ks_out(st)


@router.get("/events", response_model=list[RiskEventOut])
def list_events(
    limit: int = Query(default=200, le=1000),
    severity: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[RiskEventOut]:
    q = select(RiskEvent).order_by(RiskEvent.ts.desc()).limit(limit)
    if severity:
        q = q.where(RiskEvent.severity == severity)
    return [
        RiskEventOut(
            id=e.id,
            ts=e.ts,
            type=e.type,
            severity=e.severity,
            engine=e.engine,
            details=json.loads(e.details_json or "{}"),
            action=e.action,
        )
        for e in db.execute(q).scalars()
    ]


@router.get("/limits", response_model=RiskLimits)
def get_limits(db: Session = Depends(get_db)) -> RiskLimits:
    limits = load_limits(db)
    db.commit()
    return limits
