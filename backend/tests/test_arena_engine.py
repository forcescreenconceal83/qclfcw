# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AI-Engine de l'arene (lot 10.9) : faux client LLM, aucun appel reseau.

JSON invalide refuse, genome invalide rejete, hypothese deja refutee refusee, file consommee par
le run nocturne, mise a jour des statuts, mode degrade, apport mesure, API.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.agents import arena_engine as engine
from app.agents import base as agents_base
from app.agents.arena_engine import (
    EXAMPLE_GENOME,
    ai_contribution,
    check_genome,
    run_engine,
    update_hypotheses,
)
from app.agents.base import LlmClient, RawResponse
from app.arena.ai_queue import apply_ai_proposals, pending_ai_proposals
from app.arena.genome import RuleGenome, canonical_json, genome_hash, parse_rule_genome
from app.arena.population import generate_population
from app.core.config import Settings
from app.models import (
    ArenaAiReview,
    ArenaGeneration,
    ArenaGenome,
    ArenaHypothesis,
    ArenaResult,
    Base,
    LlmCall,
)

PAIRS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT"]
S = Settings(_env_file=None, llm_daily_budget_usd=5.0, anthropic_api_key="")


class FakeTransport:
    """Reponse fixe, aucun reseau ; compte les appels et garde le dernier prompt."""

    def __init__(self, payload: Any) -> None:
        self.text = payload if isinstance(payload, str) else json.dumps(payload)
        self.calls = 0
        self.last_user = ""

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        self.calls += 1
        self.last_user = user
        return RawResponse(text=self.text, input_tokens=8000, output_tokens=3000, model=model)


def fake_llm(payload: Any) -> tuple[LlmClient, FakeTransport]:
    t = FakeTransport(payload)
    return LlmClient(S, transport=t), t


def genome_dict(**changes: Any) -> dict[str, Any]:
    g = copy.deepcopy(EXAMPLE_GENOME)
    g.update(changes)
    return g


def llm_payload(hypotheses: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "explanation": "Les meilleurs agents gagnent par peu de trades bien filtres ; "
        "les autres meurent de frais et de drawdown.",
        "anomalies": [{"kind": "family_dominance", "subject": "s001-rsi", "text": "Domine."}],
        "hypotheses": hypotheses,
        **extra,
    }


def rules(n: int, seed: int = 3) -> list[RuleGenome]:
    pop = generate_population(seed=seed, size=n, n_structures=max(1, n // 2), pairs=PAIRS)
    return [m.genome for m in pop if isinstance(m.genome, RuleGenome)]


def add_generation(
    session: Session, run_date: str = "2026-06-08", **summary: Any
) -> ArenaGeneration:
    base: dict[str, Any] = {
        "verdicts": {"promote": 0, "mutate": 1, "kill": 2},
        "fast_only": 1,
        "reasons": {"net_loss": 2, "fast_pass": 1, "score_ok": 1},
        "btc_hold_test": -0.1,
        "pbo": 0.2,
    }
    gen = ArenaGeneration(
        run_date=run_date,
        status="done",
        population=4,
        fine_pass_size=3,
        summary_json=json.dumps(base | summary),
        windows_json=json.dumps({"pairs": PAIRS, "params": {"min_trades": 50}}),
    )
    session.add(gen)
    session.flush()
    return gen


def add_genome(
    session: Session,
    genome: RuleGenome,
    *,
    origin: str = "seed",
    birth: int | None = None,
    status: str = "alive",
    lineage: str | None = None,
    family: str = "s001-rsi",
) -> ArenaGenome:
    h = genome_hash(genome)
    row = ArenaGenome(
        genome_hash=h,
        genome_json=canonical_json(genome),
        family=family,
        origin=origin,
        birth_generation_id=birth,
        status=status,
        lineage=lineage or h,
    )
    session.add(row)
    session.flush()
    return row


def add_result(
    session: Session,
    gen_id: int,
    genome_id: int,
    verdict: str,
    score: float | None,
    *,
    sim_pass: str = "fine",
    rank: int = 1,
    reasons: tuple[str, ...] = (),
) -> ArenaResult:
    row = ArenaResult(
        generation_id=gen_id,
        genome_id=genome_id,
        sim_pass=sim_pass,
        verdict=verdict,
        score=score,
        rank=rank,
        net_return=0.02,
        max_drawdown=-0.05,
        n_trades=80,
        eliminated_by=reasons[0] if reasons else None,
        metrics_json=json.dumps({"reason_codes": list(reasons), "sharpe": 1.1}),
    )
    session.add(row)
    session.flush()
    return row


def populated(session: Session) -> ArenaGeneration:
    gen = add_generation(session)
    gs = rules(4)
    for k, (g, (verdict, score)) in enumerate(
        zip(gs, [("mutate", 0.35), ("kill", 0.1), ("kill", 0.05), ("kill", None)], strict=True)
    ):
        row = add_genome(
            session, g, birth=gen.id, status="alive" if verdict == "mutate" else "killed"
        )
        add_result(session, gen.id, row.id, verdict, score, rank=k + 1,
                   sim_pass="fast" if score is None else "fine",
                   reasons=() if verdict == "mutate" else ("net_loss",))  # fmt: skip
    return gen


@pytest.fixture(autouse=True)
def _reset_llm() -> Iterator[None]:
    agents_base.set_llm(None)
    yield
    agents_base.set_llm(None)


# --- sortie du LLM et controle des genomes ------------------------------------------------------


def test_example_genome_of_the_prompt_is_valid() -> None:
    genome, reasons = check_genome(EXAMPLE_GENOME, PAIRS, [])
    assert reasons == [] and isinstance(genome, RuleGenome)
    assert "\u2014" not in engine.system_prompt(5)


def test_valid_output_queues_genomes_and_rejects_invalid_ones(session: Session) -> None:
    gen = populated(session)
    bad_threshold = genome_dict()
    bad_threshold["entry"] = {
        "type": "predicate", "brick": {"brick": "rsi", "period": 14}, "op": "lt",
        "threshold": 150,
    }  # fmt: skip
    llm, t = fake_llm(
        llm_payload(
            [
                {
                    "statement": "Un RSI bas filtre par une volatilite faible survit au juge.",
                    "refuted_if": "tous les genomes tues",
                    "genomes": [genome_dict(), bad_threshold],
                },
                {
                    "statement": "Trader une paire hors univers ameliore le score.",
                    "genomes": [
                        genome_dict(pairs=["DOGE/EUR"]),
                        genome_dict(stop_loss=0.9),
                        genome_dict(
                            entry={
                                "type": "predicate",
                                "brick": {"brick": "sentiment"},
                                "op": "gt",
                                "threshold": 0.2,
                            }
                        ),
                    ],
                },
            ]
        )  # fmt: skip
    )
    report = run_engine(session, gen.id, llm=llm, settings=S)
    assert t.calls == 1 and report["source"] == "llm"
    assert report["hypotheses"] == 2 and report["genomes_queued"] == 1
    assert report["genomes_rejected"] == 4 and report["hypotheses_rejected"] == 1
    call = session.execute(select(LlmCall)).scalar_one()
    assert call.agent == "arena_engine" and call.ok and call.cost_usd > 0
    # la memoire et le schema du genome sont donnes au LLM
    sent = json.loads(t.last_user)
    assert "genome_schema" in sent and "refuted" in sent["memory"]
    assert sent["generation_facts"]["best_agents"][0]["summary_fr"].startswith(("Achète", "Sur"))

    h1, h2 = session.execute(select(ArenaHypothesis).order_by(ArenaHypothesis.id)).scalars()
    assert h1.status == "open" and h1.llm_call_id == call.id
    assert "Réfutée si : tous les genomes tues" in h1.rationale
    assert h2.status == "rejected" and h2.lesson and "aucun génome valide" in h2.lesson
    props = list(
        session.execute(
            select(ArenaAiReview).where(ArenaAiReview.kind == "proposal").order_by(ArenaAiReview.id)
        ).scalars()
    )
    assert [p.accepted for p in props] == [None, False, False, False, False]
    reasons = [json.loads(p.payload_json)["reasons"] for p in props]
    assert any("hors de la plage" in r for r in reasons[1])
    assert any("hors de l'univers" in r or "hors des donnees" in r for r in reasons[2])
    assert any("stop_loss" in r for r in reasons[3])
    assert any("sentiment" in r for r in reasons[4])
    # seule la proposition valide est dans la file
    queue = pending_ai_proposals(session)
    assert [q.genome_hash for q in queue] == [genome_hash(parse_rule_genome(EXAMPLE_GENOME))]
    assert queue[0].hypothesis_id == h1.id
    review = session.execute(
        select(ArenaAiReview).where(ArenaAiReview.kind == "explanation")
    ).scalar_one()
    assert review.content.startswith("Les meilleurs") and review.llm_call_id == call.id
    anomalies = (
        session.execute(select(ArenaAiReview).where(ArenaAiReview.kind == "anomaly"))
        .scalars()
        .all()
    )
    assert len(anomalies) == 1 and anomalies[0].subject_id == review.id


def test_invalid_json_is_refused_and_falls_back_to_template(session: Session) -> None:
    gen = populated(session)
    for payload in (
        "ceci n'est pas du JSON",
        {"explanation": "court"},
        {"explanation": "x" * 30, "hypotheses": [{"statement": "trop", "genomes": []}]},
    ):
        llm, _ = fake_llm(payload)
        report = run_engine(session, gen.id, llm=llm, settings=S)
        assert report["source"] == "template"
        assert report["degraded_reason"].startswith("réponse du LLM refusée")
    calls = session.execute(select(LlmCall)).scalars().all()
    assert len(calls) == 3 and not any(c.ok for c in calls)
    assert session.execute(select(func.count()).select_from(ArenaHypothesis)).scalar_one() == 0
    reviews = (
        session.execute(select(ArenaAiReview).where(ArenaAiReview.kind == "explanation"))
        .scalars()
        .all()
    )
    assert len(reviews) == 3 and all("Résumé généré sans LLM" in r.content for r in reviews)


def test_degraded_mode_without_key(session: Session) -> None:
    gen = populated(session)
    llm = LlmClient(S)  # aucune cle, aucun transport
    assert llm.available is False
    report = run_engine(session, gen.id, llm=llm, settings=S)
    assert report["source"] == "template" and report["degraded_reason"] == "clé LLM absente"
    assert report["llm_call_id"] is None
    assert session.execute(select(func.count()).select_from(LlmCall)).scalar_one() == 0
    assert session.execute(select(func.count()).select_from(ArenaHypothesis)).scalar_one() == 0
    assert pending_ai_proposals(session) == []
    review = session.execute(
        select(ArenaAiReview).where(ArenaAiReview.kind == "explanation")
    ).scalar_one()
    assert f"Génération {gen.id}" in review.content and "1 en mutation" in review.content
    assert "\u2014" not in review.content
    assert json.loads(review.payload_json)["source"] == "template"


def test_no_generation_does_nothing(session: Session) -> None:
    llm, t = fake_llm(llm_payload([]))
    assert run_engine(session, llm=llm, settings=S)["status"] == "no_generation"
    assert t.calls == 0


def test_hypotheses_are_truncated_to_k(session: Session) -> None:
    gen = populated(session)
    hyps = [
        {"statement": f"Hypothese numero {i} sur le take profit.",
         "genomes": [genome_dict(take_profit=0.01 + i / 100)]}
        for i in range(7)
    ]  # fmt: skip
    llm, _ = fake_llm(llm_payload(hyps))
    cfg = Settings(_env_file=None, arena_engine_max_hypotheses=3)
    report = run_engine(session, gen.id, llm=llm, settings=cfg)
    assert report["hypotheses"] == 3 and report["genomes_queued"] == 3


# --- memoire : refus de ce qui a deja ete teste -------------------------------------------------


def test_already_refuted_hypothesis_is_refused(session: Session) -> None:
    gen = populated(session)
    statement = "Un RSI bas filtre par une volatilite faible survit au juge."
    llm, _ = fake_llm(llm_payload([{"statement": statement, "genomes": [genome_dict()]}]))
    run_engine(session, gen.id, llm=llm, settings=S)
    h = session.execute(select(ArenaHypothesis)).scalar_one()
    h.status = "refuted"  # comme si ses genomes etaient tous morts
    session.flush()
    # meme genome sous un autre enonce : refuse (hypothese refutee)
    llm2, _ = fake_llm(llm_payload([
        {"statement": "Autre idee mais meme genome exactement.", "genomes": [genome_dict()]},
        {"statement": "  un RSI BAS filtre par une volatilité faible, survit au juge ! ",
         "genomes": [genome_dict(take_profit=0.05)]},
    ]))  # fmt: skip
    report = run_engine(session, gen.id, llm=llm2, settings=S)
    assert report["genomes_queued"] == 0 and report["hypotheses_rejected"] == 2
    rows = list(session.execute(select(ArenaHypothesis).order_by(ArenaHypothesis.id)).scalars())
    assert [r.status for r in rows] == ["refuted", "rejected", "rejected"]
    reasons = [
        json.loads(p.payload_json)["reasons"]
        for p in session.execute(
            select(ArenaAiReview).where(ArenaAiReview.kind == "proposal", ArenaAiReview.id > 1)
        ).scalars()
    ]
    flat = [r for rs in reasons for r in rs]
    assert "génome d'une hypothèse déjà réfutée" in flat
    assert "hypothèse identique à une hypothèse déjà réfutée" in flat
    assert pending_ai_proposals(session) == []


def test_genome_already_evaluated_is_refused(session: Session) -> None:
    gen = populated(session)
    known = session.execute(select(ArenaGenome).limit(1)).scalar_one()
    raw = json.loads(known.genome_json)
    llm, _ = fake_llm(llm_payload([{"statement": "Reprendre un agent deja vu.", "genomes": [raw]}]))
    report = run_engine(session, gen.id, llm=llm, settings=S)
    assert report["genomes_queued"] == 0
    p = session.execute(select(ArenaAiReview).where(ArenaAiReview.kind == "proposal")).scalar_one()
    assert "génome déjà évalué dans l'arène (même hachage)" in json.loads(p.payload_json)["reasons"]


def test_rerun_on_same_generation_withdraws_pending_proposals(session: Session) -> None:
    gen = populated(session)
    llm, _ = fake_llm(
        llm_payload([{"statement": "Premiere idee a tester.", "genomes": [genome_dict()]}])
    )
    run_engine(session, gen.id, llm=llm, settings=S)
    llm2, _ = fake_llm(llm_payload([{"statement": "Deuxieme idee a tester.",
                                      "genomes": [genome_dict(take_profit=0.04)]}]))  # fmt: skip
    report = run_engine(session, gen.id, llm=llm2, settings=S)
    assert report["withdrawn"] == 1 and report["genomes_queued"] == 1
    first, second = session.execute(select(ArenaHypothesis).order_by(ArenaHypothesis.id)).scalars()
    assert first.status == "withdrawn" and second.status == "open"
    assert len(pending_ai_proposals(session)) == 1


# --- retour : statuts ---------------------------------------------------------------------------


def _hypothesis(
    session: Session, genome_ids: list[int], statement: str = "Une idee."
) -> ArenaHypothesis:
    h = ArenaHypothesis(statement=statement, status="open", genome_ids_json=json.dumps(genome_ids))
    session.add(h)
    session.flush()
    return h


def test_status_updates_confirmed_refuted_pending(session: Session) -> None:
    gen = add_generation(session)
    gs = rules(12, seed=11)
    # a : promu -> confirmee
    a = add_genome(session, gs[0], origin="ai_engine", birth=gen.id)
    add_result(session, gen.id, a.id, "promote", 0.6)
    # b : mute avec un bon score -> confirmee
    b = add_genome(session, gs[1], origin="ai_engine", birth=gen.id)
    add_result(session, gen.id, b.id, "mutate", 0.55, reasons=("vault_consumed",))
    # c : tous tues, aucun vivant -> refutee
    c1 = add_genome(session, gs[2], origin="ai_engine", birth=gen.id, status="killed")
    c2 = add_genome(session, gs[3], origin="ai_engine", birth=gen.id, status="killed")
    add_result(session, gen.id, c1.id, "kill", 0.1, reasons=("net_loss",))
    add_result(session, gen.id, c2.id, "kill", None, sim_pass="fine", reasons=("max_drawdown",))
    # d : mute avec un score faible, encore vivant -> en attente
    d = add_genome(session, gs[4], origin="ai_engine", birth=gen.id)
    add_result(session, gen.id, d.id, "mutate", 0.32)
    # e : retire au profit d'un descendant promu plus tard -> confirmee
    e = add_genome(session, gs[5], origin="ai_engine", birth=gen.id, status="retired")
    add_result(session, gen.id, e.id, "mutate", 0.31)
    gen2 = add_generation(session, "2026-06-09")
    kid = add_genome(session, gs[6], origin="mutation", birth=gen2.id, lineage=e.genome_hash)
    add_result(session, gen2.id, kid.id, "promote", 0.7)
    # f : mute faible puis descendants tous tues -> refutee
    f = add_genome(session, gs[7], origin="ai_engine", birth=gen.id, status="retired")
    add_result(session, gen.id, f.id, "mutate", 0.31)
    fk = add_genome(session, gs[8], origin="mutation", birth=gen2.id, lineage=f.genome_hash,
                    status="killed")  # fmt: skip
    add_result(session, gen2.id, fk.id, "kill", 0.2, reasons=("overfit",))
    # g : un genome en test, un encore en file -> en attente
    g = add_genome(session, gs[9], origin="ai_engine", birth=gen.id, status="killed")
    add_result(session, gen.id, g.id, "kill", 0.1, reasons=("net_loss",))

    ha, hb = _hypothesis(session, [a.id]), _hypothesis(session, [b.id])
    hc, hd = _hypothesis(session, [c1.id, c2.id]), _hypothesis(session, [d.id])
    he, hf, hg = (
        _hypothesis(session, [e.id]),
        _hypothesis(session, [f.id]),
        _hypothesis(session, [g.id]),
    )
    session.add(ArenaAiReview(kind="proposal", subject_type="hypothesis", subject_id=hg.id,
                              accepted=None, payload_json="{}"))  # fmt: skip
    # h : aucun genome entre, propositions ecartees -> refusee
    hh = _hypothesis(session, [])
    dropped = json.dumps({"reasons": ["population pleine"]})
    session.add(ArenaAiReview(kind="proposal", subject_type="hypothesis", subject_id=hh.id,
                              accepted=False, payload_json=dropped))  # fmt: skip
    session.flush()

    changed = update_hypotheses(session, good_score=0.5)
    assert changed == {"confirmed": 3, "refuted": 2, "rejected": 1}
    assert [x.status for x in (ha, hb, hc, hd, he, hf, hg, hh)] == [
        "confirmed", "confirmed", "refuted", "open", "confirmed", "refuted", "open", "rejected",
    ]  # fmt: skip
    assert ha.lesson and "promu" in ha.lesson and ha.closed_at is not None
    assert hb.lesson and "en mutation avec un score de 0,55" in hb.lesson
    assert he.lesson and "descendant" in he.lesson
    assert hc.lesson and "gain net nul ou négatif" in hc.lesson
    assert "drawdown au-delà de la limite" in hc.lesson
    assert hf.lesson and "1 descendant(s)" in hf.lesson
    assert hh.lesson and "population pleine" in hh.lesson
    assert json.loads(hd.result_json)["alive"] == 1 and hd.closed_at is None
    assert json.loads(hc.result_json)["lesson_source"] == "auto"
    # idempotent : un second passage ne change rien
    assert update_hypotheses(session, good_score=0.5) == {}


def test_llm_lessons_apply_only_to_closed_hypotheses(session: Session) -> None:
    gen = populated(session)
    closed = ArenaHypothesis(statement="Idee close.", status="refuted", lesson="auto",
                             result_json=json.dumps({"lesson_source": "auto"}))  # fmt: skip
    still = ArenaHypothesis(statement="Idee ouverte.", status="open", genome_ids_json="[]")
    session.add_all([closed, still])
    session.flush()
    dash = "Les filtres RSI seuls ne tiennent pas \u2014 frais."
    llm, t = fake_llm(llm_payload([], lessons=[
        {"hypothesis_id": closed.id, "lesson": dash},
        {"hypothesis_id": still.id, "lesson": "Trop tot."},
    ]))  # fmt: skip
    report = run_engine(session, gen.id, llm=llm, settings=S)
    assert report["lessons"] == 1
    assert closed.lesson == "Les filtres RSI seuls ne tiennent pas, frais."
    assert json.loads(closed.result_json)["lesson_source"] == "llm"
    assert still.lesson is None
    assert json.loads(t.last_user)["memory"]["to_learn"][0]["id"] == closed.id


# --- file consommee par le run nocturne ---------------------------------------------------------


def test_apply_ai_proposals_links_genome_and_hypothesis(session: Session) -> None:
    gen = populated(session)
    two = [genome_dict(), genome_dict(take_profit=0.05)]
    llm, _ = fake_llm(
        llm_payload([{"statement": "Deux variantes du take profit.", "genomes": two}])
    )
    run_engine(session, gen.id, llm=llm, settings=S)
    queue = pending_ai_proposals(session)
    assert len(queue) == 2
    gen2 = add_generation(session, "2026-06-09")
    row = add_genome(session, queue[0].genome, origin="ai_engine", birth=gen2.id)
    counts = apply_ai_proposals(session, gen2.id, queue, {queue[0].genome_hash})
    assert counts == {"queued": 2, "included": 1, "dropped": 1}
    assert row.hypothesis_id == queue[0].hypothesis_id
    h = session.get(ArenaHypothesis, queue[0].hypothesis_id)
    assert h is not None and json.loads(h.genome_ids_json) == [row.id]
    assert pending_ai_proposals(session) == []
    dropped = session.get(ArenaAiReview, queue[1].review_id)
    assert dropped is not None and dropped.accepted is False
    assert "écarté à la composition" in json.loads(dropped.payload_json)["reasons"][0]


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


def test_nightly_consumes_the_queue_then_updates_statuses(
    mem_engine: Engine, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("vectorbt")
    from app.arena.nightly import run_nightly
    from tests.arena_support import RUN_DATE, factory, mini_config, synthetic_store

    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    store = synthetic_store(tmp_path)
    proposal = genome_dict(pairs=["ETH/USDT"], position_size=0.5)
    llm, t = fake_llm(llm_payload([{"statement": "Le RSI bas sur ETH survit au juge.",
                                     "genomes": [proposal]}]))  # fmt: skip
    agents_base.set_llm(llm)
    f = factory(mem_engine)
    cfg = mini_config()

    first = run_nightly(RUN_DATE, session_factory=f, store=store, config=cfg)
    assert first["status"] == "done" and first["ai_engine"]["source"] == "llm"
    assert first["ai_engine"]["genomes_queued"] == 1 and t.calls == 1
    h = genome_hash(parse_rule_genome(proposal))
    with f() as s:
        assert len(pending_ai_proposals(s)) == 1
        assert s.execute(select(ArenaGenome).where(ArenaGenome.genome_hash == h)).first() is None

    second = run_nightly(RUN_DATE + timedelta(days=1), session_factory=f, store=store, config=cfg)
    assert second["status"] == "done"
    with f() as s:
        gen2 = s.get(ArenaGeneration, second["generation_id"])
        assert gen2 is not None
        summary = json.loads(gen2.summary_json)
        assert summary["composition"]["ai_engine"] == 1
        assert summary["ai_proposals"] == {"queued": 1, "included": 1, "dropped": 0}
        row = s.execute(select(ArenaGenome).where(ArenaGenome.genome_hash == h)).scalar_one()
        assert row.origin == "ai_engine" and row.birth_generation_id == gen2.id
        res = s.execute(select(ArenaResult).where(ArenaResult.genome_id == row.id)).scalar_one()
        assert res.sim_pass == "fine" and res.verdict in ("promote", "mutate", "kill")
        hyp = s.execute(select(ArenaHypothesis).order_by(ArenaHypothesis.id).limit(1)).scalar_one()
        assert row.hypothesis_id == hyp.id and json.loads(hyp.genome_ids_json) == [row.id]
        # statut mis a jour par l'AI-Engine apres la generation 2
        expected = {"promote": "confirmed", "kill": "refuted"}.get(str(res.verdict))
        if res.verdict == "mutate":
            expected = "confirmed" if (res.score or 0) >= 0.5 else "open"
        assert hyp.status == expected
        # la meme proposition, reproposee apres la nuit 2, est refusee (deja evaluee)
        props = (
            s.execute(
                select(ArenaAiReview)
                .where(ArenaAiReview.kind == "proposal")
                .order_by(ArenaAiReview.id)
            )
            .scalars()
            .all()
        )
        assert [p.accepted for p in props] == [True, False]
        # apport mesure : le genome de l'IA compte dans la generation 2
        contrib = ai_contribution(s)
        g2 = [g for g in contrib["generations"] if g["generation_id"] == gen2.id][0]
        assert g2["groups"]["ai_engine"]["n"] == 1 and g2["groups"]["ai_engine"]["fine"] == 1
        assert "mutation" in g2["groups"] or "crossover" in g2["groups"]


# --- apport mesure ------------------------------------------------------------------------------


def test_contribution_compares_ai_with_deterministic_mutation(session: Session) -> None:
    gen = add_generation(session)
    gs = rules(10, seed=21)
    plan = [("ai_engine", "promote", 0.6, "fine"), ("ai_engine", "kill", 0.2, "fine"),
            ("mutation", "mutate", 0.4, "fine"), ("mutation", "kill", 0.1, "fine"),
            ("mutation", "kill", None, "fast"), ("mutation", "kill", None, "fast"),
            ("seed", "kill", None, "fast")]  # fmt: skip
    for g, (origin, verdict, score, sim) in zip(gs, plan, strict=False):
        row = add_genome(session, g, origin=origin, birth=gen.id)
        add_result(session, gen.id, row.id, verdict, score, sim_pass=sim)
    # survivant ne d'une generation precedente : pas compte
    old = add_genome(session, gs[9], origin="mutation", birth=None)
    add_result(session, gen.id, old.id, "promote", 0.9)
    out = ai_contribution(session)
    groups = out["generations"][0]["groups"]
    ai, mut = groups["ai_engine"], groups["mutation"]
    assert (ai["n"], ai["promote"], ai["promote_rate"], ai["mean_score"]) == (2, 1, 0.5, 0.4)
    assert (mut["n"], mut["fine"], mut["mutate"]) == (4, 2, 1)
    assert mut["survival_rate"] == 0.25 and mut["fine_survival_rate"] == 0.5
    assert mut["mean_score"] == pytest.approx(0.25)
    assert out["totals"]["seed"]["n"] == 1


# --- API ----------------------------------------------------------------------------------------


def test_api_empty_state(client: TestClient) -> None:
    agents_base.set_llm(LlmClient(S))
    r = client.get("/arena/ai-engine")
    assert r.status_code == 200
    body = r.json()
    assert body["last_review"] is None and body["hypotheses"] == []
    assert body["llm"]["available"] is False and body["max_hypotheses"] == 5
    assert body["cost"] == {"total_usd": 0.0, "today_usd": 0.0, "calls": 0, "calls_today": 0}
    assert body["contribution"] == {"generations": [], "totals": {}}
    assert client.post("/arena/ai-engine/run").status_code == 409


def test_api_review_hypotheses_and_pagination(client: TestClient, session: Session) -> None:
    gen = populated(session)
    hyps = [
        {"statement": f"Hypothese {i} sur le take profit.",
         "genomes": [genome_dict(take_profit=0.02 + i / 100)]}
        for i in range(3)
    ]  # fmt: skip
    hyps.append({"statement": "Paire inconnue.", "genomes": [genome_dict(pairs=["DOGE/EUR"])]})
    llm, _ = fake_llm(llm_payload(hyps))
    run_engine(session, gen.id, llm=llm, settings=S)
    session.commit()
    body = client.get("/arena/ai-engine").json()
    review = body["last_review"]
    assert review["source"] == "llm" and review["generation_id"] == gen.id
    assert review["cost_usd"] > 0 and review["anomalies"][0]["kind"] == "family_dominance"
    assert body["status_counts"] == {"open": 3, "rejected": 1}
    assert body["queue_pending"] == 3 and body["cost"]["calls"] == 1
    rejected = [h for h in body["hypotheses"] if h["status"] == "rejected"][0]
    assert rejected["genomes"][0]["state"] == "rejected" and rejected["genomes"][0]["reasons"]
    queued = [h for h in body["hypotheses"] if h["status"] == "open"][0]
    assert queued["genomes"][0]["state"] == "queued"
    assert queued["genomes"][0]["summary_fr"].startswith("Achète BTC")

    page = client.get("/arena/ai-engine/hypotheses", params={"limit": 2, "offset": 1}).json()
    assert page["total"] == 4 and len(page["items"]) == 2
    only = client.get("/arena/ai-engine/hypotheses", params={"status": "rejected"}).json()
    assert only["total"] == 1 and only["items"][0]["statement"] == "Paire inconnue."
    assert client.get("/arena/ai-engine/hypotheses", params={"status": "bad"}).status_code == 422


def test_api_run_starts_in_background_and_refuses_concurrent(
    client: TestClient, session: Session
) -> None:
    agents_base.set_llm(LlmClient(S))
    gen = populated(session)
    session.commit()
    assert engine._LOCK.acquire(blocking=False)
    try:
        r = client.post("/arena/ai-engine/run")
        assert r.status_code == 409 and "tourne deja" in r.json()["detail"]
    finally:
        engine._LOCK.release()
    r = client.post("/arena/ai-engine/run")
    assert r.status_code == 202 and r.json() == {"started": True, "generation_id": gen.id}
    assert engine._LOCK.acquire(timeout=10)
    engine._LOCK.release()
    body = client.get("/arena/ai-engine").json()
    assert body["last_review"]["source"] == "template"
    assert body["last_review"]["degraded_reason"] == "clé LLM absente"


def test_api_run_refused_while_nightly_runs(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    populated(session)
    session.commit()
    monkeypatch.setattr("app.api.arena_engine._nightly_running", lambda: True)
    r = client.post("/arena/ai-engine/run")
    assert r.status_code == 409 and "run nocturne" in r.json()["detail"]
