# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from app.arena.store import (
    STEP_MS,
    CandleStore,
    Gap,
    data_status,
    find_gaps,
    month_of,
    pair_key,
)

# 2026-01-31 23:50 UTC : 10 minutes avant le changement de mois
T0 = 1_769_903_400_000


def rows(start_ms: int, n: int, price: float = 100.0) -> list[list[float]]:
    return [
        [float(start_ms + i * STEP_MS), price, price + 1, price - 1, price + 0.5, 10.0]
        for i in range(n)
    ]


def test_pair_key_and_month() -> None:
    assert pair_key("BTC/USDT") == "BTCUSDT"
    assert pair_key("BTC/USDT:USDT") == "BTCUSDTUSDT"
    assert month_of(T0) == "2026-01"
    assert month_of(T0 + 10 * STEP_MS) == "2026-02"


def test_find_gaps() -> None:
    ts = np.array([0, 1, 2, 5, 6, 10], dtype=np.int64) * STEP_MS
    assert find_gaps(ts) == [Gap(3 * STEP_MS, 5 * STEP_MS), Gap(7 * STEP_MS, 10 * STEP_MS)]
    assert find_gaps(ts)[0].minutes == 2
    assert find_gaps(np.array([], dtype=np.int64)) == []
    assert find_gaps(np.arange(5, dtype=np.int64) * STEP_MS) == []


def test_write_splits_by_month_and_reads_window(tmp_path: Path) -> None:
    st = CandleStore(tmp_path)
    assert st.write("BTC/USDT", rows(T0, 20), ingested_at_ms=T0 + 999) == 20
    files = sorted(p.name for p in (tmp_path / "ohlcv" / "BTCUSDT").iterdir())
    assert files == ["2026-01.npz", "2026-02.npz"]
    c = st.read("BTC/USDT", T0 + 5 * STEP_MS, T0 + 15 * STEP_MS)
    assert len(c) == 10
    assert int(c.ts[0]) == T0 + 5 * STEP_MS and int(c.ts[-1]) == T0 + 14 * STEP_MS
    assert c.close.dtype == np.float64 and c.ts.dtype == np.int64
    assert np.all(c.ingested_at == T0 + 999)
    assert np.all(np.diff(c.ts) == STEP_MS)


def test_write_is_idempotent_and_keeps_first_ingestion(tmp_path: Path) -> None:
    st = CandleStore(tmp_path)
    st.write("ETH/USDT", rows(T0, 5), ingested_at_ms=1)
    assert st.write("ETH/USDT", rows(T0, 5, price=999.0), ingested_at_ms=2) == 0
    # chevauchement : seules les 3 nouvelles bougies sont ajoutees
    assert st.write("ETH/USDT", rows(T0 + 3 * STEP_MS, 5), ingested_at_ms=3) == 3
    c = st.read("ETH/USDT", 0, T0 + 100 * STEP_MS)
    assert len(c) == 8
    assert np.all(np.diff(c.ts) == STEP_MS)
    assert float(c.close[0]) == 100.5  # la premiere version est conservee
    assert list(c.ingested_at) == [1, 1, 1, 1, 1, 3, 3, 3]


def test_write_dedups_within_batch_and_sorts(tmp_path: Path) -> None:
    st = CandleStore(tmp_path)
    batch = rows(T0, 3)
    assert st.write("SOL/USDT", [batch[2], batch[0], batch[2], batch[1]], ingested_at_ms=1) == 3
    c = st.read("SOL/USDT", 0, T0 + 10 * STEP_MS)
    assert list(c.ts) == [T0, T0 + STEP_MS, T0 + 2 * STEP_MS]


def test_read_many_and_empty_pairs(tmp_path: Path) -> None:
    st = CandleStore(tmp_path)
    st.write("BTC/USDT", rows(T0, 3), ingested_at_ms=1)
    out = st.read_many(["BTC/USDT", "XRP/USDT"], T0, T0 + 3 * STEP_MS)
    assert len(out["BTC/USDT"]) == 3
    assert len(out["XRP/USDT"]) == 0


def test_coverage_detects_gaps_across_months(tmp_path: Path) -> None:
    st = CandleStore(tmp_path)
    st.write("BTC/USDT", rows(T0, 5), ingested_at_ms=1)  # janvier 23:50 a 23:54
    st.write("BTC/USDT", rows(T0 + 12 * STEP_MS, 3), ingested_at_ms=1)  # fevrier 00:02 a 00:04
    st.write("BTC/USDT", rows(T0 + 20 * STEP_MS, 2), ingested_at_ms=1)
    now = T0 + 23 * STEP_MS
    cov = st.coverage("BTC/USDT", now_ms=now)
    assert cov.first_ts == T0 and cov.last_ts == T0 + 21 * STEP_MS
    assert cov.rows == 10
    assert cov.expected_rows == 22
    assert cov.gaps == [
        Gap(T0 + 5 * STEP_MS, T0 + 12 * STEP_MS),
        Gap(T0 + 15 * STEP_MS, T0 + 20 * STEP_MS),
    ]
    assert cov.missing_minutes == 12
    assert cov.lag_s == 60.0  # derniere bougie 00:11, close a 00:12, maintenant 00:13
    assert cov.months == ["2026-01", "2026-02"]


def test_coverage_of_unknown_pair(tmp_path: Path) -> None:
    cov = CandleStore(tmp_path).coverage("DOGE/USDT", now_ms=T0)
    assert cov.rows == 0 and cov.first_ts is None and cov.last_ts is None and cov.lag_s is None
    assert CandleStore(tmp_path).last_ts("DOGE/USDT") is None


def test_coverage_cache_sees_new_writes(tmp_path: Path) -> None:
    st = CandleStore(tmp_path)
    st.write("BTC/USDT", rows(T0, 2), ingested_at_ms=1)
    assert st.coverage("BTC/USDT", now_ms=T0).rows == 2
    st.write("BTC/USDT", rows(T0 + 2 * STEP_MS, 2), ingested_at_ms=1)
    assert st.coverage("BTC/USDT", now_ms=T0).rows == 4
    assert st.last_ts("BTC/USDT") == T0 + 3 * STEP_MS


def test_atomic_write_leaves_previous_file_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    st = CandleStore(tmp_path)
    st.write("BTC/USDT", rows(T0, 3), ingested_at_ms=1)
    target = tmp_path / "ohlcv" / "BTCUSDT" / "2026-01.npz"
    before = target.read_bytes()
    real_replace = os.replace

    def boom(*args: object, **kwargs: object) -> None:
        raise OSError("disque plein")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        st.write("BTC/USDT", rows(T0 + 3 * STEP_MS, 2), ingested_at_ms=2)
    assert target.read_bytes() == before
    leftovers = [p.name for p in target.parent.iterdir() if p.name != "2026-01.npz"]
    assert leftovers == []
    monkeypatch.setattr(os, "replace", real_replace)
    assert len(st.read("BTC/USDT", 0, T0 + 10 * STEP_MS)) == 3


def test_data_status() -> None:
    fresh = 120.0
    assert data_status([], expected_pairs=20) == "vide"
    assert data_status([None, None], expected_pairs=2) == "vide"
    assert data_status([fresh, fresh], expected_pairs=2) == "à jour"
    assert data_status([fresh, None], expected_pairs=2) == "partiel"
    assert data_status([fresh, 4 * 3600.0], expected_pairs=2) == "en retard"
