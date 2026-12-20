# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Agent de veille quotidien : resume des news, score de sentiment par paire (export CSV pour
Freqtrade), alertes ops (changement de regles exchange). Sans cle API : export neutre (0.0).
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.core.config import REPO_ROOT, Settings, get_settings
from app.core.logging import get_logger
from app.models import News
from app.risk.events import emit

log = get_logger(__name__)

DEFAULT_PAIRS = [
    "BTC/USDT",
    "ETH/USDT",
    "SOL/USDT",
    "XRP/USDT",
    "DOGE/USDT",
    "ADA/USDT",
    "LINK/USDT",
    "AVAX/USDT",
    "DOT/USDT",
    "LTC/USDT",
]


class PairSentiment(BaseModel):
    pair: str
    score: float = Field(ge=-1.0, le=1.0)
    rationale: str = ""


class OpsAlert(BaseModel):
    exchange: str
    title: str
    severity: str = Field(pattern="^(info|warning|critical)$")
    why: str = ""


class VeilleReport(BaseModel):
    summary: str
    sentiments: list[PairSentiment] = Field(default_factory=list)
    ops_alerts: list[OpsAlert] = Field(default_factory=list)


SYSTEM = """Tu es l'agent de veille d'un systeme de trading quantitatif. On te donne les titres de
news des dernieres 24 h (source, titre, date). Produis : (1) un resume en francais en 5 lignes,
(2) un score de sentiment par paire demandee entre -1 (tres negatif) et +1 (tres positif), 0 si
rien de notable ; (3) des alertes ops uniquement si une news annonce un changement de regles
d'un exchange (funding, marge, listing/delisting, maintenance, KYC) touchant les paires suivies.
Tu ne recommandes jamais d'acheter ou de vendre."""


def recent_news(session: Session, hours: int = 24) -> list[News]:
    since = datetime.now(UTC) - timedelta(hours=hours)
    return list(
        session.execute(
            select(News).where(News.published_at >= since).order_by(News.published_at.desc())
        ).scalars()
    )


def sentiment_csv_path(settings: Settings) -> Path:
    return REPO_ROOT / settings.freqtrade_user_data / "data" / "sentiment.csv"


def append_sentiment(path: Path, day: str, sentiments: list[PairSentiment]) -> int:
    """Ajoute (date, pair, score) au CSV, en remplacant les lignes du meme jour."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []
    if path.exists():
        with path.open() as f:
            rows = [r for r in csv.DictReader(f) if r.get("date") != day]
    for s in sentiments:
        rows.append({"date": day, "pair": s.pair, "score": f"{s.score:.3f}"})
    rows.sort(key=lambda r: (r["date"], r["pair"]))
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "pair", "score"])
        w.writeheader()
        w.writerows(rows)
    # copie aussi dans data/sentiment.csv (spec) pour le control plane
    mirror = get_settings().data_dir / "sentiment.csv"
    mirror.parent.mkdir(parents=True, exist_ok=True)
    mirror.write_text(path.read_text())
    return len(sentiments)


def run_veille(
    session: Session,
    llm: LlmClient | None = None,
    settings: Settings | None = None,
    pairs: list[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    s = settings or get_settings()
    now = now or datetime.now(UTC)
    day = now.date().isoformat()
    pairs = pairs or DEFAULT_PAIRS
    news = recent_news(session)
    client = llm or get_llm()
    report: VeilleReport | None = None
    if client.available and news:
        payload = {
            "pairs": pairs,
            "news": [
                {"source": n.source, "title": n.title, "published_at": n.published_at.isoformat()}
                for n in news[:80]
            ],
        }
        try:
            report = client.call_json(
                session,
                "veille",
                SYSTEM,
                json.dumps(payload, ensure_ascii=False),
                VeilleReport,
                max_tokens=2000,
            )
        except LlmUnavailableError as exc:
            log.info("veille_skipped", reason=str(exc))
        except Exception as exc:  # noqa: BLE001
            log.warning("veille_failed", error=str(exc)[:200])
    if report is None:
        sentiments = [PairSentiment(pair=p, score=0.0, rationale="pas d'analyse") for p in pairs]
        summary = f"Veille du {day} : {len(news)} news collectees, pas d'analyse LLM."
        alerts: list[OpsAlert] = []
    else:
        known = {ps.pair: ps for ps in report.sentiments}
        sentiments = [known.get(p, PairSentiment(pair=p, score=0.0)) for p in pairs]
        summary = report.summary
        alerts = report.ops_alerts
    n = append_sentiment(sentiment_csv_path(s), day, sentiments)
    for a in alerts:
        emit(
            session,
            "exchange_rule_change",
            a.severity,
            {"exchange": a.exchange, "title": a.title, "why": a.why},
            action="review",
        )
    out_dir = s.data_dir / "veille"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{day}.json").write_text(
        json.dumps(
            {
                "summary": summary,
                "sentiments": [x.model_dump() for x in sentiments],
                "ops_alerts": [a.model_dump() for a in alerts],
                "news_count": len(news),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    log.info("veille_done", day=day, news=len(news), sentiments=n, alerts=len(alerts))
    return {
        "day": day,
        "news": len(news),
        "sentiments": n,
        "alerts": len(alerts),
        "summary": summary,
    }
