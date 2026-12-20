# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Jobs de l'arene appeles par le scheduler (I/O : bourse et fichiers, aucune ecriture SQLite)."""

from __future__ import annotations

from typing import Any

from app.arena.ingest import incremental, wall_clock_ms
from app.arena.store import CandleStore
from app.arena.universe import arena_pairs
from app.core.logging import get_logger

log = get_logger(__name__)

_exchange: Any = None


def _public_exchange() -> Any:
    """Client ccxt public garde entre deux passages (evite un load_markets toutes les 5 min)."""
    global _exchange
    if _exchange is None:
        from app.core.exchange import make_exchange

        _exchange = make_exchange()
    return _exchange


def run_incremental_1m(store: CandleStore | None = None, ex: Any = None) -> dict[str, Any]:
    """Dernieres bougies 1 minute des paires deja backfillees."""
    st = store or CandleStore()
    report = incremental(ex or _public_exchange(), st, arena_pairs(), wall_clock_ms())
    return {
        "added": sum(report.values()),
        "pairs_updated": sum(1 for n in report.values() if n > 0),
        "pairs_known": sum(1 for p in arena_pairs() if st.last_ts(p) is not None),
    }
