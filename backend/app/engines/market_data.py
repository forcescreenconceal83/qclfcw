# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Fournisseur de donnees de marche (ccxt public). Injectable pour les tests."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.exchange import make_exchange


@dataclass(frozen=True)
class FundingHistory:
    pair: str
    rates: tuple[float, ...]  # du plus ancien au plus recent
    timestamps: tuple[int, ...]
    interval_hours: float


class MarketData(Protocol):
    def funding_history(self, pair: str, days: int) -> FundingHistory: ...

    def prices(self, symbols: list[str]) -> dict[str, float]: ...


class CcxtMarketData:
    def __init__(self, exchange: Any | None = None) -> None:
        self._ex = exchange or make_exchange()
        self._markets_loaded = False

    def _ensure_markets(self) -> None:
        if not self._markets_loaded:
            self._ex.load_markets()
            self._markets_loaded = True

    def funding_history(self, pair: str, days: int) -> FundingHistory:
        self._ensure_markets()
        since = int((time.time() - days * 86400) * 1000)
        rows = self._ex.fetch_funding_rate_history(pair, since=since, limit=200)
        rows = [r for r in rows if r.get("fundingRate") is not None]
        rows.sort(key=lambda r: r["timestamp"])
        rates = tuple(float(r["fundingRate"]) for r in rows)
        ts = tuple(int(r["timestamp"]) for r in rows)
        interval = 8.0
        if len(ts) >= 3:
            gaps = sorted((b - a) / 3_600_000 for a, b in zip(ts[:-1], ts[1:], strict=True))
            med = gaps[len(gaps) // 2]
            if 0.5 <= med <= 24:
                interval = med
        return FundingHistory(pair=pair, rates=rates, timestamps=ts, interval_hours=interval)

    def prices(self, symbols: list[str]) -> dict[str, float]:
        self._ensure_markets()
        out: dict[str, float] = {}
        # Bybit exige des symboles du meme type par appel : spot et swap separes
        swaps = [s for s in symbols if ":" in s]
        spots = [s for s in symbols if ":" not in s]
        tickers: dict[str, Any] = {}
        for batch in (spots, swaps):
            if batch:
                tickers.update(self._ex.fetch_tickers(batch))
        for sym in symbols:
            t = tickers.get(sym)
            if t and t.get("last") is not None:
                out[sym] = float(t["last"])
        return out
