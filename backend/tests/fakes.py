# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Doubles de test partages (donnees de marche, moteurs)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.engines.base import Engine, EnginePnl, EnginePosition, EngineStatus
from app.engines.market_data import FundingHistory

H8 = 8 * 3_600_000


class FakeMarketData:
    def __init__(self, rates: dict[str, list[float]], prices: dict[str, float]) -> None:
        self.rates = rates
        self.price_map = prices
        self.calls = 0

    def funding_history(self, pair: str, days: int) -> FundingHistory:
        r = self.rates.get(pair, [])
        ts = [1_700_000_000_000 + i * H8 for i in range(len(r))]
        return FundingHistory(pair, tuple(r), tuple(ts), 8.0)

    def prices(self, symbols: list[str]) -> dict[str, float]:
        self.calls += 1
        return {s: self.price_map[s] for s in symbols if s in self.price_map}

    def add_funding(self, pair: str, rate: float) -> None:
        self.rates.setdefault(pair, []).append(rate)


class FakeEngine(Engine):
    def __init__(self, name: str, status: str = "running") -> None:
        self.name = name
        self._status = status
        self._positions: list[EnginePosition] = []
        self.started = False
        self.stopped = False

    def set_positions(self, positions: list[EnginePosition]) -> None:
        self._positions = positions

    def status(self) -> EngineStatus:
        return EngineStatus(name=self.name, status=self._status, last_seen=datetime.now(UTC))

    def positions(self) -> list[EnginePosition]:
        return list(self._positions)

    def pnl(self) -> EnginePnl:
        return EnginePnl(
            unrealized=sum(p.unrealized_pnl for p in self._positions),
            exposure_usd=sum(p.notional_usd for p in self._positions),
            equity_usd=1000.0 + sum(p.unrealized_pnl for p in self._positions),
            initial_capital_usd=1000.0,
        )

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True


def ext_position(
    pair: str, qty: float, unreal: float = 0.0, ext_id: str | None = None
) -> EnginePosition:
    return EnginePosition(
        external_id=ext_id or f"hb:{pair}",
        pair=pair,
        strategy="funding_arb",
        qty=qty,
        entry_price=100.0,
        mark_price=101.0,
        notional_usd=qty * 101.0,
        unrealized_pnl=unreal,
        opened_at=datetime.now(UTC),
        inputs={"source": "test"},
    )
