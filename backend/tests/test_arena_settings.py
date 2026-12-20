# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Reglages de l'arene (lot 10.11) : versions dans strategy_params, bornes, evenement risk, lecture
par le juge et le run nocturne, horaire du job."""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.arena import nightly
from app.arena import settings as st
from app.arena.judge import JudgeParams, load_judge_params
from app.arena.nightly import NightlyConfig, resolve_config, run_nightly
from app.arena.store import CandleStore
from app.core import scheduler
from app.models import RiskEvent, StrategyParams


def _rows(session: Session) -> list[StrategyParams]:
    session.expire_all()
    return list(
        session.execute(
            select(StrategyParams)
            .where(StrategyParams.engine == "arena")
            .order_by(StrategyParams.version)
        ).scalars()
    )


def _events(session: Session) -> list[dict[str, Any]]:
    session.expire_all()
    rows = session.execute(
        select(RiskEvent).where(RiskEvent.type == st.EVENT_TYPE).order_by(RiskEvent.id)
    ).scalars()
    out = []
    for r in rows:
        assert r.severity == "info" and r.engine == "arena"
        out.append(json.loads(r.details_json))
    return out


# --- modeles et defauts -------------------------------------------------------------------------


def test_judge_settings_cover_judge_params_with_same_defaults() -> None:
    assert set(st.JudgeSettings.model_fields) == set(JudgeParams.model_fields)
    assert st.JudgeSettings().to_params() == JudgeParams()


def test_nightly_settings_defaults_match_nightly_config() -> None:
    cfg = NightlyConfig()
    config_fields = {f.name for f in fields(NightlyConfig)}
    settings = st.NightlySettings()
    for name in st.NightlySettings.model_fields:
        if name in st.SCHEDULE_FIELDS:
            continue
        assert name in config_fields
        assert getattr(settings, name) == getattr(cfg, name), name
    assert st.apply_to_config(cfg, settings) == cfg


def test_default_schedule_matches_scheduler() -> None:
    job = {j.id: j for j in scheduler.build_scheduler().get_jobs()}["arena_nightly"]
    trig = {f.name: str(f) for f in job.trigger.fields}
    d = st.NightlySettings()
    assert (trig["hour"], trig["minute"]) == (str(d.hour_utc), str(d.minute))


def test_bounds_are_exported_for_every_field() -> None:
    jb, nb = st.judge_bounds(), st.nightly_bounds()
    assert jb["max_promotions_per_lineage"] == {"type": "int", "min": 1, "max": 50}
    assert jb["regime_vol_mult"] == {"type": "float", "min": 0.1, "max": 3.0}
    assert jb["weights.dsr"] == {"type": "float", "min": 0.0, "max": 1.0}
    assert jb["require_multi_regime"]["type"] == "bool"
    assert "weights" not in jb
    assert nb["size"] == {"type": "int", "min": 50, "max": 10000}
    assert nb["external_share"] == {"type": "float", "min": 0.0, "max": 1.0}
    assert set(nb) == set(st.NightlySettings.model_fields)


@pytest.mark.parametrize(
    ("judge", "nightly"),
    [
        ({"min_trades": 0}, {}),
        ({"min_trades": 50.0}, {}),  # strict : pas de flottant pour un entier
        ({"min_trades": "50"}, {}),
        ({"max_drawdown": 0.95}, {}),
        ({"max_pbo": 0.8}, {}),
        ({"require_multi_regime": 1}, {}),
        ({"pbo_blocks": 7}, {}),
        ({"promote_score": 0.3, "mutate_score": 0.4}, {}),
        ({"weights": {k: 0.0 for k in st.WeightsSettings.model_fields}}, {}),
        ({"weights": {"dsr": 1.5}}, {}),
        ({"unknown": 1}, {}),
        ({}, {"size": 20}),
        ({}, {"size": 100, "top_n": 200}),
        ({}, {"external_share": 1.2}),
        ({}, {"hour_utc": 24}),
        ({}, {"lookback_days": 30}),  # non reglable
    ],
)
def test_validate_update_rejects(judge: dict[str, Any], nightly: dict[str, Any]) -> None:
    cur = st.default_values()
    with pytest.raises(ValueError):
        st.validate_update(cur, judge, nightly)


# --- API ----------------------------------------------------------------------------------------


def test_get_settings_without_version(client: TestClient) -> None:
    r = client.get("/arena/settings")
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == 0 and body["created_at"] is None and body["is_default"] is True
    assert body["judge"] == body["defaults"]["judge"]
    assert body["nightly"] == body["defaults"]["nightly"]
    assert body["judge"]["weights"]["dsr"] == 0.3
    assert body["nightly"]["size"] == 5000 and body["nightly"]["max_promoted"] == 50
    assert body["nightly"]["rounds_per_day"] == 10
    assert body["nightly"]["offspring_share"] == 0.3
    assert body["nightly"]["extra_round_offspring_share"] == 0.1
    assert body["judge"]["relative_to_market"] is True
    assert body["bounds"]["judge"]["min_trades"] == {"type": "int", "min": 1.0, "max": 5000.0}
    assert body["nightly_next_run"] is None  # planificateur arrete pendant les tests


def test_put_creates_version_read_by_judge_and_nightly(
    client: TestClient, session: Session
) -> None:
    r = client.put(
        "/arena/settings",
        json={
            "judge": {"min_trades": 80, "regime_vol_mult": 0.7, "weights": {"dsr": 0.5}},
            "nightly": {"size": 2000, "top_n": 800, "external_share": 0.3, "hour_utc": 3},
            "note": "essai",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["version"] == 1 and body["note"] == "essai" and body["is_default"] is False
    assert body["created_at"] is not None
    assert body["judge"]["min_trades"] == 80 and body["judge"]["weights"]["dsr"] == 0.5
    assert body["judge"]["weights"]["loo"] == 0.2  # champ absent : valeur active gardee
    assert body["nightly"]["size"] == 2000 and body["nightly"]["max_promoted"] == 50

    params, version = load_judge_params(session)
    assert version == 1 and params.min_trades == 80 and params.regime_vol_mult == 0.7
    assert params.weights.dsr == 0.5 and params.max_promotions_per_lineage == 2
    ns, nv = st.load_nightly_settings(session)
    assert nv == 1 and ns.size == 2000 and ns.hour_utc == 3

    events = _events(session)
    assert len(events) == 1
    ev = events[0]
    assert ev["action"] == "update" and ev["version"] == 1 and ev["previous_version"] == 0
    assert ev["old"]["judge"]["min_trades"] == 50 and ev["new"]["judge"]["min_trades"] == 80
    assert ev["old"]["nightly"]["size"] == 5000 and ev["new"]["nightly"]["size"] == 2000
    assert ev["changes"]["judge.weights.dsr"] == [0.3, 0.5]
    assert "judge.min_trades" in ev["changes"] and "judge.max_pbo" not in ev["changes"]

    r2 = client.put("/arena/settings", json={"judge": {"max_promotions_per_lineage": 3}})
    assert r2.status_code == 200 and r2.json()["version"] == 2
    rows = _rows(session)
    assert [(x.version, x.active) for x in rows] == [(1, False), (2, True)]
    params, version = load_judge_params(session)
    assert version == 2 and params.max_promotions_per_lineage == 3 and params.min_trades == 80


def test_put_rejects_out_of_bounds_without_writing(client: TestClient, session: Session) -> None:
    r = client.put("/arena/settings", json={"judge": {"max_drawdown": 2}})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail[0]["field"] == "max_drawdown"
    r = client.put("/arena/settings", json={"nightly": {"size": 100, "top_n": 500}})
    assert r.status_code == 422
    r = client.put("/arena/settings", json={"other": {}})
    assert r.status_code == 422
    assert _rows(session) == [] and _events(session) == []


def test_put_identical_creates_no_version(client: TestClient, session: Session) -> None:
    r = client.put("/arena/settings", json={"judge": {"min_trades": 50}})
    assert r.status_code == 200 and r.json()["version"] == 0
    assert _rows(session) == [] and _events(session) == []


def test_put_keeps_other_keys_of_the_version(client: TestClient, session: Session) -> None:
    session.add(
        StrategyParams(
            engine="arena",
            version=4,
            params_json=json.dumps({"judge": {"min_trades": 60}, "paper": {"min_days": 5}}),
            active=True,
        )
    )
    session.commit()
    body = client.get("/arena/settings").json()
    assert body["version"] == 4 and body["judge"]["min_trades"] == 60
    r = client.put("/arena/settings", json={"nightly": {"size": 500}})
    assert r.status_code == 200 and r.json()["version"] == 5
    data = json.loads(_rows(session)[-1].params_json)
    assert data["paper"] == {"min_days": 5}
    assert data["judge"]["min_trades"] == 60 and data["nightly"]["size"] == 500


def test_reset_returns_to_defaults_with_new_version(client: TestClient, session: Session) -> None:
    r = client.put(
        "/arena/settings", json={"judge": {"max_pbo": 0.2}, "nightly": {"size": 300, "top_n": 200}}
    )
    assert r.status_code == 200, r.text
    r = client.post("/arena/settings/reset")
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == 2 and body["is_default"] is True
    assert body["note"] == st.DEFAULT_NOTE
    assert body["judge"] == body["defaults"]["judge"]
    params, _ = load_judge_params(session)
    assert params == JudgeParams()
    events = _events(session)
    assert [e["action"] for e in events] == ["update", "reset"]
    assert events[1]["old"]["judge"]["max_pbo"] == 0.2
    assert events[1]["new"]["judge"]["max_pbo"] == 0.1
    # deja par defaut : aucune nouvelle version
    assert client.post("/arena/settings/reset", json={"note": "x"}).json()["version"] == 2


# --- lecture par le run nocturne ----------------------------------------------------------------


def test_resolve_config_reads_active_version_with_fallback(session: Session) -> None:
    assert resolve_config(session, None) == NightlyConfig()
    j, n = st.validate_update(st.default_values(), {}, {"size": 3000, "max_promoted": 20})
    st.save_settings(session, j, n)
    session.commit()
    cfg = resolve_config(session, None)
    assert cfg.size == 3000 and cfg.max_promoted == 20 and cfg.top_n == 500
    explicit = NightlyConfig(size=42)
    assert resolve_config(session, explicit) is explicit


def test_invalid_stored_nightly_settings_fall_back_to_defaults(session: Session) -> None:
    session.add(
        StrategyParams(
            engine="arena",
            version=1,
            params_json=json.dumps({"nightly": {"size": -5, "unknown": 1}}),
            active=True,
        )
    )
    session.commit()
    assert resolve_config(session, None) == NightlyConfig()
    assert st.current_values(session)["nightly"] == st.NightlySettings().model_dump()


def test_run_nightly_without_config_uses_stored_settings(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    j, n = st.validate_update(st.default_values(), {}, {"size": 700, "top_n": 300})
    st.save_settings(session, j, n)
    session.commit()
    seen: list[NightlyConfig] = []
    original = nightly.resolve_config

    def spy(s: Session, config: NightlyConfig | None, base: NightlyConfig | None = None) -> Any:
        cfg = original(s, config, base)
        seen.append(cfg)
        return cfg

    monkeypatch.setattr(nightly, "resolve_config", spy)
    from app.core.db import get_session_factory

    report = run_nightly(
        session_factory=get_session_factory(), store=CandleStore(tmp_path), notify=False
    )
    assert report["status"] == "skipped"  # aucune bougie : en veille
    assert [(c.size, c.top_n) for c in seen] == [(700, 300)]


# --- horaire du job -----------------------------------------------------------------------------


def test_reschedule_moves_the_nightly_job(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert scheduler.reschedule_arena_nightly(4, 30) is None  # planificateur arrete
    sched = scheduler.build_scheduler()
    sched.start(paused=True)
    monkeypatch.setattr(scheduler, "_scheduler", sched)
    try:
        j, n = st.validate_update(st.default_values(), {}, {"hour_utc": 4, "minute": 30})
        st.save_settings(session, j, n)
        session.commit()
        scheduler.apply_arena_schedule()
        job = sched.get_job("arena_nightly")
        trig = {f.name: str(f) for f in job.trigger.fields}
        assert (trig["hour"], trig["minute"]) == ("4", "30")
        assert job.max_instances == 1 and job.coalesce is True
        nxt = scheduler.arena_nightly_next_run()
        assert nxt is not None and (nxt.hour, nxt.minute) == (4, 30)
    finally:
        sched.shutdown(wait=False)
