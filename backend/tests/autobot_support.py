# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Donnees partagees des tests AutoCryptoBot : marche factice Revolut X."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

NOW = datetime(2026, 9, 14, 12, 2, tzinfo=UTC)
NOW_MS = int(NOW.timestamp() * 1000)
HOUR = 3_600_000
DAY = 86_400_000


class FakeMarket:
    """Majeures en tendance haussiere (BTC, ETH) et baissiere (SOL), bougies jour et heure."""

    def __init__(self) -> None:
        self.mids = {"BTC/USD": 60_000.0, "ETH/USD": 3_000.0, "SOL/USD": 100.0, "XRP/USD": 1.0}
        self.trend = {"BTC/USD": 1.01, "ETH/USD": 1.005, "SOL/USD": 0.99, "XRP/USD": 1.008}
        self.orders_sent: list[Any] = []

    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        return [
            {
                "symbol": s,
                "bid": str(m * 0.999),
                "ask": str(m * 1.001),
                "mid": str(m),
                "last_price": str(m),
                "quote_volume_24h": "1000000",
            }
            for s, m in self.mids.items()
        ]

    def candles(self, symbol: str, interval: int, since: int, until: int) -> list[dict[str, Any]]:
        step = interval * 60_000
        last = (until // step) * step - step
        n = 250 if interval == 1440 else 80
        mid, k = (
            self.mids[symbol],
            self.trend[symbol] if interval == 1440 else self.trend[symbol] ** 0.2,
        )
        rows = []
        for i in range(n):
            ts = last - (n - 1 - i) * step
            c = mid / k ** (n - 1 - i)
            if since <= ts <= until:
                rows.append(
                    {
                        "start": ts,
                        "open": c,
                        "high": c * 1.001,
                        "low": c * 0.999,
                        "close": c,
                        "volume": "10",
                    }
                )
        return rows
