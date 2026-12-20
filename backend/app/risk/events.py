# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Emission d'evenements risk : ligne en base + notification Discord si severity >= warning."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.models import RiskEvent

log = get_logger(__name__)

SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}


def emit(
    session: Session,
    type_: str,
    severity: str,
    details: dict[str, Any],
    action: str = "none",
    engine: str | None = None,
) -> RiskEvent:
    ev = RiskEvent(
        type=type_,
        severity=severity,
        engine=engine,
        details_json=json.dumps(details, default=str),
        action=action,
    )
    session.add(ev)
    session.flush()
    log.info("risk_event", type=type_, severity=severity, engine=engine, action=action)
    if SEVERITY_RANK.get(severity, 0) >= SEVERITY_RANK["warning"]:
        publish(risk_notification(type_, severity, details, action, engine))
    return ev


# evenements d'execution d'ordres reels : categorie "ordres", jamais regroupes
ORDER_EVENT_PREFIXES = ("revolutx_order", "revolutx_manual", "autobot_order")


RULE_FR = {
    "entry": "entree",
    "rebalance": "reequilibrage",
    "take_profit": "prise de profit",
    "exit": "sortie",
    "stop_loss": "stop loss",
    "hard_stop": "stop dur",
    "liquidation": "liquidation",
}
ACTION_FR = {
    "kill_switch": "kill switch active : plus aucune entree",
    "release": "kill switch leve : entrees de nouveau autorisees",
    "reduce_short": "reduction du short",
    "stop_engine": "moteur arrete",
    "mode_live": "plateforme en LIVE",
    "mode_paper": "plateforme en paper",
    "enter_next_tick": "entree au prochain tick",
    "review": "a verifier",
}


def _usd(x: Any) -> str:
    try:
        return f"{float(x):,.2f} $".replace(",", " ")
    except (TypeError, ValueError):
        return "-"


def _pct(x: Any) -> str:
    try:
        return f"{float(x) * 100:+.1f} %"
    except (TypeError, ValueError):
        return "-"


def _side(action: Any) -> str:
    return "Vente" if str(action) == "sell" else "Achat"


def describe(
    type_: str, d: dict[str, Any], action: str, engine: str | None
) -> tuple[str, str, dict[str, str]]:
    """Titre, texte et champs lisibles d'un evenement risk pour Discord."""
    order_kind = "limite (maker, 0 % de frais)" if d.get("order_type") == "limit" else "au marche"
    if type_ == "autobot_order_sent":
        return (
            f"REEL AutoCryptoBot : {_side(d.get('action'))} {d.get('asset')} "
            f"{_usd(d.get('amount_usd'))}",
            f"Ordre {order_kind} envoye sur Revolut X "
            f"({RULE_FR.get(str(d.get('rule')), d.get('rule'))}). "
            "Le livre du bot ne compte que ce qui sera reellement execute.",
            {
                "Actif": str(d.get("asset")),
                "Sens": _side(d.get("action")).lower(),
                "Montant": _usd(d.get("amount_usd")),
                "Type": order_kind,
                "Regle": str(RULE_FR.get(str(d.get("rule")), d.get("rule"))),
                "Statut": str(d.get("state")),
                "Run": f"#{d.get('run')}",
            },
        )
    if type_ == "autobot_order_failed":
        return (
            f"REEL AutoCryptoBot : ordre refuse sur {d.get('asset')}",
            f"Revolut X a refuse le {_side(d.get('action')).lower()} : {d.get('error')}. "
            "Trois refus d'affilee mettent le bot en pause.",
            {
                "Actif": str(d.get("asset")),
                "Sens": _side(d.get("action")).lower(),
                "Run": f"#{d.get('run')}",
            },
        )
    if type_ == "revolutx_order_sent":
        source = (
            "opportunite (manuel)" if d.get("source") == "manual_opportunity" else "recommandation"
        )
        return (
            f"Revolut X : {_side(d.get('action'))} {d.get('asset')} {_usd(d.get('amount_usd'))}",
            f"Ordre {order_kind} envoye apres votre confirmation ({source}).",
            {
                "Paire": str(d.get("symbol")),
                "Montant": _usd(d.get("amount_usd")),
                "Part": _pct(d.get("fraction")).replace("+", ""),
                "Type": order_kind,
                "Statut": str(d.get("state")),
            },
        )
    if type_ == "revolutx_order_failed":
        return (
            f"Revolut X : ordre refuse sur {d.get('asset')}",
            f"{_side(d.get('action'))} refuse par Revolut X : {d.get('error')}",
            {"Actif": str(d.get("asset")), "Sens": _side(d.get("action")).lower()},
        )
    if type_ in {"kill_switch_manual", "daily_drawdown"}:
        why = (
            f"drawdown du jour {_pct(d.get('drawdown'))} (limite {_pct(d.get('limit'))})"
            if type_ == "daily_drawdown"
            else f"declenche par {d.get('by')} : {d.get('reason')}"
        )
        return ("KILL SWITCH ACTIVE", f"{why}. Plus aucune entree jusqu'a la levee manuelle.", {})
    if type_ == "kill_switch_released":
        return (
            "Kill switch leve",
            f"Leve par {d.get('by')} : les entrees sont de nouveau autorisees.",
            {},
        )
    if type_ == "liq_distance":
        return (
            f"Distance de liquidation faible sur {d.get('pair')}",
            f"Distance {_pct(d.get('liq_distance'))} sous la limite {_pct(d.get('limit'))} : "
            f"reduction du short de {_pct(d.get('fraction')).replace('+', '')}.",
            {"Moteur": str(engine or "-")},
        )
    if type_ == "satellite_drawdown":
        return (
            "Satellite arrete",
            f"Drawdown {_pct(d.get('drawdown'))} au-dela de la limite {_pct(d.get('limit'))}.",
            {},
        )
    if type_ == "reconcile_mismatch":
        return (
            f"Ecart de reconciliation sur {d.get('pair')}",
            f"Declare {d.get('declared_qty')} contre {d.get('actual_qty')} sur l'exchange "
            f"({d.get('kind')}) : moteur {engine} arrete.",
            {},
        )
    if type_ == "mode_changed":
        live = d.get("mode") == "live"
        return (
            "Plateforme passee en LIVE" if live else "Plateforme revenue en paper",
            "Les moteurs envoient maintenant des ordres reels."
            if live
            else "Plus aucun ordre reel des moteurs.",
            {"Par": str(d.get("by"))},
        )
    if type_ == "candidate_approved":
        return (
            f"Candidat satellite approuve : {d.get('token')}",
            f"Approuve par {d.get('by')} : entree paper au prochain tick.",
            {},
        )
    if type_ == "exchange_rule_change":
        return (
            f"Changement de regles chez {d.get('exchange')}",
            f"{d.get('title')}. {d.get('why') or ''}".strip(),
            {},
        )
    fields = {str(k): _fmt(v) for k, v in d.items()}
    return (
        type_.replace("_", " ").capitalize() + (f" ({engine})" if engine else ""),
        ACTION_FR.get(action, f"Action : {action}") if action and action != "none" else "",
        fields,
    )


def risk_notification(
    type_: str, severity: str, details: dict[str, Any], action: str, engine: str | None
) -> Notification:
    category = "ordres" if type_.startswith(ORDER_EVENT_PREFIXES) else "alertes"
    if type_.startswith("autobot"):
        category = "autobot"
    title, body, fields = describe(type_, details, action, engine)
    url = {"ordres": "/revolut-x?onglet=ordres", "autobot": "/autobot?onglet=pilotage"}.get(
        category, "/journal"
    )
    return Notification(
        category=category,
        severity=severity,
        title=title,
        body=body,
        fields=fields,
        url=page_url(url),
        dedup_key=None if category in {"ordres", "autobot"} else f"{type_}:{engine}",
    )


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4g}"
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str, ensure_ascii=False)
    return str(value)
