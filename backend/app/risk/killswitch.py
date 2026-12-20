# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Etat persistant du kill switch. Bloque toute nouvelle entree sur tous les moteurs."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import RiskState, utcnow


def get_state(session: Session) -> RiskState:
    row = session.get(RiskState, 1)
    if row is None:
        row = RiskState(id=1, kill_switch_active=False)
        session.add(row)
        session.flush()
    return row


def entries_allowed(session: Session) -> bool:
    return not get_state(session).kill_switch_active


def activate(session: Session, reason: str, by: str = "system") -> RiskState:
    st = get_state(session)
    if not st.kill_switch_active:
        st.kill_switch_active = True
        st.activated_at = utcnow()
        st.reason = reason
        st.activated_by = by
    return st


def deactivate(session: Session, by: str = "human") -> RiskState:
    st = get_state(session)
    st.kill_switch_active = False
    st.activated_by = by
    st.reason = None
    st.activated_at = None
    return st


__all__ = ["activate", "deactivate", "entries_allowed", "get_state", "select"]
