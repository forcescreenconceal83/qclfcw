# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Point d'entree FastAPI du control plane."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.arena import router as arena_router
from app.api.arena_engine import router as arena_engine_router
from app.api.arena_settings import router as arena_settings_router
from app.api.autobot import router as autobot_router
from app.api.backtests import router as backtests_router
from app.api.candidates import router as candidates_router
from app.api.engines import router as engines_router
from app.api.health import router as health_router
from app.api.journal import router as journal_router
from app.api.news import router as news_router
from app.api.portfolio import router as portfolio_router
from app.api.positions import router as positions_router
from app.api.postmortems import router as postmortems_router
from app.api.revolutx import router as revolutx_router
from app.api.risk import router as risk_router
from app.api.satellite import router as satellite_router
from app.api.settings import router as settings_router
from app.core.config import get_settings
from app.core.db import init_db
from app.core.logging import configure_logging, get_logger
from app.core.notify import Notification, get_dispatcher, publish
from app.core.scheduler import start_scheduler, stop_scheduler
from app.core.secrets import load_and_apply

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    applied = load_and_apply()
    log.info("startup", mode=settings.mode, exchange=settings.exchange, overrides=applied)
    dispatcher = get_dispatcher()
    dispatcher.start()
    publish(
        Notification(
            category="ops",
            severity="info",
            title="Maz CryptoBot demarre",
            body=f"Mode {settings.mode}, exchange {settings.exchange}.",
            dedup_key="startup",
        )
    )
    start_scheduler()
    yield
    stop_scheduler()
    dispatcher.stop()
    log.info("shutdown")


def create_app() -> FastAPI:
    app = FastAPI(title="Maz CryptoBot control plane", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5174", "http://127.0.0.1:5174"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(portfolio_router)
    app.include_router(positions_router)
    app.include_router(engines_router)
    app.include_router(risk_router)
    app.include_router(journal_router)
    app.include_router(backtests_router)
    app.include_router(candidates_router)
    app.include_router(satellite_router)
    app.include_router(postmortems_router)
    app.include_router(settings_router)
    app.include_router(revolutx_router)
    app.include_router(news_router)
    app.include_router(autobot_router)
    app.include_router(arena_router)
    app.include_router(arena_engine_router)
    app.include_router(arena_settings_router)
    return app


app = create_app()
