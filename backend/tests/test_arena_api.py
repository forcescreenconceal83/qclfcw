# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.arena import candle_store
from app.arena.ingest import wall_clock_ms
from app.arena.store import STEP_MS, CandleStore
from app.arena.witnesses import witness_family
from app.core import db as dbmod
from app.models import ArenaGeneration, ArenaGenome, ArenaResult


@pytest.fixture
def arena_store(client: TestClient, tmp_path: Path) -> Iterator[CandleStore]:
    st = CandleStore(tmp_path)
    app = client.app
    app.dependency_overrides[candle_store] = lambda: st  # type: ignore[attr-defined]
    yield st
    app.dependency_overrides.pop(candle_store, None)  # type: ignore[attr-defined]


ARENA_TABLES = {
    "arena_genomes",
    "arena_generations",
    "arena_results",
    "arena_stage",
    "arena_models",
    "arena_hypotheses",
    "arena_paper_orders",
    "arena_paper_fills",
    "arena_paper_books",
    "arena_ai_reviews",
}


LIVE_TABLES = {"arena_live_runs", "arena_live_books", "arena_live_positions", "arena_live_orders"}


def test_arena_tables_created_live_tables_empty(engine: Engine) -> None:
    """Tables de l'etage 3 creees (ADR-041) mais vides tant que l'interrupteur est eteint."""
    tables = set(inspect(engine).get_table_names())
    assert tables >= ARENA_TABLES | LIVE_TABLES
    with engine.connect() as c:
        for t in LIVE_TABLES:
            assert c.exec_driver_sql(f"SELECT COUNT(*) FROM {t}").scalar() == 0


def test_overview_empty_state(client: TestClient, arena_store: CandleStore) -> None:
    r = client.get("/arena/overview")
    assert r.status_code == 200
    body = r.json()
    assert body["stages"] == {"historical": 0, "paper": 0, "live": 0}
    assert body["last_generation"] is None
    assert [w["key"] for w in body["witnesses"]] == ["cash", "btc_hold"]
    assert all(w["return_net"] is None for w in body["witnesses"])
    assert body["live_locked"] is True
    assert body["data"] == {"status": "vide", "pairs": 0, "first_ts": None, "last_ts": None}


def _genome(session: Session, h: str, **kw: object) -> ArenaGenome:
    g = ArenaGenome(genome_hash=h, genome_json=json.dumps({"h": h}), **kw)
    session.add(g)
    session.flush()
    return g


def test_overview_counts_and_last_generation(
    client: TestClient, session: Session, arena_store: CandleStore
) -> None:
    _genome(session, "a", stage=1)
    _genome(session, "b", stage=1)
    _genome(session, "c", stage=2)
    _genome(session, "d", stage=1, status="killed")
    cash = _genome(session, "w1", is_witness=True, family=witness_family("cash"), origin="witness")
    gen = ArenaGeneration(
        started_at=datetime(2026, 11, 2, 1, tzinfo=UTC),
        finished_at=datetime(2026, 11, 2, 2, tzinfo=UTC),
        status="done",
        population=4,
        survivors=1,
    )
    session.add(gen)
    session.flush()
    session.add(ArenaResult(generation_id=gen.id, genome_id=cash.id, net_return=0.0))
    session.commit()

    body = client.get("/arena/overview").json()
    assert body["stages"] == {"historical": 2, "paper": 1, "live": 0}
    last = body["last_generation"]
    assert last["id"] == gen.id and last["status"] == "done"
    assert last["population"] == 4 and last["survivors"] == 1
    by_key = {w["key"]: w for w in body["witnesses"]}
    assert by_key["cash"]["return_net"] == 0.0
    assert by_key["btc_hold"]["return_net"] is None


def _recent_rows(n: int, end_ms: int) -> list[list[float]]:
    start = (end_ms // STEP_MS) * STEP_MS - n * STEP_MS
    return [[float(start + i * STEP_MS), 1.0, 2.0, 0.5, 1.5, 3.0] for i in range(n)]


def test_coverage_empty(client: TestClient, arena_store: CandleStore) -> None:
    body = client.get("/arena/data/coverage").json()
    assert body["status"] == "vide"
    assert body["expected_pairs"] == 20 and len(body["pairs"]) == 20
    assert all(p["rows"] == 0 and p["lag_s"] is None for p in body["pairs"])


def test_coverage_and_overview_with_data(client: TestClient, arena_store: CandleStore) -> None:
    now = wall_clock_ms()
    rows = _recent_rows(10, now)
    del rows[4:6]  # trou de 2 minutes
    arena_store.write("BTC/USDT", rows, ingested_at_ms=now)
    body = client.get("/arena/data/coverage").json()
    assert body["status"] == "partiel"
    btc = next(p for p in body["pairs"] if p["pair"] == "BTC/USDT")
    assert btc["rows"] == 8 and btc["expected_rows"] == 10
    assert btc["missing_minutes"] == 2 and btc["n_gaps"] == 1
    assert btc["largest_gaps"][0]["minutes"] == 2
    assert btc["fresh"] is True
    data = client.get("/arena/overview").json()["data"]
    assert data["status"] == "partiel" and data["pairs"] == 1
    assert data["first_ts"] is not None and data["last_ts"] is not None


def test_coverage_unavailable_without_numpy(client: TestClient) -> None:
    app = client.app
    app.dependency_overrides[candle_store] = lambda: None  # type: ignore[attr-defined]
    try:
        assert client.get("/arena/data/coverage").json()["status"] == "indisponible"
        assert client.get("/arena/overview").json()["data"]["status"] == "indisponible"
    finally:
        app.dependency_overrides.pop(candle_store, None)  # type: ignore[attr-defined]


# --- generations, classement, fiche agent (lot 10.7) --------------------------------------------


@pytest.fixture
def mini_run(engine: Engine, arena_store: CandleStore, tmp_path: Path) -> dict[str, object]:
    """Run nocturne miniature (20 agents) sur donnees synthetiques, dans la base des tests."""
    from app.arena.nightly import run_nightly
    from tests.arena_support import RUN_DATE, factory, mini_config, synthetic_store

    store = synthetic_store(tmp_path / "mini")
    report = run_nightly(
        RUN_DATE, session_factory=factory(engine), store=store, config=mini_config(), notify=False
    )
    assert report["status"] == "done"
    return report


def test_overview_after_nightly_run(client: TestClient, mini_run: dict[str, object]) -> None:
    body = client.get("/arena/overview").json()
    last = body["last_generation"]
    assert set(last) == {
        "id", "run_date", "round_no", "started_at", "finished_at", "status", "population",
        "survivors",
    }  # fmt: skip
    assert last["round_no"] == 1
    assert last["id"] == mini_run["generation_id"] and last["status"] == "done"
    assert last["population"] == 20 and last["finished_at"] is not None
    by_key = {w["key"]: w for w in body["witnesses"]}
    assert by_key["cash"]["return_net"] == 0.0
    assert isinstance(by_key["btc_hold"]["return_net"], float)
    assert set(body["stages"]) == {"historical", "paper", "live"}


def test_generations_list_and_detail(client: TestClient, mini_run: dict[str, object]) -> None:
    page = client.get("/arena/generations", params={"limit": 5}).json()
    assert page["total"] == 1 and page["limit"] == 5 and page["offset"] == 0
    item = page["items"][0]
    assert item["run_date"] == "2026-06-08" and item["status"] == "done"
    assert item["population"] == 20 and item["fine_pass_size"] >= 10
    assert sum(item["verdicts"].values()) == item["fine_pass_size"]
    assert item["fast_only"] == 20 - item["fine_pass_size"]
    assert item["durations_s"]["total"] > 0 and item["memory_mb"] > 0
    detail = client.get(f"/arena/generations/{item['id']}").json()
    assert detail["basis"] == "none" and detail["composition"]["seed"] == 20
    assert detail["windows"]["pairs"][0] == "BTC/USDT" and len(detail["windows"]["folds"]) == 4
    assert detail["windows"]["vault"][0] is not None
    reasons = detail["top_reasons"]
    assert reasons and all(r["label"] and r["count"] > 0 for r in reasons)
    counts = [r["count"] for r in reasons]
    assert counts == sorted(counts, reverse=True)
    assert {w["key"] for w in detail["witnesses"]} == {"cash", "btc_hold"}
    assert client.get("/arena/generations/999").status_code == 404


def test_ranking_filters_and_order(client: TestClient, mini_run: dict[str, object]) -> None:
    body = client.get("/arena/ranking").json()
    assert body["generation_id"] == mini_run["generation_id"] and body["total"] == 20
    ranks = [i["rank"] for i in body["items"]]
    assert ranks == list(range(1, 21))
    top = body["items"][0]
    assert top["sim_pass"] == "fine" and top["reasons"] and top["pairs"]
    assert top["stage"] in (1, 2) and top["verdict"] in ("promote", "mutate", "kill")
    fast = [i for i in body["items"] if i["sim_pass"] == "fast"]
    assert fast and all(i["score"] is None and i["verdict"] == "kill" for i in fast)
    killed = client.get("/arena/ranking", params={"verdict": "kill", "limit": 3}).json()
    assert killed["total"] >= len(fast) and len(killed["items"]) == 3
    assert all(i["verdict"] == "kill" for i in killed["items"])
    assert client.get("/arena/ranking", params={"stage": 3}).json()["total"] == 0
    assert client.get("/arena/ranking", params={"verdict": "maybe"}).status_code == 422


def test_ranking_without_generation(client: TestClient) -> None:
    assert client.get("/arena/ranking").json() == {"generation_id": None, "total": 0, "items": []}


def test_agent_detail(client: TestClient, session: Session, mini_run: dict[str, object]) -> None:
    from app.models import ArenaStageEvent

    top = client.get("/arena/ranking").json()["items"][0]
    session.add(
        ArenaStageEvent(genome_id=top["genome_id"], from_stage=1, to_stage=2, reason="essai")
    )
    session.commit()
    body = client.get(f"/arena/agents/{top['genome_id']}").json()
    assert body["genome"]["kind"] == "rules" and body["pairs"] == top["pairs"]
    assert body["summary_fr"].startswith(("Achète", "Sur "))
    assert body["origin"] == "seed" and body["parents"] == []
    assert len(body["results"]) == 1 and body["results"][0]["rank"] == 1
    assert body["results"][0]["run_date"] == "2026-06-08"
    assert body["metrics"] is not None and "equity" not in body["metrics"]
    curve = body["equity_curve"]
    assert curve["generation_id"] == mini_run["generation_id"]
    assert 2 <= len(curve["points"]) <= 200 and curve["points"][0]["equity"] == 1.0
    assert [e["reason"] for e in body["stages"]] == ["essai"]
    assert client.get("/arena/agents/999999").status_code == 404


def test_witness_agent_summary(client: TestClient, mini_run: dict[str, object]) -> None:
    from app.models import ArenaGenome

    with dbmod.get_session_factory()() as s:
        wid = s.execute(
            select(ArenaGenome.id).where(ArenaGenome.family == witness_family("btc_hold"))
        ).scalar_one()
    body = client.get(f"/arena/agents/{wid}").json()
    assert body["is_witness"] is True and body["summary_fr"].startswith("Témoin")
    assert body["equity_curve"] is None


def test_manual_run_starts_in_background(
    client: TestClient, arena_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.arena import nightly

    calls: list[dict[str, object]] = []

    def fake(**kw: object) -> object:
        calls.append(kw)
        return object()

    monkeypatch.setattr(nightly, "start_in_background", fake)
    r = client.post("/arena/generations/run")
    assert r.status_code == 202 and r.json()["started"] is True
    assert calls and calls[0]["store"] is arena_store


def test_manual_run_refused_when_running_or_done(
    client: TestClient, session: Session, arena_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api import arena as arena_api
    from app.arena import nightly

    monkeypatch.setattr(arena_api, "_rounds_per_day", lambda db: 1)

    assert nightly._RUN_LOCK.acquire(blocking=False)
    try:
        r = client.post("/arena/generations/run")
        assert r.status_code == 409 and "en cours" in r.json()["detail"]
    finally:
        nightly._RUN_LOCK.release()
    session.add(ArenaGeneration(run_date=datetime.now(UTC).date().isoformat(), status="done"))
    session.commit()
    r = client.post("/arena/generations/run")
    assert r.status_code == 409 and "deja faits" in r.json()["detail"]


def test_manual_run_allows_extra_rounds_up_to_setting(
    client: TestClient, session: Session, arena_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-033 : avec `rounds_per_day` a 2, un tour fait laisse lancer le tour 2, pas le 3."""
    from app.api import arena as arena_api
    from app.arena import nightly

    monkeypatch.setattr(arena_api, "_rounds_per_day", lambda db: 2)
    monkeypatch.setattr(nightly, "start_in_background", lambda **kw: object())
    today = datetime.now(UTC).date().isoformat()
    session.add(ArenaGeneration(run_date=today, round_no=1, status="done"))
    session.commit()
    body = client.get("/arena/overview").json()
    assert body["rounds_today"] == 1 and body["rounds_per_day"] == 2
    assert body["last_generation"]["round_no"] == 1
    r = client.post("/arena/generations/run")
    assert r.status_code == 202 and r.json()["round_no"] == 2
    session.add(ArenaGeneration(run_date=today, round_no=2, status="done"))
    session.commit()
    r = client.post("/arena/generations/run")
    assert r.status_code == 409 and "2 tours" in r.json()["detail"]


def test_live_status_switch_off_by_default(client: TestClient) -> None:
    body = client.get("/arena/live").json()
    assert body["run"] is None and body["books"] == [] and body["orders"] == []
    assert body["max_budget_eur"] == 200.0
    labels = [c["label"] for c in body["gate"]["conditions"]]
    assert any("ADR-031" in label for label in labels)
    assert any("CLAUDE.md" in label for label in labels)


def test_live_on_requires_owner_acknowledgement(client: TestClient) -> None:
    r = client.post("/arena/live", json={"budget_eur": 100.0})
    assert r.status_code == 400
    assert "ADR-031" in r.json()["detail"]
    assert client.post("/arena/live/off").json() == {"stopped": False}
    assert client.post("/arena/live/pause").status_code == 404
