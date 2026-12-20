# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Preuve d'apport des modeles du zoo (lot 10.8) : jumeaux sans le modele, apport par generation,
retrait apres trois generations sans apport positif, route /arena/models."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.arena import signal_store
from app.arena.bricks.external import Externals, ExternalSeries
from app.arena.genome import RuleGenome, genome_hash, parse_rule_genome
from app.arena.judge import JudgeParams, plan_windows
from app.arena.market import load_market_window
from app.arena.nightly import (
    Candidate,
    evaluate_population,
    run_nightly,
    zoo_sources,
)
from app.arena.population import witness_members
from app.arena.signals import SignalStore
from app.arena.uplift import (
    listens_to,
    record_uplift,
    strip_model,
    update_contribution,
    uplift_view,
)
from app.models import ArenaGeneration, ArenaModel, Base
from tests.arena_support import (
    MINI_PAIRS,
    RUN_DATE,
    day0_ms,
    factory,
    mini_config,
    synthetic_store,
)
from tests.test_arena_externals import write_forecasts

MIN = 60_000


def pred(brick: dict[str, Any], op: str = "gt", threshold: float = 0.0) -> dict[str, Any]:
    return {"type": "predicate", "brick": brick, "op": op, "threshold": threshold}


FC = {"brick": "model_forecast", "model_id": "chronos-bolt-tiny"}
RSI = {"brick": "rsi", "period": 14}
ROC = {"brick": "roc", "period": 15}


def genome(entry: dict[str, Any], exit_: dict[str, Any] | None = None, **kw: Any) -> RuleGenome:
    base: dict[str, Any] = {
        "kind": "rules", "pairs": ["BTC/USDT"], "entry": entry, "exit": exit_,
        "stop_loss": 0.01, "take_profit": 0.01, "max_hold_minutes": 60, "position_size": 0.25,
        "order_type": "market",
    }  # fmt: skip
    return parse_rule_genome(base | kw)


# --- jumeaux ------------------------------------------------------------------------------------


def test_twin_drops_the_model_predicates_and_collapses_nodes() -> None:
    g = genome({"type": "and", "children": [pred(FC), pred(RSI, "lt", 40)]})
    twin = strip_model(g, "chronos-bolt-tiny")
    assert twin is not None and twin.entry.model_dump(mode="json") == pred(RSI, "lt", 40)
    nested = genome(
        {"type": "or", "children": [
            {"type": "and", "children": [pred(FC), pred(ROC, "gt", 0.01)]}, pred(RSI, "lt", 30),
        ]},
        exit_=pred(FC, "lt", 0.0),
    )  # fmt: skip
    t2 = strip_model(nested, "chronos-bolt-tiny")
    assert t2 is not None and t2.exit is None
    assert t2.entry.model_dump(mode="json") == {
        "type": "or", "children": [pred(ROC, "gt", 0.01), pred(RSI, "lt", 30)],
    }  # fmt: skip
    assert strip_model(genome(pred(FC)), "chronos-bolt-tiny") is None  # entree vide
    assert strip_model(g, "kronos-mini") is None  # n'ecoute pas ce modele
    sent = genome({"type": "and", "children": [pred({"brick": "sentiment"}), pred(RSI, "lt", 40)]})
    assert listens_to(sent, "cryptobert") and not listens_to(sent, "chronos-bolt-tiny")
    assert strip_model(sent, "cryptobert") is not None


def test_uplift_is_zero_when_the_model_never_changes_the_decision(tmp_path: Path) -> None:
    store = synthetic_store(tmp_path)
    start, end = day0_ms(), day0_ms() + 7 * 1440 * MIN
    market = load_market_window(store, list(MINI_PAIRS), start, end)
    params = JudgeParams(selection_days=2, test_days=1, vault_days=1, neighbors_k=2)
    plan = plan_windows(start, end, 2, 1, 1)
    grid = start + np.arange(7 * 96, dtype=np.int64) * 15 * MIN
    const = ExternalSeries(grid, np.full(grid.shape, 0.01))
    ext = Externals(forecasts={("chronos-bolt-tiny", p): const for p in MINI_PAIRS})
    neutral = genome({"type": "and", "children": [pred(FC, "gt", 0.0), pred(RSI, "lt", 45)]})
    blocking = genome({"type": "and", "children": [pred(FC, "lt", 0.0), pred(RSI, "lt", 45)]})
    alone = genome(pred(FC, "gt", 0.0))
    cands = [Candidate(g, genome_hash(g), "seed", "seed") for g in (neutral, blocking, alone)]
    cands += [Candidate(m.genome, m.genome_hash, "witness", "witness", (), m.family, m.label,
                        is_witness=True) for m in witness_members()]  # fmt: skip
    cfg = mini_config(top_n=10)
    ev = evaluate_population(
        cands, market, plan, params, cfg, 1, externals=ext, uplift_models=["chronos-bolt-tiny"]
    )
    u = ev.uplift["chronos-bolt-tiny"]
    assert u["n"] == 2 and u["no_twin"] == 1
    # neutre : jumeau identique en pratique (ecart 0) ; bloquant : jamais de trade contre le
    # jumeau qui trade (ecart de rendement = - rendement du jumeau)
    first = evaluate_population(
        cands[:1] + cands[3:], market, plan, params, cfg, 1, externals=ext,
        uplift_models=["chronos-bolt-tiny"],
    )  # fmt: skip
    one = first.uplift["chronos-bolt-tiny"]
    assert one["n"] == 1
    assert one["mean_score_delta"] == pytest.approx(0.0, abs=1e-12)
    assert one["mean_return_delta"] == pytest.approx(0.0, abs=1e-12)
    assert u["mean_return_delta"] != pytest.approx(0.0, abs=1e-9)


# --- apport et retrait --------------------------------------------------------------------------


def stats(ds: float | None, dr: float | None = 0.0, n: int = 4) -> dict[str, Any]:
    return {"n": n if ds is not None else 0, "no_twin": 0, "mean_score_delta": ds,
            "mean_return_delta": dr if ds is not None else None, "positive_share": 0.5}  # fmt: skip


def test_contribution_streak_retires_after_three_measured_generations() -> None:
    c, retire = update_contribution(None, 1, "2026-06-01", stats(0.02, 0.01))
    assert not retire and c["non_positive_streak"] == 0 and c["generations"] == 1
    c, retire = update_contribution(c, 2, "2026-06-02", stats(-0.01, 0.002))
    assert not retire and c["non_positive_streak"] == 1
    c, retire = update_contribution(c, 3, "2026-06-03", stats(None))  # rien de mesure
    assert not retire and c["generations"] == 2 and c["non_positive_streak"] == 1
    c, retire = update_contribution(c, 4, "2026-06-04", stats(0.0, -0.01))
    assert not retire and c["non_positive_streak"] == 2
    c, retire = update_contribution(c, 5, "2026-06-05", stats(-0.03, -0.02))
    assert retire and c["non_positive_streak"] == 3
    assert c["mean_score_delta"] == pytest.approx((0.02 - 0.01 + 0.0 - 0.03) / 4)
    assert c["mean_return_delta"] == pytest.approx((0.01 + 0.002 - 0.01 - 0.02) / 4)
    assert c["last"] == -0.03 and c["last_generation_id"] == 5
    view = uplift_view(c)
    assert view is not None and view["generations"] == 4 and view["last"] == -0.03
    assert view["mean_score_delta"] == c["mean_score_delta"]
    assert view["mean_return_delta"] == c["mean_return_delta"]
    # rejouer la generation 5 avec un apport positif remplace sa mesure
    again, retire = update_contribution(c, 5, "2026-06-05", stats(0.01, 0.0))
    assert not retire and again["generations"] == 4 and again["non_positive_streak"] == 0
    assert again["mean_score_delta"] == pytest.approx((0.02 - 0.01 + 0.0 + 0.01) / 4)
    # ecart de score nul et rendement positif : apport positif
    tie, _ = update_contribution(None, 1, "d", stats(0.0, 0.01))
    assert tie["non_positive_streak"] == 0
    assert uplift_view(None) is None and uplift_view({"generations": 0}) is None


def test_rounds_of_a_same_date_count_as_one_measured_day() -> None:
    """ADR-033 : trois tours sans apport le meme jour ne retirent pas le modele ; un jour avec
    au moins un tour positif est positif."""
    c, retire = update_contribution(None, 1, "2026-06-01", stats(-0.01))
    c, retire = update_contribution(c, 2, "2026-06-01", stats(-0.02))
    c, retire = update_contribution(c, 3, "2026-06-01", stats(-0.03))
    assert not retire and c["non_positive_streak"] == 1 and c["generations"] == 3
    c, retire = update_contribution(c, 4, "2026-06-02", stats(0.02))
    c, retire = update_contribution(c, 5, "2026-06-02", stats(-0.02))
    assert not retire and c["non_positive_streak"] == 0
    c, retire = update_contribution(c, 6, "2026-06-03", stats(-0.01))
    c, retire = update_contribution(c, 7, "2026-06-04", stats(-0.01))
    assert not retire and c["non_positive_streak"] == 2
    c, retire = update_contribution(c, 8, "2026-06-05", stats(-0.01))
    assert retire and c["non_positive_streak"] == 3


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


def test_retired_model_is_no_longer_a_source(mem_engine: Engine) -> None:
    f = factory(mem_engine)
    with f() as s:
        for gid in (1, 2, 3):
            changes = record_uplift(s, gid, f"2026-06-0{gid}", {"kronos-mini": stats(-0.01)})
        s.commit()
        assert changes == {"kronos-mini": "retired"}
        row = s.execute(select(ArenaModel).where(ArenaModel.key == "kronos-mini")).scalar_one()
        assert row.status == "retired"
        data = json.loads(row.contribution_json)
        assert data["retired"]["generation_id"] == 3 and data["generations"] == 3
        keys = {src.key for src in zoo_sources(s)[0]}
        assert "kronos-mini" not in keys and "chronos-bolt-tiny" in keys
        # un modele deja retire ne change plus de statut, l'apport continue d'etre suivi
        assert record_uplift(s, 4, "2026-06-04", {"kronos-mini": stats(-0.01)}) == {}
        assert record_uplift(s, 4, "d", {"inconnu": stats(0.1)}) == {}


# --- run nocturne et route ----------------------------------------------------------------------


def test_nightly_measures_uplift_and_route_exposes_it(
    mem_engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    candles = synthetic_store(tmp_path)
    signals = SignalStore(tmp_path)
    write_forecasts(signals, "chronos-bolt-tiny", MINI_PAIRS, 7 * 96)
    f = factory(mem_engine)
    report = run_nightly(
        RUN_DATE, session_factory=f, store=candles, config=mini_config(size=40, top_n=40),
        signals=signals,
    )  # fmt: skip
    assert report["status"] == "done", report
    with f() as s:
        gen = s.execute(select(ArenaGeneration)).scalar_one()
        summary = json.loads(gen.summary_json)
        u = summary["uplift"]["chronos-bolt-tiny"]
        assert u["n"] >= 1 and u["mean_score_delta"] is not None
        assert summary["durations"]["uplift"] >= 0 and summary["models_retired"] == {}
        row = s.execute(
            select(ArenaModel).where(ArenaModel.key == "chronos-bolt-tiny")
        ).scalar_one()
        data = json.loads(row.contribution_json)
        assert data["generations"] == 1 and data["history"][0]["generation_id"] == gen.id
        assert data["last"] == pytest.approx(u["mean_score_delta"])
    with f() as s:
        from app.api.arena import list_models

        models = {m.key: m for m in list_models(db=s, signals=None)}
    up = models["chronos-bolt-tiny"].uplift
    assert up is not None and up.generations == 1
    assert up.mean_return_delta == pytest.approx(u["mean_return_delta"])
    assert models["kronos-small"].uplift is None


def test_models_route_serves_uplift_and_lgbm_cutoff(
    client: TestClient, session: Session, tmp_path: Path
) -> None:
    from datetime import UTC, datetime

    from app.arena.models.registry import record_training

    client.app.dependency_overrides[signal_store] = lambda: SignalStore(tmp_path)  # type: ignore[attr-defined]
    try:
        record_uplift(session, 7, "2026-06-07", {"chronos-bolt-tiny": stats(0.03, 0.0125)})
        record_training(session, "lgbm", datetime(2026, 9, 1, tzinfo=UTC), {"models": 360})
        session.commit()
        body = {m["key"]: m for m in client.get("/arena/models").json()}
    finally:
        client.app.dependency_overrides.pop(signal_store, None)  # type: ignore[attr-defined]
    assert body["chronos-bolt-tiny"]["uplift"] == {
        "generations": 1, "mean_score_delta": 0.03, "mean_return_delta": 0.0125, "last": 0.03,
    }  # fmt: skip
    assert body["kronos-small"]["uplift"] is None
    lg = body["lgbm"]
    assert lg["cutoff_kind"] == "walk_forward" and lg["training_cutoff"].startswith("2026-09-01")
    assert "Dernier entraînement" in lg["training_cutoff_source"] and lg["max_stage"] == 3
