# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Collecte des funding rates des perpetuels (Bybit public, ccxt) dans la table funding_rates.

Avant ADR-037, la table n'etait remplie que par `scripts/backfill_funding.py`, lance a la main :
elle s'arretait au 2026-09-13. `sync_funding` reprend chaque paire a son dernier horodatage
stocke (idempotent, upsert) et sert au script comme au job horaire `funding_sync`.

Univers : les perpetuels de `data/pairs.json` avec leur intervalle de funding (8 h ou 4 h). Ce
module ne reecrit jamais `data/pairs.json` (seul le script complet, sans `--symbols`, le fait).
Lecture seule cote exchange : aucun ordre, aucune cle requise.
"""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.models import FundingRate
from app.strategies.funding_arb import annualize

log = get_logger(__name__)

PAGE_LIMIT = 200
DEFAULT_DAYS = 730


@dataclass(frozen=True)
class FundingPair:
    perp: str  # ex. BTC/USDT:USDT
    interval_h: float  # intervalle de funding (8 ou 4 h)


def funding_universe() -> list[FundingPair]:
    """Perpetuels de data/pairs.json ; liste vide si le fichier manque ou est illisible."""
    path = get_settings().data_dir / "pairs.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        log.warning("funding_universe_missing", path=str(path))
        return []
    out: list[FundingPair] = []
    for item in data if isinstance(data, list) else []:
        perp = item.get("perp") if isinstance(item, dict) else None
        if isinstance(perp, str) and perp:
            out.append(FundingPair(perp, float(item.get("funding_interval_hours") or 8.0)))
    return out


def last_ts(exchange_id: str, pair: str) -> datetime | None:
    with session_scope() as s:
        val = s.execute(
            select(func.max(FundingRate.ts)).where(
                FundingRate.exchange == exchange_id, FundingRate.pair == pair
            )
        ).scalar()
    if val is None:
        return None
    return val if val.tzinfo else val.replace(tzinfo=UTC)


def upsert(exchange_id: str, pair: str, rows: Sequence[dict[str, Any]], interval_h: float) -> int:
    values = [
        {
            "exchange": exchange_id,
            "pair": pair,
            "ts": datetime.fromtimestamp(r["timestamp"] / 1000, tz=UTC),
            "rate": float(r["fundingRate"]),
            "annualized": annualize(float(r["fundingRate"]), interval_h),
        }
        for r in rows
        if r.get("fundingRate") is not None and r.get("timestamp") is not None
    ]
    if not values:
        return 0
    with session_scope() as s:
        stmt = insert(FundingRate).values(values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["exchange", "pair", "ts"],
            set_={"rate": stmt.excluded.rate, "annualized": stmt.excluded.annualized},
        )
        s.execute(stmt)
    return len(values)


def backfill_pair(ex: Any, exchange_id: str, pair: str, interval_h: float, since_ms: int) -> int:
    """Pages de 200 depuis le dernier horodatage stocke (ou `since_ms`) jusqu'a maintenant."""
    resume = last_ts(exchange_id, pair)
    cursor = max(since_ms, int(resume.timestamp() * 1000) + 1) if resume else since_ms
    total = 0
    now_ms = int(time.time() * 1000)
    while cursor < now_ms:
        rows = ex.fetch_funding_rate_history(pair, since=cursor, limit=PAGE_LIMIT)
        if not rows:
            break
        total += upsert(exchange_id, pair, rows, interval_h)
        newest = max(int(r["timestamp"]) for r in rows)
        if newest < cursor:
            break
        cursor = newest + 1
        if len(rows) < 2:
            break
    return total


def sync_funding(
    ex: Any | None = None,
    pairs: Sequence[FundingPair] | None = None,
    days: int = DEFAULT_DAYS,
) -> dict[str, int]:
    """Met a jour chaque paire depuis son dernier funding stocke. Renvoie {paire: lignes}.
    Une paire en erreur est journalisee et n'arrete pas les autres."""
    settings = get_settings()
    if ex is None:
        from app.core.exchange import make_exchange

        ex = make_exchange(settings)
    universe = list(pairs) if pairs is not None else funding_universe()
    since_ms = int((time.time() - days * 86_400) * 1000)
    out: dict[str, int] = {}
    for p in universe:
        try:
            out[p.perp] = backfill_pair(ex, settings.exchange, p.perp, p.interval_h, since_ms)
        except Exception as exc:  # noqa: BLE001
            log.warning("funding_sync_pair_failed", pair=p.perp, error=str(exc)[:200])
    log.info("funding_sync", pairs=len(universe), rows=sum(out.values()))
    return out
