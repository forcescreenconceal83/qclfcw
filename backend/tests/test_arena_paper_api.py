# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Routes de l'etage 2 (lot 10.10) : GET /arena/paper et GET /arena/paper/{genome_id}."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.arena import paper
from app.arena.signals import SignalStore
from app.models import ArenaGenome
from tests.arena_support import synthetic_store
from tests.test_arena_paper import PAIRS, PROMOTED_MS, add_stage2, factory, limit_genome


def test_paper_overview_empty(client: TestClient) -> None:
    r = client.get("/arena/paper")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 0 and body["ready"] == 0 and body["agents"] == []
    assert body["stage3_locked"] is True
    p = body["params"]
    assert (p["min_days"], p["min_trades"], p["degradation_min"]) == (5.0, 100, 0.5)
    assert p["promotion_day"] == "lundi" and p["promotion_hour_utc"] == 3
    assert p["max_drawdown"] == 0.15 and p["initial_usd"] == 1000.0
    assert body["next_review_at"].startswith("20")


def test_paper_routes_after_a_tick(client: TestClient, engine: Engine, tmp_path: Path) -> None:
    store = synthetic_store(tmp_path / "arena", PAIRS, days=4)
    gid = add_stage2(engine, limit_genome(), label="RSI deux paires")
    paper.run_paper(
        PROMOTED_MS + 6 * 3_600_000, session_factory=factory(engine), store=store,
        signals=SignalStore(tmp_path / "arena"), notify=False, funding=False,
    )  # fmt: skip
    body = client.get("/arena/paper").json()
    assert body["count"] == 1
    a = body["agents"][0]
    assert a["genome_id"] == gid and a["label"] == "RSI deux paires"
    assert a["status"] == "alive" and a["stage"] == 2 and a["ready_for_live"] is False
    assert a["days"] > 0.2 and a["n_trades"] >= 1 and a["book_status"] == "running"
    assert a["pairs"] == list(PAIRS)
    codes = [c["code"] for c in a["criteria"]]
    assert codes == ["days", "trades", "degradation", "drawdown", "net_gain", "witnesses"]
    by = {c["code"]: c for c in a["criteria"]}
    assert by["days"]["ok"] is False and by["days"]["target"] == 5.0
    assert "inconnu" in a["degradation"]["detail"]  # pas de generation de promotion ici
    assert a["eligible"] is False

    d = client.get(f"/arena/paper/{gid}").json()
    assert d["stage3_locked"] is True
    assert d["agent"]["genome_id"] == gid and d["book"]["status"] == "running"
    assert d["book"]["initial_usd"] == 1000.0 and d["books"] == []
    assert d["equity"][0]["equity"] == 1.0 and len(d["equity"]) > 10
    assert d["orders"] and d["fills"]
    first = d["orders"][0]
    assert {"ts", "pair", "side", "status", "reason", "inputs", "post_only"} <= set(first)
    assert first["inputs"]["genome_hash"]
    ts = [o["ts"] for o in d["orders"]]
    assert ts == sorted(ts, reverse=True)
    assert {"maker_fills", "taker_fills", "n_unfilled"} <= set(d["book"]["metrics"])
    assert len(client.get(f"/arena/paper/{gid}?limit=2").json()["orders"]) == 2

    # effectifs de la vue d'ensemble : un agent pret pour le reel compte a l'etage 2
    with factory(engine)() as s:
        row = s.get(ArenaGenome, gid)
        assert row is not None
        row.status = "ready_for_live"
        s.commit()
    assert client.get("/arena/overview").json()["stages"]["paper"] == 1
    body = client.get("/arena/paper").json()
    assert body["ready"] == 1 and body["agents"][0]["ready_for_live"] is True


def test_paper_detail_404(client: TestClient, engine: Engine) -> None:
    assert client.get("/arena/paper/999").status_code == 404
    gid = add_stage2(engine, limit_genome())
    r = client.get(f"/arena/paper/{gid}")
    assert r.status_code == 404 and "livre" in r.json()["detail"]
