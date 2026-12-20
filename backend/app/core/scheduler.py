# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Planificateur APScheduler : un seul process, jobs idempotents, chaque job ouvre sa session."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, JobExecutionEvent
from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger

log = get_logger(__name__)

_scheduler: BackgroundScheduler | None = None


def job_core_paper_tick() -> None:
    from app.engines.registry import build_core_paper

    with session_scope() as s:
        result = build_core_paper(s).tick()
    log.info("core_paper_tick", **result)


def job_sync_engines() -> None:
    from app.engines.registry import external_engines
    from app.jobs.sync_engines import run_sync

    with session_scope() as s:
        report = run_sync(s, external_engines())
    log.info("sync_engines", **report)


def job_reconcile() -> None:
    from app.reconcile.job import run_reconcile

    with session_scope() as s:
        report = run_reconcile(s)
    log.info("reconcile", **report)


def job_pnl_daily() -> None:
    from app.engines.registry import _market_data, build_core_paper, external_engines
    from app.jobs.pnl_daily import upsert_pnl_daily

    today = datetime.now(UTC).date()
    try:
        btc = _market_data().prices(["BTC/USDT"]).get("BTC/USDT")
    except Exception as exc:  # noqa: BLE001
        log.warning("btc_price_failed", error=str(exc))
        btc = None
    from app.satellite.jobs import build_satellite

    with session_scope() as s:
        core = build_core_paper(s)
        upsert_pnl_daily(s, core.name, today, core.pnl(), btc)
        sat = build_satellite(s)
        upsert_pnl_daily(s, sat.name, today, sat.pnl(), btc)
        for eng in external_engines():
            if eng.status().status in {"offline", "unknown", "error"}:
                continue
            upsert_pnl_daily(s, eng.name, today, eng.pnl(), btc)
    log.info("pnl_daily", date=today.isoformat())


def job_risk_monitor() -> None:
    from app.engines.registry import build_core_paper, external_engines
    from app.risk.monitor import run_monitor

    with session_scope() as s:
        report = run_monitor(s, build_core_paper(s), external_engines())
    log.info("risk_monitor", **report)


def job_satellite_sourcing() -> None:
    from app.satellite.jobs import job_sourcing

    with session_scope() as s:
        report = job_sourcing(s)
    log.info("satellite_sourcing", **report)


def job_satellite_filters() -> None:
    from app.satellite.jobs import job_filters, job_scoring

    with session_scope() as s:
        report = job_filters(s)
        scored = job_scoring(s)
    log.info("satellite_filters", **report, **{f"scoring_{k}": v for k, v in scored.items()})


def job_satellite_execution() -> None:
    from app.satellite.jobs import job_execution

    with session_scope() as s:
        report = job_execution(s)
    log.info("satellite_execution", **report)


def job_explications() -> None:
    from app.agents.explication import explain_pending

    with session_scope() as s:
        report = explain_pending(s)
    if report["opened"] or report["closed"]:
        log.info("explications", **report)


def job_veille() -> None:
    from app.agents.veille import run_veille

    with session_scope() as s:
        report = run_veille(s)
    log.info("veille", **{k: v for k, v in report.items() if k != "summary"})


def job_postmortem() -> None:
    from app.agents.postmortem import run_postmortem

    with session_scope() as s:
        pm = run_postmortem(s)
    log.info("postmortem", week=pm.week)


def job_revolutx() -> None:
    from app.revolutx.service import is_configured, run_full_sync

    if not is_configured():
        return
    report = run_full_sync()
    log.info("revolutx", **{k: v for k, v in report.items() if k != "error"})


def job_news() -> None:
    """News hierarchisees (processus separe, ADR-023), score LLM des actifs et etude IA."""
    from app.research.cli import run_in_subprocess
    from app.revolutx.service import news_scoring_pass, opportunity_study_pass

    code = run_in_subprocess("news", timeout_s=900)
    with session_scope() as s:
        scored = news_scoring_pass(s)
    # etude IA des opportunites : 12 h minimum entre deux etudes (ADR-023)
    with session_scope() as s:
        studied = opportunity_study_pass(s)
    log.info(
        "news",
        collect_code=code,
        opportunities_studied=studied.get("studied", 0),
        **scored,
    )


def job_daily_summary() -> None:
    from app.jobs.daily_summary import run_daily_summary

    with session_scope() as s:
        run_daily_summary(s)


_digest_sent_day: str | None = None


def job_news_digest_morning() -> None:
    """Resume IA du matin a l'heure choisie (heure de Paris), envoye sur Discord (ADR-027)."""
    global _digest_sent_day
    from app.agents.news_digest import morning_digest
    from app.jobs.daily_summary import PARIS, due

    now = datetime.now(UTC)
    if not due(now, get_settings().news_digest_time, _digest_sent_day, fallback=(7, 0)):
        return
    _digest_sent_day = now.astimezone(PARIS).date().isoformat()
    with session_scope() as s:
        morning_digest(s, now=now)


def job_news_digest() -> None:
    from app.agents.news_digest import run_digest

    with session_scope() as s:
        run_digest(s)


def _autobot_cycle(kind: str) -> None:
    from app.engines.autobot import active_run, run_cycle
    from app.revolutx import service

    with session_scope() as s:
        if active_run(s) is None or not service.is_configured():
            return
    client = service.build_client()
    try:
        with session_scope() as s:
            run_cycle(s, client, kind=kind)
    finally:
        client.close()


def job_autobot_hourly() -> None:
    """AutoCryptoBot (ADR-028, mode ombre) : cycle complet apres chaque cloture horaire."""
    _autobot_cycle("hourly")


def job_autobot_stops() -> None:
    """Stops de la poche AutoCryptoBot toutes les 5 minutes."""
    _autobot_cycle("stops")


def job_autobot_outlook() -> None:
    """Convictions IA du bot toutes les 4 h, seulement si un run est actif."""
    from app.agents.autobot_outlook import run_outlook
    from app.engines.autobot import active_run

    with session_scope() as s:
        if active_run(s) is not None:
            run_outlook(s)


def job_research_assets() -> None:
    """DefiLlama, CoinGecko et DexScreener dans un processus separe (l'API reste reactive)."""
    from app.research.cli import run_in_subprocess

    code = run_in_subprocess("assets")
    log.info("research_assets_job", code=code)


def job_funding_sync() -> None:
    """Funding rates des perpetuels de data/pairs.json, repris au dernier stocke (ADR-037)."""
    from app.core.funding import sync_funding

    sync_funding()


def job_arena_1m() -> None:
    """AI Arena : dernieres bougies 1 minute des 20 paires (fichiers numpy, pas de SQLite)."""
    try:
        from app.arena.jobs import run_incremental_1m
    except ImportError as exc:  # image sans numpy : reconstruire le conteneur (ADR-031)
        log.warning("arena_1m_unavailable", error=str(exc)[:200])
        return
    report = run_incremental_1m()
    log.info("arena_1m", **report)


MAX_ARENA_ROUNDS = 10  # borne haute de `rounds_per_day` (arena/settings.py)


def job_arena_nightly() -> None:
    """AI Arena : generation du jour de l'etage 1 (passe rapide, passe fine, juge, promotion).
    En veille avec un avertissement sans numpy, pandas ou vectorbt, ou avec moins de 5 paires."""
    try:
        from app.arena.nightly import run_nightly
    except ImportError as exc:  # image sans numpy : reconstruire le conteneur (ADR-031)
        log.warning("arena_nightly_unavailable", error=str(exc)[:200])
        return
    # tous les tours de la date (ADR-033) : run_nightly lance le tour suivant et renvoie
    # `already_done` une fois le plafond `rounds_per_day` atteint
    for _ in range(MAX_ARENA_ROUNDS):
        report = run_nightly()
        log.info("arena_nightly", **report)
        if report.get("status") != "done":
            break


def job_arena_forecasts() -> None:
    """AI Arena : prevision en direct de chaque modele actif du zoo (toutes les 15 min)."""
    try:
        import torch  # noqa: F401

        from app.arena.forecast_job import run_live_forecasts
    except ImportError as exc:  # image sans torch : reconstruire le conteneur (ADR-031)
        log.warning("arena_forecasts_unavailable", error=str(exc)[:200])
        return
    with session_scope() as s:
        report = run_live_forecasts(s)
    log.info("arena_forecasts", **report)


def job_arena_sentiment() -> None:
    """AI Arena : sentiment CryptoBERT des news arrivees depuis le dernier passage."""
    try:
        import torch  # noqa: F401

        from app.arena.sentiment import run_sentiment_job
    except ImportError as exc:  # image sans torch : reconstruire le conteneur (ADR-031)
        log.warning("arena_sentiment_unavailable", error=str(exc)[:200])
        return
    with session_scope() as s:
        report = run_sentiment_job(s)
    log.info("arena_sentiment", **report)


def job_arena_paper() -> None:
    """AI Arena : runner papier de l'etage 2 (rejoue les minutes depuis le dernier passage).
    En veille avec un avertissement sans numpy."""
    try:
        from app.arena.paper import run_paper
    except ImportError as exc:  # image sans numpy : reconstruire le conteneur (ADR-031)
        log.warning("arena_paper_unavailable", error=str(exc)[:200])
        return
    report = run_paper()
    log.info("arena_paper", **report)


def job_arena_live() -> None:
    """AI Arena : etage 3, argent reel (ADR-041). Ne fait rien et n'appelle pas Revolut X tant
    que le proprietaire n'a pas active l'interrupteur "Live AI Arena"."""
    try:
        from app.arena.live import run_live
    except ImportError as exc:  # image sans numpy
        log.warning("arena_live_unavailable", error=str(exc)[:200])
        return
    report = run_live()
    if report.get("status") != "idle":
        log.info("arena_live", **report)


def job_arena_promotion() -> None:
    """AI Arena : decision hebdomadaire de l'etage 2 (lundi 03:00 UTC, apres le run nocturne).
    Les agents eligibles passent "prets pour le reel" ; si l'interrupteur "Live AI Arena" est
    actif, le meilleur d'entre eux monte a l'etage 3 (ADR-041)."""
    from app.arena.pipeline import run_review

    report = run_review(weekly=True)
    log.info("arena_promotion", **report)


def job_arena_demotions() -> None:
    """AI Arena : retrogradations quotidiennes de l'etage 2 (drawdown, echec net, expiration)."""
    from app.arena.pipeline import run_review

    report = run_review(weekly=False)
    log.info("arena_demotions", **report)


JOB_FAILURES_BEFORE_ALERT = 3
_job_failures: dict[str, int] = {}


def on_job_event(event: JobExecutionEvent) -> None:
    """Compte les echecs consecutifs par job ; alerte ops au 3e echec d'affilee."""
    from app.core.notify import Notification, page_url, publish

    if event.exception is None:
        _job_failures.pop(event.job_id, None)
        return
    n = _job_failures.get(event.job_id, 0) + 1
    _job_failures[event.job_id] = n
    log.warning("job_failed", job=event.job_id, failures=n, error=str(event.exception)[:200])
    if n == JOB_FAILURES_BEFORE_ALERT:
        publish(
            Notification(
                category="ops",
                severity="warning",
                title=f"Job {event.job_id} en echec",
                body=f"{n} echecs d'affilee. Derniere erreur : {str(event.exception)[:300]}",
                url=page_url("/journal"),
                dedup_key=f"job:{event.job_id}",
                dedup_window_s=3600,
            )
        )


def build_scheduler() -> BackgroundScheduler:
    sched = BackgroundScheduler(timezone="UTC")
    sched.add_listener(on_job_event, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)
    sched.add_job(job_sync_engines, "interval", minutes=1, id="sync_engines", max_instances=1)
    sched.add_job(job_core_paper_tick, "interval", minutes=5, id="core_paper_tick", max_instances=1)
    sched.add_job(job_reconcile, "interval", minutes=5, id="reconcile", max_instances=1)
    sched.add_job(job_pnl_daily, "interval", hours=1, id="pnl_daily", max_instances=1)
    sched.add_job(job_risk_monitor, "interval", minutes=1, id="risk_monitor", max_instances=1)
    sched.add_job(
        job_satellite_sourcing, "interval", hours=6, id="satellite_sourcing", max_instances=1
    )
    sched.add_job(
        job_satellite_filters, "interval", hours=1, id="satellite_filters", max_instances=1
    )
    sched.add_job(
        job_satellite_execution, "interval", minutes=5, id="satellite_execution", max_instances=1
    )
    sched.add_job(job_revolutx, "interval", minutes=30, id="revolutx", max_instances=1)
    sched.add_job(job_news, "interval", hours=1, id="news", max_instances=1)
    # Premier passage 10 min apres le demarrage : un redemarrage ne repousse pas de 12 h
    sched.add_job(
        job_research_assets,
        "interval",
        hours=12,
        id="research_assets",
        max_instances=1,
        next_run_time=datetime.now(UTC) + timedelta(minutes=10),
    )
    sched.add_job(job_explications, "interval", minutes=10, id="explications", max_instances=1)
    # verifie chaque minute l'heure du resume (reglable dans Configuration, heure de Paris)
    sched.add_job(job_daily_summary, "interval", minutes=1, id="daily_summary", max_instances=1)
    sched.add_job(
        job_news_digest_morning, "interval", minutes=1, id="news_digest_morning", max_instances=1
    )
    sched.add_job(job_news_digest, "interval", hours=6, id="news_digest", max_instances=1)
    sched.add_job(job_autobot_hourly, "cron", minute=2, id="autobot_hourly", max_instances=1)
    sched.add_job(job_autobot_stops, "interval", minutes=5, id="autobot_stops", max_instances=1)
    sched.add_job(job_autobot_outlook, "interval", hours=4, id="autobot_outlook", max_instances=1)
    sched.add_job(job_arena_1m, "interval", minutes=5, id="arena_1m", max_instances=1)
    sched.add_job(
        job_funding_sync, "cron", minute=7, id="funding_sync", max_instances=1, coalesce=True
    )
    sched.add_job(
        job_arena_nightly,
        "cron",
        hour=2,
        minute=15,
        id="arena_nightly",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )

    # 3 min apres chaque quart d'heure : laisse le temps a arena_1m de recevoir la bougie
    sched.add_job(
        job_arena_forecasts,
        "cron",
        minute="3,18,33,48",
        id="arena_forecasts",
        max_instances=1,
        coalesce=True,
    )
    # etage 2 : au rythme des bougies du store (arena_1m toutes les 5 minutes)
    sched.add_job(
        job_arena_paper, "interval", minutes=5, id="arena_paper", max_instances=1, coalesce=True
    )
    # etage 3 : apres le runner papier (decale d'une minute), inactif sans run reel
    sched.add_job(
        job_arena_live,
        "cron",
        minute="1-59/5",
        id="arena_live",
        max_instances=1,
        coalesce=True,
    )
    # etage 2 vers etage 3 : decision le lundi apres le run nocturne, retrogradations chaque jour
    sched.add_job(
        job_arena_promotion,
        "cron",
        day_of_week="mon",
        hour=3,
        minute=0,
        id="arena_promotion",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    sched.add_job(
        job_arena_demotions,
        "cron",
        hour=3,
        minute=30,
        id="arena_demotions",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    # apres le job news (horaire) : score les nouveaux articles
    sched.add_job(job_arena_sentiment, "cron", minute=40, id="arena_sentiment", max_instances=1)
    sched.add_job(job_veille, "cron", hour=6, minute=30, id="veille", max_instances=1)
    sched.add_job(
        job_postmortem, "cron", day_of_week="mon", hour=7, id="postmortem", max_instances=1
    )
    return sched


def start_scheduler() -> BackgroundScheduler | None:
    global _scheduler
    if not get_settings().scheduler_enabled:
        log.info("scheduler_disabled")
        return None
    _scheduler = build_scheduler()
    _scheduler.start()
    apply_arena_schedule()
    log.info("scheduler_started", jobs=[j.id for j in _scheduler.get_jobs()])
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def jobs_info() -> list[dict[str, Any]]:
    if _scheduler is None:
        return []
    return [
        {"id": j.id, "next_run": j.next_run_time.isoformat() if j.next_run_time else None}
        for j in _scheduler.get_jobs()
    ]


# --- AI Arena : horaire du run nocturne reglable (lot 10.11) ------------------------------------


def reschedule_arena_nightly(hour: int, minute: int) -> datetime | None:
    """Deplace le job arena_nightly (heure UTC). Renvoie la prochaine execution, ou None si le
    planificateur ne tourne pas (tests, SCHEDULER_ENABLED=false)."""
    if _scheduler is None or _scheduler.get_job("arena_nightly") is None:
        return None
    job = _scheduler.reschedule_job("arena_nightly", trigger="cron", hour=hour, minute=minute)
    log.info("arena_nightly_rescheduled", hour=hour, minute=minute)
    next_run: datetime | None = job.next_run_time
    return next_run


def arena_nightly_next_run() -> datetime | None:
    if _scheduler is None:
        return None
    job = _scheduler.get_job("arena_nightly")
    return job.next_run_time if job is not None else None


def apply_arena_schedule() -> None:
    """Au demarrage : horaire du run nocturne lu dans la version active des reglages de l'arene
    (02:15 UTC par defaut). Une erreur de lecture garde l'horaire par defaut."""
    try:
        from app.arena.settings import load_nightly_settings

        with session_scope() as s:
            settings, _ = load_nightly_settings(s)
    except Exception as exc:  # base indisponible ou numpy absent : horaire par defaut
        log.warning("arena_schedule_unavailable", error=str(exc)[:200])
        return
    reschedule_arena_nightly(settings.hour_utc, settings.minute)
