# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Run nocturne de l'etage 1 : composition, persistance, promotion, idempotence, garde-fous."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.arena import nightly
from app.arena.genome import RuleGenome, genome_hash, parse_rule_genome
from app.arena.judge import AgentMetrics, Judgement, Reason, VaultPerf, Verdict
from app.arena.nightly import (
    Candidate,
    Evaluation,
    NightlyConfig,
    PreviousAgent,
    compose_generation,
    persist_generation,
    run_nightly,
)
from app.arena.population import generate_population
from app.arena.store import CandleStore
from app.arena.sweep import FastResult
from app.models import ArenaGeneration, ArenaGenome, ArenaResult, ArenaStageEvent, Base
from tests.arena_support import (
    MINI_PAIRS,
    RUN_DATE,
    factory,
    mini_config,
    synthetic_store,
)

PAIRS = list(MINI_PAIRS)


def rules(n: int, seed: int = 3) -> list[RuleGenome]:
    pop = generate_population(seed=seed, size=n, n_structures=max(1, n // 2), pairs=PAIRS)
    return [m.genome for m in pop if isinstance(m.genome, RuleGenome)]


def prev(g: RuleGenome, verdict: str | None, score: float | None) -> PreviousAgent:
    return PreviousAgent(g, genome_hash(g), verdict, score, family="fam", origin="seed")


# --- composition (pur) --------------------------------------------------------------------------


def test_first_generation_is_seeds_plus_witnesses() -> None:
    comp = compose_generation([], 40, seed=1, pairs=PAIRS)
    assert comp.basis == "none"
    rule_c = [c for c in comp.candidates if not c.is_witness]
    assert len(rule_c) == 40 and all(c.role == "seed" for c in rule_c)
    assert [c.genome.witness for c in comp.candidates if c.is_witness] == ["cash", "btc_hold"]  # type: ignore[union-attr]
    hashes = [c.genome_hash for c in comp.candidates]
    assert len(hashes) == len(set(hashes))
    again = compose_generation([], 40, seed=1, pairs=PAIRS)
    assert [c.genome_hash for c in again.candidates] == hashes


def test_survivors_promote_kept_mutate_only_through_children() -> None:
    gs = rules(12)
    promoted, mutated = gs[0], gs[1]
    killed = gs[2]
    previous = [
        prev(promoted, "promote", 0.6),
        prev(mutated, "mutate", 0.4),
        prev(killed, "kill", 0.1),
    ]
    comp = compose_generation(previous, 60, seed=2, pairs=PAIRS, exclude={genome_hash(gs[3])})
    assert comp.basis == "survivors"
    by_hash = {c.genome_hash: c for c in comp.candidates}
    assert by_hash[genome_hash(promoted)].role == "survivor"
    assert by_hash[genome_hash(promoted)].forced_fine
    assert genome_hash(mutated) not in by_hash  # entre seulement par ses mutations
    assert genome_hash(killed) not in by_hash
    assert genome_hash(gs[3]) not in by_hash
    kids = [c for c in comp.candidates if c.role in ("mutation", "crossover")]
    survivors = {genome_hash(promoted), genome_hash(mutated)}
    assert kids and all(set(c.parents) <= survivors for c in kids)
    assert sum(1 for c in kids if c.parents == (genome_hash(mutated),)) >= 5
    assert sum(1 for c in comp.candidates if not c.is_witness) == 60
    assert len(by_hash) == len(comp.candidates)


def test_zero_survivors_breeds_from_top_ten_by_score() -> None:
    gs = rules(30)
    previous = [prev(g, "kill", float(i)) for i, g in enumerate(gs)]
    comp = compose_generation(previous, 50, seed=4, pairs=PAIRS)
    assert comp.basis == "top_score"
    top10 = {genome_hash(g) for g in gs[-10:]}
    kids = [c for c in comp.candidates if c.parents]
    assert kids and all(set(c.parents) <= top10 for c in kids)
    assert {c.role for c in kids} == {"mutation", "crossover"}
    assert all(c.genome_hash not in {genome_hash(g) for g in gs} for c in comp.candidates)


def test_ai_proposals_enter_with_forced_fine_pass() -> None:
    proposal = rules(4, seed=9)[0]
    comp = compose_generation([], 10, seed=1, pairs=PAIRS, ai_proposals=[proposal])
    first = comp.candidates[0]
    assert first.genome_hash == genome_hash(proposal)
    assert first.role == "ai_engine" and first.origin == "ai_engine" and first.forced_fine


def test_genomes_with_missing_pairs_are_dropped() -> None:
    g = parse_rule_genome(
        rules(2)[0].model_dump(mode="json") | {"pairs": ["DOGE/USDT"], "position_size": 0.25}
    )
    comp = compose_generation([prev(g, "promote", 0.9)], 10, seed=1, pairs=PAIRS)
    assert genome_hash(g) not in {c.genome_hash for c in comp.candidates}


# --- persistance et promotion (evaluation fabriquee) --------------------------------------------


def _metrics(net: float) -> AgentMetrics:
    return AgentMetrics(
        n_windows=2, n_trades=120, net_return=net, max_drawdown=-0.05, btc_hold_return=0.01,
        sharpe=2.0, sharpe_period=0.02, dsr=0.9, loo_sharpe=1.5, pbo=0.05, robustness=0.8,
        neighbors=2, regimes_active=2, regimes_positive=2, winning_windows=2,
        window_returns=(net / 2, net / 2), regime_pnl=(("bull", 0.1),), components=(("dsr", 0.9),),
    )  # fmt: skip


def _verdict(h: str, verdict: str, score: float) -> Verdict:
    vault = VaultPerf(0.02, -0.01, 10, 0.0)
    reasons: tuple[Reason, ...] = (Reason("score_ok", "score au-dessus du seuil"),)
    if verdict == "kill":
        reasons = (Reason("net_loss", "gain net negatif"), Reason("min_trades", "peu de trades"))
    return Verdict(h, verdict, score, "net_loss" if verdict == "kill" else None, reasons,
                   _metrics(0.1 * score), vault, "pass")  # fmt: skip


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


def _fabricated(n: int, verdicts: dict[int, tuple[str, float]]) -> tuple[list[Candidate], Any]:
    comp = compose_generation([], n, seed=11, pairs=PAIRS)
    cands = comp.candidates
    fast = [
        FastResult(i, c.genome_hash, 0.01 * i, -0.02, 5, 0.01 * i, c.is_witness)
        for i, c in enumerate(cands)
    ]
    vs = tuple(_verdict(cands[i].genome_hash, v, s) for i, (v, s) in verdicts.items())
    judgement = Judgement(vs, 0.2, 10, n, 0.1, 0.01)
    ev = Evaluation(
        fast=fast, fine=list(verdicts), judgement=judgement, btc_windows=[], btc_vault=0.0,
        btc_vault_dd=-0.01, vault={}, equity={}, regimes_share={}, neighbors_simulated=0,
        durations={"fast": 1.0, "fine": 2.0},
    )  # fmt: skip
    return cands, ev


def test_persist_promotes_capped_and_sets_statuses(mem_engine: Engine) -> None:
    verdicts = {0: ("promote", 0.9), 1: ("promote", 0.7), 2: ("mutate", 0.4), 3: ("kill", 0.2)}
    cands, ev = _fabricated(8, verdicts)
    with factory(mem_engine)() as s:
        gen = ArenaGeneration(run_date="2026-06-08")
        s.add(gen)
        s.flush()
        report = persist_generation(s, gen, cands, ev, NightlyConfig(max_promoted=1))
        s.commit()
        assert report["promoted_to_stage2"] == 1
        assert report["verdicts"] == {"promote": 2, "mutate": 1, "kill": 1}
        assert report["best"]["score"] == 0.9
        rows = {g.genome_hash: g for g in s.execute(select(ArenaGenome)).scalars()}
        assert len(rows) == 10  # 8 agents + 2 temoins
        top = rows[cands[0].genome_hash]
        assert top.stage == 2 and top.status == "alive"
        second = rows[cands[1].genome_hash]
        assert second.stage == 1 and second.status == "alive"  # au-dela du plafond
        assert rows[cands[2].genome_hash].status == "alive"
        assert rows[cands[3].genome_hash].status == "killed"
        assert rows[cands[5].genome_hash].status == "killed"  # arrete a la passe rapide
        events = list(s.execute(select(ArenaStageEvent)).scalars())
        assert len(events) == 1 and events[0].genome_id == top.id
        assert events[0].from_stage == 1 and events[0].to_stage == 2
        assert "promu par la generation" in events[0].reason
        results = {r.genome_id: r for r in s.execute(select(ArenaResult)).scalars()}
        assert len(results) == 10
        ranks = sorted(r.rank for r in results.values() if r.rank is not None)
        assert ranks == list(range(1, 9))
        assert results[top.id].rank == 1 and results[rows[cands[2].genome_hash].id].rank == 3
        fast_only = results[rows[cands[5].genome_hash].id]
        assert fast_only.sim_pass == "fast" and fast_only.verdict == "kill"
        assert fast_only.eliminated_by == "fast_pass" and fast_only.score is None
        assert "passe rapide" in fast_only.reason
        # rejouer la meme generation ne duplique rien
        persist_generation(s, gen, cands, ev, NightlyConfig(max_promoted=1))
        s.commit()
        assert s.execute(select(func.count()).select_from(ArenaResult)).scalar_one() == 10
        assert s.execute(select(func.count()).select_from(ArenaGenome)).scalar_one() == 10
        assert s.execute(select(func.count()).select_from(ArenaStageEvent)).scalar_one() == 1


def test_persist_retires_old_alive_stage1_genomes(mem_engine: Engine) -> None:
    cands, ev = _fabricated(4, {0: ("kill", 0.1)})
    with factory(mem_engine)() as s:
        old = ArenaGenome(genome_hash="old", genome_json="{}", status="alive", stage=1)
        paper = ArenaGenome(genome_hash="paper", genome_json="{}", status="alive", stage=2)
        s.add_all([old, paper])
        gen = ArenaGeneration(run_date="2026-06-08")
        s.add(gen)
        s.flush()
        report = persist_generation(s, gen, cands, ev, NightlyConfig())
        s.commit()
        assert report["retired"] == 1
        assert old.status == "retired" and paper.status == "alive"


# --- run de bout en bout (donnees synthetiques) -------------------------------------------------


@pytest.fixture(scope="module")
def mini_store(tmp_path_factory: pytest.TempPathFactory) -> CandleStore:
    return synthetic_store(tmp_path_factory.mktemp("arena-nightly"))


def _count(s: Session, model: Any) -> int:
    return int(s.execute(select(func.count()).select_from(model)).scalar_one())


def test_run_nightly_end_to_end_idempotent_and_next_night(
    mem_engine: Engine, mini_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[Any] = []
    monkeypatch.setattr("app.core.notify.publish", sent.append)
    f = factory(mem_engine)
    cfg = mini_config()
    report = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=cfg)
    assert report["status"] == "done", report
    with f() as s:
        gen = s.execute(select(ArenaGeneration)).scalar_one()
        assert gen.run_date == RUN_DATE.isoformat() and gen.status == "done"
        assert gen.population == 20 and gen.fine_pass_size >= 10
        assert gen.finished_at is not None and gen.fast_pass_s is not None
        windows = json.loads(gen.windows_json)
        assert windows["pairs"] == list(MINI_PAIRS) and len(windows["folds"]) == 4
        summary = json.loads(gen.summary_json)
        assert summary["memory_mb"] > 0 and summary["durations"]["total"] > 0
        assert summary["basis"] == "none" and summary["composition"]["seed"] == 20
        assert sum(summary["verdicts"].values()) == gen.fine_pass_size
        assert _count(s, ArenaResult) == 22 and _count(s, ArenaGenome) == 22
        witnesses = s.execute(
            select(ArenaGenome.family, ArenaResult.net_return)
            .join(ArenaResult, ArenaResult.genome_id == ArenaGenome.id)
            .where(ArenaGenome.is_witness.is_(True))
        ).all()
        by_family = {str(fam): net for fam, net in witnesses}
        assert by_family["witness:cash"] == 0.0
        assert by_family["witness:btc_hold"] is not None
        one = (
            s.execute(
                select(ArenaResult).where(
                    ArenaResult.verdict.is_not(None), ArenaResult.sim_pass == "fine"
                )
            )
            .scalars()
            .first()
        )
        assert one is not None and one.sim_pass == "fine"
        eq = json.loads(one.metrics_json)["equity"]
        assert 2 <= len(eq["ts"]) <= 200 and eq["v"][0] == 1.0
        gen_id = gen.id
    assert len(sent) == 1 and sent[0].category == "arena"

    # meme nuit : rien de plus
    again = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=cfg)
    assert again == {
        "status": "already_done",
        "generation_id": gen_id,
        "run_date": "2026-06-08",
        "rounds": 1,
        "rounds_per_day": 1,
    }
    with f() as s:
        assert _count(s, ArenaGeneration) == 1 and _count(s, ArenaResult) == 22

    # nuit suivante : base = survivants ou top par score de la veille
    nxt = run_nightly(RUN_DATE + timedelta(days=1), session_factory=f, store=mini_store, config=cfg)
    assert nxt["status"] == "done"
    with f() as s:
        gen2 = s.get(ArenaGeneration, nxt["generation_id"])
        assert gen2 is not None
        summary2 = json.loads(gen2.summary_json)
        assert summary2["previous_generation_id"] == gen_id
        assert summary2["basis"] in ("survivors", "top_score")
        children = list(
            s.execute(
                select(ArenaGenome).where(ArenaGenome.origin.in_(("mutation", "crossover")))
            ).scalars()
        )
        assert children and all(json.loads(c.parents_json) for c in children)
        assert all(c.birth_generation_id == gen2.id for c in children)
        hashes = list(s.execute(select(ArenaGenome.genome_hash)).scalars())
        assert len(hashes) == len(set(hashes))
        assert _count(s, ArenaResult) == 44


def test_extra_rounds_same_date_chain_and_stop_at_cap(
    mem_engine: Engine, mini_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-033 : le tour 2 repart du tour 1 de la meme date, graine AAAAMMJJ x 100 + 2, part de
    descendants des tours supplementaires ; au-dela de `rounds_per_day`, rien n'est lance."""
    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    f = factory(mem_engine)
    cfg = mini_config(rounds_per_day=2, extra_round_offspring_share=0.2)
    first = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=cfg)
    assert first["status"] == "done" and first["round"] == 1
    second = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=cfg)
    assert second["status"] == "done" and second["round"] == 2
    with f() as s:
        g1 = s.get(ArenaGeneration, first["generation_id"])
        g2 = s.get(ArenaGeneration, second["generation_id"])
        assert g1 is not None and g2 is not None
        assert (g1.run_date, g1.round_no) == (g2.run_date, 1) and g2.round_no == 2
        assert g1.seed == 20260608 and g2.seed == 20260608 * 100 + 2
        summary2 = json.loads(g2.summary_json)
        assert summary2["previous_generation_id"] == g1.id and summary2["round"] == 2
        # essais cumules : le tour 2 compte les genomes du tour 1
        assert summary2["n_trials_prior"] >= g1.fine_pass_size
    third = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=cfg)
    assert third["status"] == "already_done" and third["rounds"] == 2
    assert third["generation_id"] == second["generation_id"]
    # le lendemain repart du dernier tour de la veille
    nxt = run_nightly(RUN_DATE + timedelta(days=1), session_factory=f, store=mini_store, config=cfg)
    assert nxt["status"] == "done" and nxt["round"] == 1
    with f() as s:
        g3 = s.get(ArenaGeneration, nxt["generation_id"])
        assert g3 is not None
        assert json.loads(g3.summary_json)["previous_generation_id"] == second["generation_id"]


def test_promotion_cap_is_shared_by_rounds_of_a_date(mem_engine: Engine) -> None:
    f = factory(mem_engine)
    with f() as s:
        g1 = ArenaGeneration(run_date="2026-06-08", round_no=1, status="done")
        g2 = ArenaGeneration(run_date="2026-06-08", round_no=2, status="running")
        other = ArenaGeneration(run_date="2026-06-07", round_no=1, status="done")
        s.add_all([g1, g2, other])
        s.flush()
        s.add_all([
            ArenaStageEvent(genome_id=1, from_stage=1, to_stage=2, generation_id=g1.id),
            ArenaStageEvent(genome_id=2, from_stage=1, to_stage=2, generation_id=g1.id),
            ArenaStageEvent(genome_id=3, from_stage=1, to_stage=2, generation_id=other.id),
            ArenaStageEvent(genome_id=1, from_stage=2, to_stage=1, generation_id=g1.id),
        ])  # fmt: skip
        s.commit()
        assert nightly.promoted_same_date(s, g2) == 2
        assert nightly.promoted_same_date(s, g1) == 0
        assert nightly.promoted_same_date(s, other) == 0


def test_skips_without_enough_pairs(mem_engine: Engine, tmp_path: Path) -> None:
    store = synthetic_store(tmp_path, pairs=MINI_PAIRS[:3], days=2)
    f = factory(mem_engine)
    report = run_nightly(RUN_DATE, session_factory=f, store=store, config=mini_config())
    assert report["status"] == "skipped" and report["pairs"] < 5
    with f() as s:
        assert _count(s, ArenaGeneration) == 0


def test_skips_without_vectorbt(
    mem_engine: Engine, mini_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nightly, "missing_dependencies", lambda: ["vectorbt"])
    report = run_nightly(RUN_DATE, session_factory=factory(mem_engine), store=mini_store,
                         config=mini_config())  # fmt: skip
    assert report == {"status": "skipped", "reason": "dependances manquantes",
                      "missing": ["vectorbt"]}  # fmt: skip


def test_failure_is_recorded_then_retried_in_same_row(
    mem_engine: Engine, mini_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    f = factory(mem_engine)
    real = nightly.evaluate_population

    def boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("panne simulee")

    monkeypatch.setattr(nightly, "evaluate_population", boom)
    with pytest.raises(RuntimeError):
        run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=mini_config())
    with f() as s:
        gen = s.execute(select(ArenaGeneration)).scalar_one()
        assert gen.status == "failed" and "panne simulee" in (gen.error or "")
        failed_id = gen.id
    monkeypatch.setattr(nightly, "evaluate_population", real)
    report = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=mini_config())
    assert report["status"] == "done" and report["generation_id"] == failed_id
    with f() as s:
        assert _count(s, ArenaGeneration) == 1


def test_concurrent_run_is_refused(mem_engine: Engine, mini_store: CandleStore) -> None:
    assert nightly._RUN_LOCK.acquire(blocking=False)
    try:
        assert nightly.is_running()
        report = run_nightly(RUN_DATE, session_factory=factory(mem_engine), store=mini_store,
                             config=mini_config())  # fmt: skip
        assert report == {"status": "busy"}
    finally:
        nightly._RUN_LOCK.release()


def test_scheduler_runs_nightly_at_0215_utc() -> None:
    from app.core.scheduler import build_scheduler

    job = {j.id: j for j in build_scheduler().get_jobs()}["arena_nightly"]
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["hour"] == "2" and fields["minute"] == "15"
    assert str(job.trigger.timezone) == "UTC"


def test_scheduler_job_delegates_to_run_nightly(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import scheduler

    calls: list[dict[str, Any]] = []

    def fake(**k: Any) -> dict[str, Any]:
        calls.append(k)
        return {"status": "skipped"}

    monkeypatch.setattr(nightly, "run_nightly", fake)
    scheduler.job_arena_nightly()
    assert calls == [{}]


def test_scheduler_job_chains_rounds_until_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import scheduler

    reports = iter([{"status": "done"}, {"status": "done"}, {"status": "already_done"}])
    calls: list[dict[str, Any]] = []

    def fake(**k: Any) -> dict[str, Any]:
        calls.append(k)
        return next(reports)

    monkeypatch.setattr(nightly, "run_nightly", fake)
    scheduler.job_arena_nightly()
    assert len(calls) == 3
