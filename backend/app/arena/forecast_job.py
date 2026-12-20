# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Job des previsions "en direct" du zoo (ADR-031, etage 2) : toutes les 15 minutes, chaque
modele de prevision actif calcule la prevision du dernier instant de la grille pour les paires
de l'univers, en un lot, et l'ajoute a ses fichiers de signaux.

Tourne dans le processus du control plane : il aligne d'abord arena_models sur le registre
(seule ecriture SQLite), puis lit les statuts. Les modeles charges restent en memoire d'un
passage a l'autre. Sans torch (image a reconstruire), le scheduler met le job en veille.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.arena.models.base import ForecastModel
from app.arena.models.registry import (
    ModelInfo,
    forecast_models,
    load_forecast_model,
    sync_registry,
    weights_ready,
)
from app.arena.signals import SignalStore, compute_live
from app.arena.store import CandleStore
from app.arena.universe import arena_pairs
from app.core.logging import get_logger
from app.models import ArenaModel

log = get_logger(__name__)

_loaded: dict[str, ForecastModel] = {}


def active_forecast_models(db: Session) -> list[ModelInfo]:
    statuses = {m.key: m.status for m in db.execute(select(ArenaModel)).scalars()}
    return [m for m in forecast_models() if statuses.get(m.key, m.default_status) == "active"]


def run_live_forecasts(
    db: Session,
    data_dir: Path | None = None,
    now_ms: int | None = None,
    loader: Callable[[ModelInfo, Path], ForecastModel] = load_forecast_model,
) -> dict[str, Any]:
    from app.core.config import get_settings

    root_dir = data_dir or get_settings().data_dir
    sync_registry(db)
    candles = CandleStore(root_dir / "arena")
    signals = SignalStore(root_dir / "arena")
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    pairs = arena_pairs()
    report: dict[str, Any] = {}
    for info in active_forecast_models(db):
        if not weights_ready(info, root_dir):
            report[info.key] = "poids absents"
            continue
        model = _loaded.get(info.key)
        if model is None or model.version != info.version:
            model = loader(info, root_dir)
            _loaded[info.key] = model
        t0 = time.perf_counter()
        written = compute_live(model, candles, signals, pairs, now)
        report[info.key] = {
            "pairs": sum(1 for n in written.values() if n > 0),
            "seconds": round(time.perf_counter() - t0, 2),
        }
    return report
