# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Series externes du run nocturne (lot 10.8) : regle anti-triche, alignement sans fuite,
catalogue des paires couvertes, graines a briques externes, controle de l'AI-Engine, run
miniature avec previsions stockees."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.pool import StaticPool

from app.agents.arena_engine import EXAMPLE_GENOME, check_genome
from app.arena.bricks.external import align_asof
from app.arena.externals import (
    ExternalCatalog,
    ForecastSource,
    forecast_external,
    funding_external,
    load_catalog,
    perp_symbol,
    sentiment_external,
)
from app.arena.genome import RuleGenome, bricks_of, genome_hash, parse_rule_genome
from app.arena.nightly import compose_generation, run_nightly, uses_externals
from app.arena.sentiment import SentimentSeries, write_sentiment
from app.arena.signals import SignalSeries, SignalStore
from app.arena.store import CandleStore
from app.models import ArenaGeneration, ArenaGenome, ArenaResult, Base
from tests.arena_support import (
    MINI_PAIRS,
    RUN_DATE,
    day0_ms,
    factory,
    mini_config,
    synthetic_store,
)

MIN = 60_000
H = 60 * MIN
T0 = 1_780_000_000_000 // (15 * MIN) * (15 * MIN)


def sig(ts: list[int], values: list[float], asof: list[int] | None = None) -> SignalSeries:
    t = np.array(ts, dtype=np.int64)
    return SignalSeries(
        t,
        np.array(values, dtype=np.float64),
        np.array(asof if asof is not None else [T0 * 2] * len(ts), dtype=np.int64),
    )


# --- regle anti-triche et alignement ------------------------------------------------------------


def test_forecast_before_training_cutoff_is_never_exploitable() -> None:
    ts = [T0 + k * 15 * MIN for k in range(4)]
    s = forecast_external(sig(ts, [0.1, 0.2, 0.3, 0.4]), ForecastSource("m", ts[1]))
    assert s is not None
    assert s.available_ts.tolist() == ts[2:]  # ts == cutoff exclu
    assert forecast_external(sig(ts, [0.1] * 4), ForecastSource("m", None)) is None


def test_walk_forward_point_needs_its_own_training_end_before_it() -> None:
    ts = [T0, T0 + 15 * MIN, T0 + 30 * MIN]
    asof = [T0, T0, T0 + 45 * MIN]  # 1er : ts == fin d'entrainement ; 3e : modele futur
    s = forecast_external(sig(ts, [0.1, 0.2, 0.3], asof), ForecastSource("lgbm", None, True))
    assert s is not None and s.available_ts.tolist() == [T0 + 15 * MIN]


def test_forecast_is_visible_at_its_decision_time_and_not_before() -> None:
    s = forecast_external(sig([T0, T0 + 15 * MIN], [0.01, 0.02]), ForecastSource("m", 0))
    assert s is not None
    # bougies ouvertes de T0 - 2 min a T0 + 1 min : la decision de la bougie i a lieu a ts + 60 s
    minute_ts = np.array([T0 - 2 * MIN, T0 - MIN, T0, T0 + MIN], dtype=np.int64)
    out = align_asof(minute_ts, s)
    assert np.isnan(out[0])  # decision a T0 - 1 min : la prevision de T0 n'existe pas encore
    assert out[1:].tolist() == [0.01, 0.01, 0.01]
    late = align_asof(np.array([T0 + 60 * MIN], dtype=np.int64), s)
    assert np.isnan(late[0])  # plus de deux pas de 15 min sans prevision : perimee


def test_sentiment_is_known_one_hour_after_publication_and_expires() -> None:
    pub = T0 + 7 * MIN
    series = SentimentSeries(
        np.array([pub], dtype=np.int64),
        np.array([0.6]),
        np.array([1], dtype=np.int64),
        np.array([T0], dtype=np.int64),
    )
    s = sentiment_external(series, T0, T0 + 30 * H, cutoff_ms=0)
    assert s is not None
    got = dict(zip(s.available_ts.tolist(), s.values.tolist(), strict=True))
    assert np.isnan(got[T0 + 60 * MIN])  # connu a pub + 1 h = T0 + 67 min
    assert got[T0 + 75 * MIN] == pytest.approx(0.6)
    assert got[T0 + 24 * H + 60 * MIN] == pytest.approx(0.6)
    assert np.isnan(got[T0 + 24 * H + 75 * MIN])  # sorti de la fenetre de 24 h
    assert sentiment_external(series, T0, T0 + H, cutoff_ms=pub) is None  # avant le cutoff


def test_funding_goes_stale_after_two_intervals() -> None:
    ts = np.array([T0, T0 + 8 * H, T0 + 16 * H], dtype=np.int64)
    s = funding_external(ts, np.array([0.0001, 0.0002, -0.0001]))
    assert s is not None
    out = align_asof(np.array([T0 + 9 * H, T0 + 40 * H], dtype=np.int64), s)
    assert out[0] == pytest.approx(0.0002) and np.isnan(out[1])
    assert perp_symbol("BTC/USDT") == "BTC/USDT:USDT"


# --- catalogue -----------------------------------------------------------------------------------


def write_forecasts(store: SignalStore, model: str, pairs: tuple[str, ...], n: int) -> None:
    rng = np.random.default_rng(7)
    for pair in pairs:
        ts = day0_ms() + np.arange(n, dtype=np.int64) * 15 * MIN
        series = SignalSeries(ts, rng.normal(0, 0.002, n), np.full(n, ts[-1] + H, np.int64))
        store.write(model, pair, series, 15, "test")


def write_news(store: SignalStore, asset: str, n: int) -> None:
    ts = day0_ms() + np.arange(n, dtype=np.int64) * 2 * H
    series = SentimentSeries(
        ts, np.linspace(-0.5, 0.8, n), np.arange(1, n + 1, dtype=np.int64), ts + MIN
    )
    write_sentiment(store, asset, series, "test")


def test_catalog_lists_covered_pairs_and_checks_genomes(tmp_path: Path) -> None:
    store = SignalStore(tmp_path)
    write_forecasts(store, "fake-model", ("BTC/USDT", "ETH/USDT"), 600)
    write_forecasts(store, "fake-model", ("SOL/USDT",), 50)  # trop peu de points
    write_news(store, "BTC", 80)
    start, end = day0_ms(), day0_ms() + 6 * 24 * H
    funding = {"BTC/USDT": (start + np.arange(18, dtype=np.int64) * 8 * H, np.full(18, 1e-4))}
    cat = load_catalog(
        store, list(MINI_PAIRS), start, end, [ForecastSource("fake-model", 0)],
        sentiment_cutoff_ms=0, sentiment=True, funding=funding, min_funding_points=10,
    )  # fmt: skip
    assert cat.summary() == {
        "forecasts": {"fake-model": ["BTC/USDT", "ETH/USDT"]},
        "sentiment": ["BTC/USDT"],
        "funding": ["BTC/USDT"],
    }
    assert ("fake-model", "SOL/USDT") in cat.externals.forecasts  # lisible, pas propose
    assert [s.brick for s in cat.sources()] == ["model_forecast", "sentiment", "funding"]
    g = genome_with("sentiment", ["BTC/USDT"])
    assert cat.supports(g)
    assert not cat.supports(genome_with("sentiment", ["BTC/USDT", "ETH/USDT"]))
    assert not cat.supports(genome_with("model_forecast", ["SOL/USDT"], "fake-model"))
    assert ExternalCatalog.empty().problems(g)


def genome_with(brick: str, pairs: list[str], model_id: str = "") -> RuleGenome:
    b: dict[str, Any] = {"brick": brick}
    if model_id:
        b["model_id"] = model_id
    return parse_rule_genome({
        "kind": "rules", "pairs": pairs,
        "entry": {"type": "and", "children": [
            {"type": "predicate", "brick": b, "op": "gt", "threshold": 0.0},
            {"type": "predicate", "brick": {"brick": "rsi", "period": 14}, "op": "lt",
             "threshold": 40},
        ]},
        "stop_loss": 0.02, "take_profit": 0.03, "max_hold_minutes": 240,
        "position_size": 0.25, "order_type": "market",
    })  # fmt: skip


# --- composition --------------------------------------------------------------------------------


def test_part_of_new_seeds_use_external_sources_where_series_exist() -> None:
    cat = ExternalCatalog(
        forecast_pairs={"chronos-bolt-tiny": tuple(MINI_PAIRS), "kronos-mini": ("BTC/USDT",)},
        sentiment_pairs=("BTC/USDT", "ETH/USDT"),
    )
    comp = compose_generation([], 100, 11, list(MINI_PAIRS), mini_config(), catalog=cat)
    rules = [c.genome for c in comp.candidates if isinstance(c.genome, RuleGenome)]
    ext = [g for g in rules if uses_externals(g)]
    assert len(rules) == 100 and len(ext) == 20
    assert all(cat.supports(g) for g in rules)
    kinds = {b.brick for g in ext for b in bricks_of(g) if b.brick in ("model_forecast",
                                                                        "sentiment")}  # fmt: skip
    assert kinds == {"model_forecast", "sentiment"}
    # sans source : aucune graine externe
    plain = compose_generation(
        [], 50, 11, list(MINI_PAIRS), mini_config(), catalog=ExternalCatalog.empty()
    )
    assert not any(uses_externals(c.genome) for c in plain.candidates)


def test_proposals_on_missing_series_are_dropped() -> None:
    cat = ExternalCatalog(sentiment_pairs=("BTC/USDT",))
    ok, bad = genome_with("sentiment", ["BTC/USDT"]), genome_with("sentiment", ["ETH/USDT"])
    comp = compose_generation(
        [], 10, 1, list(MINI_PAIRS), mini_config(), ai_proposals=[ok, bad], catalog=cat
    )
    roles = {c.genome_hash: c.role for c in comp.candidates}
    assert roles.get(genome_hash(ok)) == "ai_engine" and genome_hash(bad) not in roles


# --- controle de l'AI-Engine --------------------------------------------------------------------


def test_engine_accepts_sentiment_and_funding_only_where_series_exist() -> None:
    pairs = list(MINI_PAIRS)
    summary = {"forecasts": {"kronos-mini": ["BTC/USDT"]}, "sentiment": ["BTC/USDT"],
               "funding": ["BTC/USDT"]}  # fmt: skip
    for brick in ("sentiment", "funding"):
        raw = genome_with(brick, ["BTC/USDT"]).model_dump(mode="json")
        assert check_genome(raw, pairs, ["kronos-mini"], summary)[1] == []
        _, why = check_genome(raw, pairs, ["kronos-mini"])  # generation sans series externes
        assert why and "pas de serie historique" in why[0]
        far = genome_with(brick, ["ETH/USDT"]).model_dump(mode="json")
        assert check_genome(far, pairs, ["kronos-mini"], summary)[1]
    mf = genome_with("model_forecast", ["ETH/USDT"], "kronos-mini").model_dump(mode="json")
    assert check_genome(mf, pairs, ["kronos-mini"])[1] == []  # ancien controle : statut seul
    assert check_genome(mf, pairs, ["kronos-mini"], summary)[1]
    assert check_genome(EXAMPLE_GENOME, pairs, [], summary)[1] == []


# --- run miniature avec previsions stockees -----------------------------------------------------


@pytest.fixture
def mem_engine() -> Iterator[Engine]:
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


def test_nightly_feeds_external_series_to_both_passes(
    mem_engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    candles: CandleStore = synthetic_store(tmp_path)
    signals = SignalStore(tmp_path)
    write_forecasts(signals, "chronos-bolt-tiny", MINI_PAIRS, 7 * 96)
    write_news(signals, "BTC", 84)
    seen: list[tuple[int, int]] = []

    def reader(pairs: Any, start: int, end: int) -> dict[str, Any]:
        seen.append((start, end))
        t = start + np.arange(80, dtype=np.int64) * 2 * H
        return {"ETH/USDT": (t, np.full(80, 2e-4))}

    f = factory(mem_engine)
    cfg = mini_config(size=40, top_n=40)
    report = run_nightly(
        RUN_DATE, session_factory=f, store=candles, config=cfg, signals=signals,
        funding_reader=reader,
    )  # fmt: skip
    assert report["status"] == "done", report
    assert seen
    with f() as s:
        gen = s.execute(select(ArenaGeneration)).scalar_one()
        ext = json.loads(gen.summary_json)["externals"]
        assert ext["forecasts"] == {"chronos-bolt-tiny": list(MINI_PAIRS)}
        assert ext["sentiment"] == ["BTC/USDT"] and ext["funding"] == ["ETH/USDT"]
        assert ext["candidates"] == 8 and ext["fine"] >= 1
        rows = s.execute(
            select(ArenaGenome.genome_json, ArenaResult.metrics_json).join(
                ArenaResult, ArenaResult.genome_id == ArenaGenome.id
            )
        ).all()
    traded = 0
    for gj, mj in rows:
        g = parse_rule_genome(gj) if '"rules"' in gj else None
        if g is not None and uses_externals(g):
            fast = json.loads(mj).get("fast") or {}
            traded += int(fast.get("n_trades") or 0)
    assert traded > 0  # les briques externes declenchent : les series arrivent aux passes
