# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Resume quotidien Discord (ADR-024), a l'heure choisie dans Configuration (defaut 20:00 Paris).

Lecture seule : reprend les calculs deja stockes (snapshot Revolut X, ordres, PnL paper, candidats),
frais inclus comme partout. Aucun conseil au-dela de ce que les pages affichent.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.models import Candidate, PnlDaily, RevolutXExecution, RevolutXSnapshot

log = get_logger(__name__)

PARIS = ZoneInfo("Europe/Paris")

_last_sent_day: str | None = None


def _usd(x: float | None) -> str:
    return "-" if x is None else f"{x:,.2f} $".replace(",", " ")


def _signed(x: float | None) -> str:
    return "-" if x is None else f"{x:+,.2f} $".replace(",", " ")


def _cash(qty: float, currency: str) -> str:
    symbol = {"EUR": "€", "USD": "$"}.get(currency, currency)
    return f"{qty:,.2f} {symbol}".replace(",", " ")


def summary_fields(
    payload: dict[str, Any] | None,
    executions: list[RevolutXExecution],
    pnl_rows: list[PnlDaily],
    pending_candidates: list[str],
    today: str,
) -> dict[str, str]:
    """Contenu du resume, pur : une entree par rubrique."""
    fields: dict[str, str] = {}
    if payload:
        summary = payload.get("summary") or {}
        cash = " · ".join(
            _cash(float(c["qty"]), str(c["currency"])) for c in payload.get("cash") or []
        )
        fields["Wallet Revolut X"] = (
            f"{_usd(summary.get('total_value_usd'))} (crypto {_usd(summary.get('invested_usd'))}, "
            f"cash {cash or '-'})"
        )
        days = ((payload.get("profit") or {}).get("days")) or []
        day = next((d for d in reversed(days) if d.get("date") == today), None)
        if day is not None:
            fields["Profit de trading du jour"] = (
                f"{_signed(day.get('profit_usd'))} (cumul {_signed(day.get('cumulative_usd'))})"
            )
        recs = payload.get("recommendations") or []
        core = [r for r in recs if r.get("rule") != "opportunity_buy"]
        if core:
            fields["Recommandations en cours"] = "\n".join(
                f"{'Vendre' if r.get('action') == 'sell' else 'Acheter'} "
                f"{_usd(float(r.get('amount_usd') or 0))} de {r.get('asset')}"
                for r in core[:8]
            )
        else:
            fields["Recommandations en cours"] = "aucune"
        cands = (payload.get("opportunities") or {}).get("candidates") or []
        advised = [c["asset"] for c in cands if c.get("recommended")]
        passed = [c["asset"] for c in cands if c.get("filters_passed") and not c.get("recommended")]
        fields["Opportunites speculatives"] = (
            f"conseillees : {', '.join(advised) or 'aucune'} ; "
            f"filtres OK : {', '.join(passed) or 'aucune'}"
        )
    else:
        fields["Wallet Revolut X"] = "aucun calcul disponible"
    sent = [e for e in executions if e.status != "error"]
    failed = len(executions) - len(sent)
    fields["Ordres Revolut X du jour"] = (
        ", ".join(
            f"{'vente' if e.action == 'sell' else 'achat'} {e.asset} {_usd(e.est_amount_usd)}"
            for e in sent[:10]
        )
        or "aucun"
    ) + (f" ({failed} en echec)" if failed else "")
    if pnl_rows:
        fields["Moteurs paper (jour)"] = " · ".join(
            f"{r.engine} {_signed(r.pnl_net)} (equity {_usd(r.equity)})" for r in pnl_rows
        )
    if pending_candidates:
        fields["Satellite a approuver"] = ", ".join(pending_candidates)
    return fields


def build_daily_summary(session: Session, now: datetime | None = None) -> Notification:
    now = now or datetime.now(UTC)
    local = now.astimezone(PARIS)
    today = local.date().isoformat()
    start = datetime.combine(local.date(), time.min, PARIS).astimezone(UTC)
    snap = session.execute(
        select(RevolutXSnapshot)
        .where(RevolutXSnapshot.payload_json != "{}")
        .order_by(RevolutXSnapshot.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    payload = json.loads(snap.payload_json) if snap else None
    executions = list(
        session.execute(
            select(RevolutXExecution)
            .where(RevolutXExecution.created_at >= start)
            .order_by(RevolutXExecution.created_at)
        ).scalars()
    )
    utc_day = now.date().isoformat()
    pnl_rows = list(session.execute(select(PnlDaily).where(PnlDaily.date == utc_day)).scalars())
    pending = [
        c.token
        for c in session.execute(
            select(Candidate).where(Candidate.status == "pending_approval")
        ).scalars()
    ]
    return Notification(
        category="resume",
        severity="info",
        title=f"Resume du {local.strftime('%d/%m/%Y')}",
        body="Point de fin de journee Maz CryptoBot.",
        fields=summary_fields(payload, executions, pnl_rows, pending, today),
        url=page_url("/revolut-x"),
    )


def due(
    now: datetime, at: str, last_sent_day: str | None, fallback: tuple[int, int] = (20, 0)
) -> bool:
    """Vrai une fois par jour, a partir de l'heure choisie (heure de Paris)."""
    local = now.astimezone(PARIS)
    try:
        hh, mm = (int(x) for x in at.split(":"))
    except ValueError:
        hh, mm = fallback
    target = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    # rattrapage limite a 30 min (backend redemarre juste apres l'heure)
    return last_sent_day != local.date().isoformat() and target <= local < target + timedelta(
        minutes=30
    )


def run_daily_summary(session: Session, now: datetime | None = None) -> bool:
    global _last_sent_day
    now = now or datetime.now(UTC)
    if not due(now, get_settings().daily_summary_time, _last_sent_day):
        return False
    publish(build_daily_summary(session, now))
    _last_sent_day = now.astimezone(PARIS).date().isoformat()
    log.info("daily_summary_sent", day=_last_sent_day)
    return True
