# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Recuperation des bougies 1 minute (Bybit public, ccxt) vers le store de l'arene.

Utilise par scripts/backfill_arena_1m.py (historique) et par le job incremental du scheduler.
Seules les bougies closes sont stockees (ts + 60 s <= maintenant). Chaque requete couvre une
fenetre explicite [cursor, cursor + limit minutes), donc une fenetre vide (paire pas encore
listee, maintenance) fait avancer le curseur sans boucler. Le rate limit est celui de ccxt
(enableRateLimit, voir core/exchange.make_exchange).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol

from app.arena.store import STEP_MS, CandleStore
from app.arena.universe import ARENA_TIMEFRAME
from app.core.logging import get_logger

log = get_logger(__name__)

BYBIT_MAX_LIMIT = 1000
LOG_EVERY_REQUESTS = 50
RETRIES = 5  # attentes de 2, 4, 8, 16 puis 32 s avant d'abandonner la paire


class OhlcvSource(Protocol):
    def fetch_ohlcv(
        self, symbol: str, timeframe: str, since: int, limit: int, params: dict[str, Any]
    ) -> list[list[float]]: ...


def wall_clock_ms() -> int:
    return int(time.time() * 1000)


def _iso(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC).isoformat()


def _fetch_with_retry(
    ex: OhlcvSource,
    pair: str,
    since: int,
    limit: int,
    until: int,
    retries: int,
    sleep: Callable[[float], None],
) -> list[list[float]]:
    """Requete kline avec reprise sur erreur passagere (timeout, coupure reseau)."""
    attempt = 0
    while True:
        try:
            return ex.fetch_ohlcv(
                pair, ARENA_TIMEFRAME, since=since, limit=limit, params={"until": until}
            )
        except Exception as exc:
            if attempt >= retries:
                raise
            attempt += 1
            wait = float(2**attempt)
            log.warning(
                "arena_1m_retry", pair=pair, attempt=attempt, wait_s=wait, error=str(exc)[:200]
            )
            sleep(wait)


def closed_rows(rows: Sequence[Sequence[float]], now_ms: int) -> list[Sequence[float]]:
    """Garde les bougies closes : la bougie en cours n'est jamais stockee."""
    return [r for r in rows if int(r[0]) + STEP_MS <= now_ms]


def fetch_segment(
    ex: OhlcvSource,
    store: CandleStore,
    pair: str,
    start_ms: int,
    end_ms: int,
    now_ms: int,
    *,
    limit: int = BYBIT_MAX_LIMIT,
    max_requests: int | None = None,
    clock: Callable[[], int] = wall_clock_ms,
    retries: int = RETRIES,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Recupere les bougies de [start_ms, end_ms) par fenetres de `limit` minutes."""
    cursor = (start_ms // STEP_MS) * STEP_MS
    end = min(end_ms, now_ms)
    added = 0
    requests = 0
    while cursor < end and cursor + STEP_MS <= now_ms:
        if max_requests is not None and requests >= max_requests:
            break
        until = min(cursor + limit * STEP_MS, end) - 1
        rows = _fetch_with_retry(ex, pair, cursor, limit, until, retries, sleep)
        requests += 1
        kept = [r for r in closed_rows(rows, now_ms) if cursor <= int(r[0]) <= until]
        added += store.write(pair, kept, ingested_at_ms=clock())
        cursor = until + 1
        if requests % LOG_EVERY_REQUESTS == 0:
            log.info("arena_1m_progress", pair=pair, cursor=_iso(cursor), added=added)
    return added


def backfill_pair(
    ex: OhlcvSource,
    store: CandleStore,
    pair: str,
    since_ms: int,
    now_ms: int,
    *,
    limit: int = BYBIT_MAX_LIMIT,
    clock: Callable[[], int] = wall_clock_ms,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Complete l'historique d'une paire depuis since_ms : d'abord avant la premiere bougie
    stockee (si on demande plus loin dans le passe), puis apres la derniere (reprise)."""
    since = (since_ms // STEP_MS) * STEP_MS
    first = store.first_ts(pair)
    last = store.last_ts(pair)
    segments: list[tuple[int, int]] = []
    if first is None or last is None:
        segments.append((since, now_ms))
    else:
        if since < first:
            segments.append((since, first))
        segments.append((max(since, last + STEP_MS), now_ms))
    added = 0
    for start, end in segments:
        added += fetch_segment(
            ex, store, pair, start, end, now_ms, limit=limit, clock=clock, sleep=sleep
        )
    return added


def fill_gaps(
    ex: OhlcvSource,
    store: CandleStore,
    pair: str,
    now_ms: int,
    *,
    limit: int = BYBIT_MAX_LIMIT,
    clock: Callable[[], int] = wall_clock_ms,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Redemande les minutes manquantes entre la premiere et la derniere bougie stockee.
    Un trou qui reste apres ce passage est un trou de la bourse (maintenance, paire inactive)."""
    added = 0
    for gap in store.coverage(pair, now_ms).gaps:
        added += fetch_segment(
            ex, store, pair, gap.start_ms, gap.end_ms, now_ms, limit=limit, clock=clock, sleep=sleep
        )
    return added


def incremental(
    ex: OhlcvSource,
    store: CandleStore,
    pairs: Sequence[str],
    now_ms: int,
    *,
    limit: int = BYBIT_MAX_LIMIT,
    max_requests: int = 3,
    clock: Callable[[], int] = wall_clock_ms,
) -> dict[str, int]:
    """Dernieres bougies de chaque paire deja backfillee, depuis sa derniere bougie stockee.
    Au plus max_requests requetes par paire et par passage : un retard se rattrape en
    plusieurs passages, sans trou. Une paire jamais backfillee est laissee au script."""
    report: dict[str, int] = {}
    for pair in pairs:
        last = store.last_ts(pair)
        if last is None:
            report[pair] = 0
            continue
        try:
            report[pair] = fetch_segment(
                ex,
                store,
                pair,
                last + STEP_MS,
                now_ms,
                now_ms,
                limit=limit,
                max_requests=max_requests,
                clock=clock,
                retries=1,  # le passage suivant (5 min plus tard) reprend de toute facon
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("arena_1m_incremental_failed", pair=pair, error=str(exc)[:200])
            report[pair] = 0
    return report
