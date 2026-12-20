# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Post-mortem hebdomadaire : lit positions, risk_events, pnl_daily ; produit un rapport markdown
et des hypotheses d'amelioration (jamais appliquees automatiquement)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.models import PnlDaily, Position, Postmortem, RiskEvent, StrategyParams

log = get_logger(__name__)


class Hypothesis(BaseModel):
    parameter: str
    engine: str
    current_value: str
    proposed_value: str
    justification: str
    backtest_required: bool = True


class PostmortemOut(BaseModel):
    report_md: str
    hypotheses: list[Hypothesis] = Field(default_factory=list)


SYSTEM = """Tu rediges le post-mortem hebdomadaire d'un systeme de trading quantitatif en paper.
A partir des faits fournis (positions de la semaine, evenements risk, PnL journalier, parametres
actifs), ecris en francais un rapport markdown structure : ## Resume, ## Ce qui a marche, ## Ce qui
n'a pas marche, ## Evenements risk, ## Hypotheses. Chaque hypothese cible un parametre existant
avec sa valeur actuelle, une valeur proposee et une justification factuelle ; indique si un backtest
est requis (presque toujours oui). Tu ne modifies rien : un humain decide apres backtest."""


def iso_week(d: datetime) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return start - timedelta(days=7), start  # semaine precedente complete


def collect_facts(session: Session, start: datetime, end: datetime) -> dict[str, Any]:
    positions = list(
        session.execute(
            select(Position).where(
                (Position.opened_at >= start) & (Position.opened_at < end)
                | (Position.closed_at >= start) & (Position.closed_at < end)
            )
        ).scalars()
    )
    events = list(
        session.execute(
            select(RiskEvent)
            .where(RiskEvent.ts >= start, RiskEvent.ts < end)
            .order_by(RiskEvent.ts)
        ).scalars()
    )
    pnl = list(
        session.execute(
            select(PnlDaily)
            .where(
                PnlDaily.date >= start.date().isoformat(), PnlDaily.date < end.date().isoformat()
            )
            .order_by(PnlDaily.date)
        ).scalars()
    )
    params = list(
        session.execute(select(StrategyParams).where(StrategyParams.active.is_(True))).scalars()
    )
    return {
        "week": {"start": start.isoformat(), "end": end.isoformat()},
        "positions": [
            {
                "engine": p.engine,
                "pair": p.pair,
                "status": p.status,
                "opened_at": p.opened_at.isoformat(),
                "closed_at": p.closed_at.isoformat() if p.closed_at else None,
                "pnl_net": p.pnl_net,
                "fees": p.fees,
                "funding": p.funding,
                "exit_reason": p.exit_reason,
                "entry_metrics": json.loads(p.inputs_json or "{}").get("metrics"),
            }
            for p in positions
        ],
        "risk_events": [
            {
                "ts": e.ts.isoformat(),
                "type": e.type,
                "severity": e.severity,
                "engine": e.engine,
                "action": e.action,
                "details": json.loads(e.details_json or "{}"),
            }
            for e in events
        ],
        "pnl_daily": [
            {
                "date": r.date,
                "engine": r.engine,
                "pnl_net": r.pnl_net,
                "equity": r.equity,
                "exposure": r.exposure,
                "btc_hold_ref": r.btc_hold_ref,
            }
            for r in pnl
        ],
        "active_params": [
            {"engine": sp.engine, "version": sp.version, "params": json.loads(sp.params_json)}
            for sp in params
        ],
    }


def template_report(week: str, facts: dict[str, Any]) -> str:
    pos = facts["positions"]
    closed = [p for p in pos if p["status"] == "closed"]
    pnl_by_engine: dict[str, float] = {}
    for r in facts["pnl_daily"]:
        pnl_by_engine[r["engine"]] = pnl_by_engine.get(r["engine"], 0.0) + r["pnl_net"]
    lines = [
        f"# Post-mortem {week}",
        "",
        "## Resume",
        f"- {len(pos)} positions touchees ({len(closed)} fermees), "
        f"{len(facts['risk_events'])} evenements risk.",
        *[f"- PnL net {e} : {v:.2f} USD" for e, v in sorted(pnl_by_engine.items())],
        "",
        "## Ce qui a marche",
        *(
            [
                f"- {p['pair']} ({p['engine']}) : +{p['pnl_net']:.2f} USD, "
                f"sortie {p['exit_reason']}"
                for p in closed
                if p["pnl_net"] > 0
            ]
            or ["- rien a signaler"]
        ),
        "",
        "## Ce qui n'a pas marche",
        *(
            [
                f"- {p['pair']} ({p['engine']}) : {p['pnl_net']:.2f} USD, sortie {p['exit_reason']}"
                for p in closed
                if p["pnl_net"] <= 0
            ]
            or ["- rien a signaler"]
        ),
        "",
        "## Evenements risk",
        *(
            [
                f"- {e['ts'][:16]} {e['severity']} {e['type']} -> {e['action']}"
                for e in facts["risk_events"]
            ]
            or ["- aucun"]
        ),
        "",
        "## Hypotheses",
        "- Rapport genere sans LLM (cle API absente) : aucune hypothese proposee.",
    ]
    return "\n".join(lines)


def run_postmortem(
    session: Session, llm: LlmClient | None = None, now: datetime | None = None, force: bool = False
) -> Postmortem:
    now = now or datetime.now(UTC)
    start, end = week_bounds(now)
    week = iso_week(start)
    existing = session.execute(
        select(Postmortem).where(Postmortem.week == week)
    ).scalar_one_or_none()
    if existing is not None and not force:
        return existing
    facts = collect_facts(session, start, end)
    client = llm or get_llm()
    report_md = template_report(week, facts)
    hypotheses: list[Hypothesis] = []
    if client.available:
        try:
            out = client.call_json(
                session,
                "postmortem",
                SYSTEM,
                json.dumps(facts, ensure_ascii=False, default=str),
                PostmortemOut,
                max_tokens=4000,
            )
            report_md = out.report_md
            hypotheses = out.hypotheses
        except LlmUnavailableError as exc:
            log.info("postmortem_fallback", reason=str(exc))
        except Exception as exc:  # noqa: BLE001
            log.warning("postmortem_failed", error=str(exc)[:200])
    if existing is None:
        existing = Postmortem(week=week, report_md=report_md)
        session.add(existing)
    existing.report_md = report_md
    existing.hypotheses_json = json.dumps([h.model_dump() for h in hypotheses], ensure_ascii=False)
    existing.applied = False
    session.flush()
    log.info("postmortem_done", week=week, hypotheses=len(hypotheses))
    publish(
        Notification(
            category="resume",
            severity="info",
            title=f"Post-mortem de la semaine {week} publie",
            body=f"{len(hypotheses)} hypothese(s) de parametres, jamais appliquees seules.",
            url=page_url("/post-mortem"),
        )
    )
    return existing
