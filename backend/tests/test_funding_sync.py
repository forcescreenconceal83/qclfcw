# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Collecte du funding (ADR-037) : reprise au dernier stocke, idempotence, pairs.json intact."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core import funding
from app.models import FundingRate

H = 3_600_000
T0 = int(datetime(2026, 9, 13, 8, tzinfo=UTC).timestamp() * 1000)


class FakeExchange:
    """Funding toutes les 8 h jusqu'a `end_ms`, pages de `limit`."""

    def __init__(self, end_ms: int) -> None:
        self.end_ms = end_ms
        self.calls: list[int] = []

    def fetch_funding_rate_history(self, pair: str, since: int, limit: int) -> list[dict[str, Any]]:
        self.calls.append(since)
        first = T0 + ((max(since, T0) - T0 + 8 * H - 1) // (8 * H)) * 8 * H
        out = []
        ts = first
        while ts <= self.end_ms and len(out) < limit:
            out.append({"timestamp": ts, "fundingRate": 0.0001})
            ts += 8 * H
        return out


def _count(session: Session) -> int:
    return int(session.execute(select(func.count()).select_from(FundingRate)).scalar_one())


def test_sync_resumes_from_last_stored_and_is_idempotent(
    engine: Engine, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = T0 + 60 * 24 * H  # deux mois apres le dernier funding stocke
    monkeypatch.setattr(funding.time, "time", lambda: end / 1000 + 60)
    pairs = [funding.FundingPair("BTC/USDT:USDT", 8.0)]
    ex = FakeExchange(end_ms=T0)
    funding.sync_funding(ex, pairs, days=90)  # premier funding seulement
    assert _count(session) == 1
    ex = FakeExchange(end_ms=end)
    out = funding.sync_funding(ex, pairs, days=90)
    assert out["BTC/USDT:USDT"] == 180  # 60 jours x 3 par jour, sans le premier
    assert ex.calls[0] == T0 + 1  # reprise juste apres le dernier stocke
    assert _count(session) == 181
    again = funding.sync_funding(FakeExchange(end_ms=end), pairs, days=90)
    assert again["BTC/USDT:USDT"] == 0 and _count(session) == 181
    last = session.execute(select(func.max(FundingRate.ts))).scalar_one()
    assert last.replace(tzinfo=UTC) == datetime.fromtimestamp(end / 1000, UTC)


def test_failing_pair_does_not_stop_the_others(
    engine: Engine, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(funding.time, "time", lambda: T0 / 1000 + 60)

    class Flaky(FakeExchange):
        def fetch_funding_rate_history(
            self, pair: str, since: int, limit: int
        ) -> list[dict[str, Any]]:
            if pair.startswith("ETH"):
                raise RuntimeError("timeout")
            return super().fetch_funding_rate_history(pair, since, limit)

    pairs = [funding.FundingPair("ETH/USDT:USDT", 8.0), funding.FundingPair("SOL/USDT:USDT", 8.0)]
    out = funding.sync_funding(Flaky(end_ms=T0), pairs, days=1)
    assert "ETH/USDT:USDT" not in out and out["SOL/USDT:USDT"] == 1


def test_universe_reads_pairs_json_without_rewriting_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = [
        {"base": "BTC", "perp": "BTC/USDT:USDT", "funding_interval_hours": 8.0},
        {"base": "ENA", "perp": "ENA/USDT:USDT", "funding_interval_hours": 4.0},
    ]
    path = tmp_path / "pairs.json"
    path.write_text(json.dumps(data))
    before = path.read_text()

    class S:
        data_dir = tmp_path

    monkeypatch.setattr(funding, "get_settings", lambda: S())
    assert funding.funding_universe() == [
        funding.FundingPair("BTC/USDT:USDT", 8.0),
        funding.FundingPair("ENA/USDT:USDT", 4.0),
    ]
    assert path.read_text() == before
    (tmp_path / "pairs.json").unlink()
    assert funding.funding_universe() == []
