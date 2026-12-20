# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Notifications Discord tirees des calculs Revolut X (ADR-024) : ce qui change entre deux calculs.

`snapshot_notifications` est pure : elle compare deux payloads et ne fait aucune I/O. Les messages
decrivent les conseils deja affiches sur la page ; ils n'envoient aucun ordre.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.models import RevolutXSnapshot

log = get_logger(__name__)

STOP_RULES = frozenset({"hard_stop", "stop_loss"})
RULE_LABEL = {
    "hard_stop": "stop dur",
    "stop_loss": "stop loss",
    "trend_exit": "sortie de tendance",
    "trend_reduce": "reduction defensive",
    "concentration": "concentration",
    "trend_buy": "tendance haussiere",
    "satellite_buy": "candidat satellite",
    "opportunity_buy": "opportunite speculative",
}
SYNC_FAILURES_BEFORE_ALERT = 2

_sync_failures = 0


def _title(r: dict[str, Any]) -> str:
    verb = "Vendre" if r.get("action") == "sell" else "Acheter"
    return f"{verb} {float(r.get('amount_usd') or 0):,.2f} $ de {r.get('asset')}".replace(",", " ")


def _rec_key(r: dict[str, Any]) -> tuple[str, str, str]:
    return (str(r.get("action")), str(r.get("asset")), str(r.get("rule")))


def _candidates(payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    opp = (payload or {}).get("opportunities") or {}
    return {str(c.get("asset")): c for c in opp.get("candidates") or []}


def snapshot_notifications(prev: dict[str, Any] | None, new: dict[str, Any]) -> list[Notification]:
    """Nouveaux conseils, stops atteints et opportunites apparues depuis le calcul precedent."""
    out: list[Notification] = []
    prev_keys = {_rec_key(r) for r in (prev or {}).get("recommendations") or []}
    fresh = [r for r in new.get("recommendations") or [] if _rec_key(r) not in prev_keys]

    stops = [r for r in fresh if r.get("rule") in STOP_RULES]
    for r in stops:
        out.append(
            Notification(
                category="alertes",
                severity="warning",
                title=f"Stop atteint sur {r.get('asset')}",
                body=f"{_title(r)} ({RULE_LABEL.get(str(r.get('rule')), r.get('rule'))}). "
                f"{r.get('headline') or ''}".strip(),
                url=page_url("/revolut-x?onglet=recommandations"),
                dedup_key=f"revolutx_stop:{r.get('asset')}",
            )
        )

    others = [r for r in fresh if r.get("rule") not in STOP_RULES]
    core = [r for r in others if r.get("rule") != "opportunity_buy"]
    if core:
        lines = [f"{_title(r)} ({RULE_LABEL.get(str(r.get('rule')), r.get('rule'))})" for r in core]
        out.append(
            Notification(
                category="recommandations",
                severity="info",
                title=f"{len(core)} nouvelle(s) recommandation(s) Revolut X",
                body="\n".join(lines)
                + "\nRien n'est envoye automatiquement : confirmer depuis la page.",
                url=page_url("/revolut-x?onglet=recommandations"),
            )
        )

    before = _candidates(prev)
    appeared: list[str] = []
    for asset, c in _candidates(new).items():
        old = before.get(asset) or {}
        score = round(float(c.get("total_score") or 0))
        if c.get("recommended") and not old.get("recommended"):
            appeared.append(f"{asset} conseillee (potentiel {score}/100)")
        elif c.get("filters_passed") and not old.get("filters_passed"):
            appeared.append(f"{asset} passe tous les filtres (potentiel {score}/100)")
    if appeared:
        out.append(
            Notification(
                category="opportunites",
                severity="info",
                title="Opportunites speculatives Revolut X",
                body="\n".join(appeared) + "\nNon backteste : argent que l'on accepte de perdre.",
                url=page_url("/revolut-x?onglet=recommandations"),
            )
        )
    return out


def _previous_payload(session: Session, snap_id: int) -> dict[str, Any] | None:
    row = session.execute(
        select(RevolutXSnapshot.payload_json)
        .where(RevolutXSnapshot.id < snap_id, RevolutXSnapshot.payload_json != "{}")
        .order_by(RevolutXSnapshot.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if not row:
        return None
    try:
        data: dict[str, Any] = json.loads(row)
        return data
    except ValueError:
        return None


def publish_snapshot_changes(session: Session, snap: RevolutXSnapshot) -> int:
    """Publie les changements d'un nouveau calcul ; une erreur ne casse jamais le calcul."""
    try:
        new = json.loads(snap.payload_json)
        prev = _previous_payload(session, snap.id)
        if prev is None:
            return 0  # premier calcul : pas de reference, pas d'avalanche de messages
        items = snapshot_notifications(prev, new)
        for n in items:
            publish(n)
        return len(items)
    except Exception as exc:  # noqa: BLE001
        log.warning("revolutx_alerts_failed", error=str(exc)[:200])
        return 0


def record_sync_result(error: str | None) -> Notification | None:
    """Alerte apres deux synchronisations en erreur d'affilee ; remise a zero au premier succes."""
    global _sync_failures
    if error is None:
        _sync_failures = 0
        return None
    _sync_failures += 1
    if _sync_failures < SYNC_FAILURES_BEFORE_ALERT:
        return None
    n = Notification(
        category="alertes",
        severity="warning",
        title="Synchronisation Revolut X en erreur",
        body=f"{_sync_failures} echecs d'affilee. Derniere erreur : {error[:300]}",
        url=page_url("/revolut-x"),
        dedup_key="revolutx_sync",
        dedup_window_s=6 * 3600,
    )
    publish(n)
    return n
