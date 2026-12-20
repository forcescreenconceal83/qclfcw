# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Appui des tests de l'arene : bougies minute synthetiques et run nocturne miniature."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.arena.nightly import NightlyConfig
from app.arena.store import STEP_MS, CandleStore

MINI_PAIRS = ("BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT")
DAY0 = date(2026, 6, 1)
DAYS = 7
RUN_DATE = date(2026, 6, 8)  # lendemain de la derniere bougie


def day0_ms() -> int:
    return int(datetime(DAY0.year, DAY0.month, DAY0.day, tzinfo=UTC).timestamp() * 1000)


def synthetic_store(
    root: Path, pairs: tuple[str, ...] = MINI_PAIRS, days: int = DAYS
) -> CandleStore:
    """Marches aleatoires minute deterministes (une graine par paire), a partir de DAY0."""
    store = CandleStore(root)
    n = days * 1440
    ts = day0_ms() + np.arange(n, dtype=np.int64) * STEP_MS
    for k, pair in enumerate(pairs):
        rng = np.random.default_rng(100 + k)
        close = (100.0 + 10 * k) * np.exp(np.cumsum(rng.normal(0.0, 0.0015, n)))
        opn = np.concatenate(([close[0]], close[:-1]))
        high = np.maximum(opn, close) * (1 + np.abs(rng.normal(0, 0.0005, n)))
        low = np.minimum(opn, close) * (1 - np.abs(rng.normal(0, 0.0005, n)))
        vol = rng.uniform(5, 50, n)
        rows = np.column_stack((ts.astype(np.float64), opn, high, low, close, vol)).tolist()
        store.write(pair, rows, ingested_at_ms=int(ts[-1]) + STEP_MS)
    return store


def mini_config(**kw: object) -> NightlyConfig:
    base: dict[str, object] = {
        "size": 20,
        "top_n": 10,
        "lookback_days": 30,
        "warmup_days": 1.0,
        "pairs": MINI_PAIRS,
        "judge_overrides": {"selection_days": 2, "test_days": 1, "vault_days": 1, "neighbors_k": 2},
        "lgbm": False,  # reentrainement LightGBM : teste a part (test_arena_lgbm)
        "rounds_per_day": 1,  # tours supplementaires : testes a part
        "offspring_share": 0.5,
    }
    return NightlyConfig(**(base | kw))  # type: ignore[arg-type]


def factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
