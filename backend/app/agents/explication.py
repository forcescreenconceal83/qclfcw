# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Agent d'explication : narration en francais d'une position a partir de inputs_json uniquement.

Interdit d'inventer un input absent : le prompt ne recoit que les inputs stockes, et la sortie
cite les valeurs utilisees. Sans cle API, une narration deterministe (template) est produite.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.core.logging import get_logger
from app.models import Position

log = get_logger(__name__)
NR = "non renseigne"


class Explanation(BaseModel):
    text: str = Field(description="Narration en francais, 3 a 6 phrases")
    inputs_used: list[str] = Field(default_factory=list, description="Cles d'inputs citees")


SYSTEM = """Tu expliques en francais, a un humain qui relit ses positions, pourquoi une regle
quantitative a ouvert (ou ferme) une position. Tu ne disposes QUE des inputs fournis : tu ne dois
citer aucune valeur, aucun fait, aucun evenement qui n'y figure pas. Si un element manque, dis
"non renseigne". Pas de recommandation, pas de prediction. 3 a 6 phrases, precises, chiffrees."""


def _pct(v: Any) -> str:
    try:
        return f"{float(v) * 100:.1f} %"
    except (TypeError, ValueError):
        return "non renseigne"


def template_entry(p: Position, inputs: dict[str, Any]) -> str:
    """Narration deterministe (sans LLM) construite uniquement a partir des inputs."""
    rule = inputs.get("rule", "regle inconnue")
    m = inputs.get("metrics", {})
    if rule == "funding_arb_entry":
        return (
            f"Position delta neutre ouverte sur {p.pair} par la regle funding arb : le funding "
            f"annualise net moyen sur la fenetre d'entree etait de {_pct(m.get('net_annualized'))} "
            f"(brut {_pct(m.get('gross_annualized'))}, amortissement des frais "
            f"{_pct(m.get('fee_drag'))}), au-dessus du seuil de {_pct(m.get('entry_threshold'))}. "
            f"Notionnel par leg : {inputs.get('notional_per_leg', NR)} USD, spot "
            f"{inputs.get('spot_price', NR)}, perp {inputs.get('perp_price', NR)}."
        )
    if rule == "satellite_entry":
        return (
            f"Position satellite ouverte sur {p.pair} apres validation humaine "
            f"({inputs.get('approved_by', NR)} le {inputs.get('approved_at', NR)}) : "
            f"score LLM {inputs.get('score', NR)} (seuil {inputs.get('min_score', NR)}), "
            f"six filtres durs verts, taille {inputs.get('size_usd', NR)} USD, "
            f"slippage estime {_pct(inputs.get('slippage'))}."
        )
    return (
        f"Position ouverte sur {p.pair} par la regle {rule}. "
        f"Inputs : {json.dumps(m, ensure_ascii=False)}."
    )


def template_exit(p: Position, state: dict[str, Any]) -> str:
    reason = p.exit_reason or "non renseigne"
    m = state.get("exit_metrics", {})
    labels = {
        "funding_low": "funding annualise net passe sous le seuil de sortie",
        "liq_distance": "distance de liquidation du short sous le minimum",
        "stop_loss": "stop loss atteint",
        "trailing_stop": "trailing stop apres prise de profit partielle",
        "take_profit": "objectif de prise de profit atteint",
        "time_exit": "sortie temporelle (duree maximale atteinte)",
        "filter_red": "un filtre dur est repasse rouge",
        "risk_reduce": "reduction imposee par le risk",
        "engine_closed": "fermee par le moteur",
    }
    detail = ", ".join(
        f"{k} = {v:.4g}" if isinstance(v, float) else f"{k} = {v}" for k, v in m.items()
    )
    return (
        f"Position fermee : {labels.get(reason, reason)}. {detail + '. ' if detail else ''}"
        f"PnL net {p.pnl_net:.2f} USD dont funding {p.funding:.2f} et frais {p.fees:.2f}."
    )


def explain_position(
    session: Session, p: Position, event: str, llm: LlmClient | None = None
) -> str:
    """event : 'open' ou 'close'. Retourne la narration et la stocke sur la position."""
    inputs: dict[str, Any] = json.loads(p.inputs_json or "{}")
    state: dict[str, Any] = json.loads(p.state_json or "{}")
    if event == "open":
        fallback = template_entry(p, inputs)
        payload: dict[str, Any] = {
            "event": "ouverture",
            "pair": p.pair,
            "engine": p.engine,
            "inputs": inputs,
        }
    else:
        fallback = template_exit(p, state)
        payload = {
            "event": "fermeture",
            "pair": p.pair,
            "engine": p.engine,
            "exit_reason": p.exit_reason,
            "exit_metrics": state.get("exit_metrics", {}),
            "pnl_net": p.pnl_net,
            "funding": p.funding,
            "fees": p.fees,
            "entry_inputs": inputs,
        }
    client = llm or get_llm()
    text = fallback
    if client.available:
        try:
            out = client.call_json(
                session,
                agent="explication",
                system=SYSTEM,
                user=json.dumps(payload, ensure_ascii=False, default=str),
                schema=Explanation,
                max_tokens=800,
            )
            text = out.text
        except LlmUnavailableError as exc:
            log.info("explication_fallback", reason=str(exc))
        except Exception as exc:  # noqa: BLE001
            log.warning("explication_failed", error=str(exc)[:200])
    if event == "open":
        p.explanation_text = text
    else:
        p.exit_explanation_text = text
    return text


def explain_pending(
    session: Session, llm: LlmClient | None = None, limit: int = 20
) -> dict[str, int]:
    """Narre les positions ouvertes sans narration et les fermees sans narration de sortie."""
    from sqlalchemy import select

    opened = list(
        session.execute(
            select(Position).where(Position.explanation_text.is_(None)).limit(limit)
        ).scalars()
    )
    closed = list(
        session.execute(
            select(Position)
            .where(Position.status == "closed", Position.exit_explanation_text.is_(None))
            .limit(limit)
        ).scalars()
    )
    for p in opened:
        explain_position(session, p, "open", llm)
    for p in closed:
        explain_position(session, p, "close", llm)
    session.flush()
    return {"opened": len(opened), "closed": len(closed)}
