# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.arena.ingest import backfill_pair, closed_rows, fill_gaps, incremental
from app.arena.store import STEP_MS, CandleStore
from app.arena.universe import ARENA_BASES, arena_pairs
from app.core.config import get_settings

T0 = 1_769_903_400_000  # 2026-01-31 23:50 UTC


class FakeExchange:
    """Bourse factice : une bougie par minute dans [listed_ms, now_ms), sauf les trous."""

    def __init__(self, listed_ms: int, now_ms: int, holes: set[int] | None = None) -> None:
        self.listed_ms = listed_ms
        self.now_ms = now_ms
        self.holes = holes or set()
        self.calls: list[tuple[int, int, int]] = []

    def fetch_ohlcv(
        self, pair: str, timeframe: str, since: int, limit: int, params: dict[str, Any]
    ) -> list[list[float]]:
        until = int(params["until"])
        self.calls.append((since, until, limit))
        out: list[list[float]] = []
        t = max(since, self.listed_ms)
        # la bougie en cours (non close) est renvoyee, comme sur une vraie bourse
        while t <= min(until, self.now_ms) and len(out) < limit:
            if t not in self.holes:
                out.append([float(t), 1.0, 2.0, 0.5, 1.5, 3.0])
            t += STEP_MS
        return out


def test_universe_is_twenty_usdt_pairs() -> None:
    pairs = arena_pairs()
    assert len(pairs) == 20 == len(set(pairs))
    assert all(p.endswith("/USDT") for p in pairs)


def test_universe_matches_autobot_majors_when_available() -> None:
    f = get_settings().data_dir / "pairs.json"
    if f.exists():
        bases = {u["base"] for u in json.loads(f.read_text())}
        assert set(ARENA_BASES) == bases


def test_closed_rows_drops_current_candle() -> None:
    now = T0 + 2 * STEP_MS + 30_000
    rows = [[float(T0 + i * STEP_MS), 1, 1, 1, 1, 1] for i in range(3)]
    assert [int(r[0]) for r in closed_rows(rows, now)] == [T0, T0 + STEP_MS]


def test_backfill_pair_fetches_and_resumes(tmp_path: Path) -> None:
    now = T0 + 2500 * STEP_MS + 10_000
    ex = FakeExchange(listed_ms=T0, now_ms=now)
    st = CandleStore(tmp_path)
    n = backfill_pair(ex, st, "BTC/USDT", since_ms=T0, now_ms=now, limit=1000)
    assert n == 2500
    cov = st.coverage("BTC/USDT", now_ms=now)
    assert cov.rows == 2500 and cov.missing_minutes == 0
    # reprise : rien de nouveau, un seul appel au plus
    ex.calls.clear()
    assert backfill_pair(ex, st, "BTC/USDT", since_ms=T0, now_ms=now, limit=1000) == 0
    assert len(ex.calls) <= 1


def test_backfill_pair_skips_empty_windows_before_listing(tmp_path: Path) -> None:
    listed = T0 + 3000 * STEP_MS
    now = listed + 100 * STEP_MS
    ex = FakeExchange(listed_ms=listed, now_ms=now)
    st = CandleStore(tmp_path)
    assert backfill_pair(ex, st, "NEW/USDT", since_ms=T0, now_ms=now, limit=1000) == 100
    assert st.first_ts("NEW/USDT") == listed


def test_backfill_pair_extends_history_backwards(tmp_path: Path) -> None:
    now = T0 + 300 * STEP_MS
    ex = FakeExchange(listed_ms=T0, now_ms=now)
    st = CandleStore(tmp_path)
    backfill_pair(ex, st, "BTC/USDT", since_ms=T0 + 200 * STEP_MS, now_ms=now, limit=1000)
    assert st.first_ts("BTC/USDT") == T0 + 200 * STEP_MS
    backfill_pair(ex, st, "BTC/USDT", since_ms=T0, now_ms=now, limit=1000)
    cov = st.coverage("BTC/USDT", now_ms=now)
    assert cov.first_ts == T0 and cov.missing_minutes == 0 and cov.rows == 300


def test_incremental_caps_requests_and_skips_unknown_pairs(tmp_path: Path) -> None:
    now = T0 + 50 * STEP_MS
    ex = FakeExchange(listed_ms=T0, now_ms=now)
    st = CandleStore(tmp_path)
    st.write("BTC/USDT", [[float(T0), 1, 1, 1, 1, 1]], ingested_at_ms=T0)
    report = incremental(ex, st, ["BTC/USDT", "ETH/USDT"], now_ms=now, limit=20, max_requests=2)
    assert report["BTC/USDT"] == 40  # 2 requetes de 20
    assert report["ETH/USDT"] == 0  # jamais backfillee : laissee au script
    assert len(ex.calls) == 2
    report = incremental(ex, st, ["BTC/USDT"], now_ms=now, limit=20, max_requests=2)
    assert report["BTC/USDT"] == 9  # T0+41 a T0+49 (la bougie T0+50 n'est pas close)


def test_fill_gaps_refetches_missing_minutes(tmp_path: Path) -> None:
    now = T0 + 100 * STEP_MS
    holes = {T0 + i * STEP_MS for i in range(10, 20)}
    st = CandleStore(tmp_path)
    backfill_pair(FakeExchange(T0, now, holes), st, "BTC/USDT", since_ms=T0, now_ms=now)
    assert st.coverage("BTC/USDT", now_ms=now).missing_minutes == 10
    assert fill_gaps(FakeExchange(T0, now), st, "BTC/USDT", now_ms=now) == 10
    assert st.coverage("BTC/USDT", now_ms=now).missing_minutes == 0


def test_run_incremental_job_and_scheduler_entry(tmp_path: Path) -> None:
    from app.arena.ingest import wall_clock_ms
    from app.arena.jobs import run_incremental_1m
    from app.core.scheduler import build_scheduler

    now = wall_clock_ms()
    start = (now // STEP_MS) * STEP_MS - 10 * STEP_MS
    st = CandleStore(tmp_path)
    st.write("BTC/USDT", [[float(start), 1, 1, 1, 1, 1]], ingested_at_ms=start)
    report = run_incremental_1m(store=st, ex=FakeExchange(listed_ms=start, now_ms=now))
    assert report["pairs_known"] == 1 and report["pairs_updated"] == 1
    assert report["added"] == 9
    assert "arena_1m" in {j.id for j in build_scheduler().get_jobs()}


class FlakyExchange(FakeExchange):
    """Echoue `failures` fois avant de repondre (timeout reseau de la bourse)."""

    def __init__(self, listed_ms: int, now_ms: int, failures: int) -> None:
        super().__init__(listed_ms, now_ms)
        self.failures = failures

    def fetch_ohlcv(
        self, pair: str, timeframe: str, since: int, limit: int, params: dict[str, Any]
    ) -> list[list[float]]:
        if self.failures > 0:
            self.failures -= 1
            raise TimeoutError("bybit GET kline")
        return super().fetch_ohlcv(pair, timeframe, since, limit, params)


def test_fetch_segment_retries_transient_errors(tmp_path: Path) -> None:
    now = T0 + 30 * STEP_MS
    waits: list[float] = []
    st = CandleStore(tmp_path)
    ex = FlakyExchange(T0, now, failures=2)
    n = backfill_pair(ex, st, "BTC/USDT", since_ms=T0, now_ms=now, sleep=waits.append)
    assert n == 30
    assert waits == [2.0, 4.0]


def test_fetch_segment_gives_up_after_retries(tmp_path: Path) -> None:
    import pytest

    now = T0 + 30 * STEP_MS
    ex = FlakyExchange(T0, now, failures=10)
    with pytest.raises(TimeoutError):
        backfill_pair(ex, CandleStore(tmp_path), "BTC/USDT", T0, now, sleep=lambda s: None)
