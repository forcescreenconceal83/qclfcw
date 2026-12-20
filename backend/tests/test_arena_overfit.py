# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Anti-surapprentissage de l'evolution de l'arene (ADR-032) : nombre d'essais cumule du Sharpe
deflate, plafond de promotions par lignee, coffre-fort a usage unique par lignee, regimes du BTC
avec une bande de 0,5 ecart-type."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import Engine, create_engine, inspect, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.arena import judge
from app.arena.genome import RuleGenome, genome_hash
from app.arena.judge import Span
from app.arena.nightly import (
    PreviousAgent,
    compose_generation,
    consumed_lineages,
    count_prior_trials,
    cumulative_trials,
    persist_generation,
    prior_trial_hashes,
    run_nightly,
)
from app.arena.population import generate_population
from app.arena.store import CandleStore
from app.core.migrate import add_missing_columns
from app.models import ArenaGeneration, ArenaGenome, ArenaResult, ArenaVaultUse, Base
from tests.arena_support import MINI_PAIRS, RUN_DATE, factory, mini_config, synthetic_store
from tests.test_arena_judge import (
    BTC,
    agent,
    codes,
    full_inputs,
    noise_population,
    regular_agent,
    regular_returns,
)
from tests.test_arena_nightly import _fabricated

PAIRS = list(MINI_PAIRS)
DAY_MS = 86_400_000


def rules(n: int, seed: int = 3) -> list[RuleGenome]:
    pop = generate_population(seed=seed, size=n, n_structures=max(1, n // 2), pairs=PAIRS)
    return [m.genome for m in pop if isinstance(m.genome, RuleGenome)]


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


@pytest.fixture(scope="module")
def mini_store(tmp_path_factory: pytest.TempPathFactory) -> CandleStore:
    return synthetic_store(tmp_path_factory.mktemp("arena-overfit"))


# --- (c1) nombre d'essais cumule ----------------------------------------------------------------


def test_cumulative_trials_counts_distinct_genomes_once() -> None:
    assert cumulative_trials(0, set(), ["a", "b", "c"]) == 3
    # deja evalues : comptes dans prior_count, pas une seconde fois
    assert cumulative_trials(500, {"a", "b"}, ["a", "b", "c", "d"]) == 502
    assert cumulative_trials(500, set(), ["c", "c", "d"]) == 502
    assert cumulative_trials(10, {"a"}, []) == 10


def _gen(s: Session, day: str) -> ArenaGeneration:
    g = ArenaGeneration(run_date=day, status="done")
    s.add(g)
    s.flush()
    return g


def _genome(s: Session, h: str, witness: bool = False, lineage: str | None = None) -> ArenaGenome:
    g = ArenaGenome(genome_hash=h, genome_json="{}", is_witness=witness, lineage=lineage)
    s.add(g)
    s.flush()
    return g


def test_prior_trials_read_from_fine_results_of_other_generations(mem_engine: Engine) -> None:
    with factory(mem_engine)() as s:
        g1, g2, g3 = _gen(s, "2026-06-08"), _gen(s, "2026-06-09"), _gen(s, "2026-06-10")
        a, b, c, d = (_genome(s, h) for h in ("a", "b", "c", "d"))
        w = _genome(s, "w", witness=True)
        rows = [
            (g1, a, "fine"), (g1, b, "fine"), (g1, c, "fast"), (g1, w, "fine"),
            (g2, b, "fine"), (g2, c, "fine"),
            (g3, d, "fine"), (g3, a, "fine"),  # generation du jour (rejeu) : exclue
        ]  # fmt: skip
        for gen, genome, sim_pass in rows:
            s.add(ArenaResult(generation_id=gen.id, genome_id=genome.id, sim_pass=sim_pass))
        s.flush()
        # a, b, c distincts en passe fine dans les autres generations ; temoin et passe rapide
        # exclus
        assert count_prior_trials(s, g3.id) == 3
        assert prior_trial_hashes(s, ["a", "d", "c", "zz"], g3.id) == {"a", "c"}
        n = cumulative_trials(
            count_prior_trials(s, g3.id), prior_trial_hashes(s, ["a", "d"], g3.id), ["a", "d"]
        )
        assert n == 4


def test_two_nights_accumulate_trials(
    mem_engine: Engine, mini_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    f = factory(mem_engine)
    cfg = mini_config()
    first = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=cfg)
    second = run_nightly(
        RUN_DATE + timedelta(days=1), session_factory=f, store=mini_store, config=cfg
    )
    assert first["status"] == "done" and second["status"] == "done"
    with f() as s:
        gen1 = s.get(ArenaGeneration, first["generation_id"])
        gen2 = s.get(ArenaGeneration, second["generation_id"])
        assert gen1 is not None and gen2 is not None
        s1, s2 = json.loads(gen1.summary_json), json.loads(gen2.summary_json)
        assert s1["n_trials"] == gen1.fine_pass_size == s1["n_trials_generation"]
        distinct = s.execute(
            select(ArenaGenome.genome_hash)
            .join(ArenaResult, ArenaResult.genome_id == ArenaGenome.id)
            .where(ArenaResult.sim_pass == "fine", ArenaGenome.is_witness.is_(False))
            .distinct()
        ).all()
        assert s2["n_trials"] == len(distinct)
        assert s2["n_trials"] > s2["n_trials_generation"] == gen2.fine_pass_size


# --- (c2) plafond de promotions par lignee ------------------------------------------------------


def _promoted(h: str, score: float) -> judge.Verdict:
    m = judge.AgentMetrics(
        n_windows=2, n_trades=120, net_return=0.1, max_drawdown=-0.05, btc_hold_return=0.01,
        sharpe=2.0, sharpe_period=0.02, dsr=0.9, loo_sharpe=1.5, pbo=0.05, robustness=0.8,
        neighbors=6, regimes_active=3, regimes_positive=3, winning_windows=2,
        window_returns=(0.05, 0.05), regime_pnl=(), components=(),
    )  # fmt: skip
    return judge.Verdict(h, judge.VERDICT_PROMOTE, score, None,
                         (judge.Reason("score_ok", "score au-dessus du seuil"),), m,
                         judge.VaultPerf(0.02, -0.01, 10, 0.0), "pass")  # fmt: skip


def test_lineage_cap_keeps_two_best_of_seventeen_children() -> None:
    kids = [_promoted(f"kid{k:02d}", 0.5 + k / 100) for k in range(17)]
    other = _promoted("other", 0.55)
    lineages = {v.genome_hash: "parent" for v in kids}
    out = judge.apply_lineage_cap([*kids, other], lineages, max_per_lineage=2)
    promoted = [v.genome_hash for v in out if v.verdict == judge.VERDICT_PROMOTE]
    assert sorted(promoted) == ["kid15", "kid16", "other"]  # deux meilleurs scores de la lignee
    capped = [v for v in out if v.verdict == judge.VERDICT_MUTATE]
    assert len(capped) == 15
    assert all("lineage_cap" in codes(v) for v in capped)
    assert all(v.score == next(k.score for k in kids if k.genome_hash == v.genome_hash)
               for v in capped)  # fmt: skip
    # sans lignee connue, chaque agent est sa propre lignee
    assert all(v.verdict == judge.VERDICT_PROMOTE for v in judge.apply_lineage_cap(kids, {}, 2))


def test_judge_applies_lineage_cap_from_params() -> None:
    assert judge.JudgeParams().max_promotions_per_lineage == 2
    clones = [agent(f"clone{k}", regular_returns(), trades=50) for k in range(4)]
    agents = [*noise_population(), *clones]
    neighbors, vault = full_inputs(agents)
    free = judge.judge_generation(agents, BTC, n_trials=len(agents), neighbors=neighbors,
                                  vault=vault)  # fmt: skip
    assert sum(free.by_hash()[c.genome_hash].verdict == "promote" for c in clones) == 4
    capped = judge.judge_generation(
        agents, BTC, n_trials=len(agents), neighbors=neighbors, vault=vault,
        lineages={c.genome_hash: "root" for c in clones},
    )  # fmt: skip
    by = capped.by_hash()
    assert sum(by[c.genome_hash].verdict == "promote" for c in clones) == 2
    assert capped.counts()["promote"] == 2


def test_offspring_inherit_lineage_of_first_parent() -> None:
    gs = rules(12)
    a, b = gs[0], gs[1]
    previous = [
        PreviousAgent(a, genome_hash(a), "mutate", 0.4, "fam", "mutation", lineage="rootA"),
        PreviousAgent(b, genome_hash(b), "mutate", 0.35, "fam", "seed"),
    ]
    comp = compose_generation(previous, 60, seed=2, pairs=PAIRS)
    kids = [c for c in comp.candidates if c.parents]
    assert kids
    for c in kids:
        first = c.parents[0]
        expected = "rootA" if first == genome_hash(a) else first
        assert c.lineage_key == expected
        assert set(c.vault_lineages) == {
            "rootA" if h == genome_hash(a) else h for h in c.parents
        }  # fmt: skip
    seeds = [c for c in comp.candidates if c.role == "seed"]
    assert seeds and all(c.lineage_key == c.genome_hash for c in seeds)
    assert any(len(c.parents) == 2 for c in kids)  # un croisement porte les deux lignees


# --- (c3) coffre-fort a usage unique ------------------------------------------------------------


def test_vault_consumed_by_lineage_blocks_promotion() -> None:
    agents = [*noise_population(), regular_agent()]
    neighbors, vault = full_inputs(agents)
    vault.pop("regular")  # deja consomme : pas evalue
    out = judge.judge_generation(agents, BTC, n_trials=len(agents), neighbors=neighbors,
                                 vault=vault, vault_consumed={"regular"})  # fmt: skip
    v = out.by_hash()["regular"]
    assert v.verdict == judge.VERDICT_MUTATE  # peut encore muter
    assert v.vault_state == judge.VAULT_CONSUMED == "consumed"
    assert "vault_consumed" in codes(v)
    assert any("consomm" in r.text for r in v.reasons)


def test_consumed_lineages_overlap_and_other_generations(mem_engine: Engine) -> None:
    with factory(mem_engine)() as s:
        g1, g2 = _gen(s, "2026-06-08"), _gen(s, "2026-06-09")
        v1 = Span(30 * DAY_MS, 60 * DAY_MS)
        s.add(ArenaVaultUse(generation_id=g1.id, lineage="L1", vault_start_ms=v1.start_ms,
                            vault_end_ms=v1.end_ms, n_agents=3))  # fmt: skip
        s.add(ArenaVaultUse(generation_id=g2.id, lineage="L2", vault_start_ms=v1.start_ms + DAY_MS,
                            vault_end_ms=v1.end_ms + DAY_MS, n_agents=1))  # fmt: skip
        s.flush()
        tonight = Span(v1.start_ms + DAY_MS, v1.end_ms + DAY_MS)
        assert consumed_lineages(s, {"L1", "L2", "L3"}, tonight, g2.id) == {"L1"}
        fresh = Span(v1.end_ms + DAY_MS, v1.end_ms + 31 * DAY_MS)  # plus recente, disjointe
        assert consumed_lineages(s, {"L1", "L2"}, fresh, 999) == set()
        assert consumed_lineages(s, set(), tonight, 999) == set()


def test_vault_cooldown_frees_a_lineage_after_n_days(mem_engine: Engine) -> None:
    """ADR-034 : une lignee qui a passe le coffre-fort y revient apres `cooldown_days` jours,
    meme si l'ancien et le nouveau coffre-fort se recouvrent encore."""
    with factory(mem_engine)() as s:
        g1 = _gen(s, "2026-06-08")
        v1 = Span(30 * DAY_MS, 60 * DAY_MS)
        s.add(ArenaVaultUse(generation_id=g1.id, lineage="L1", vault_start_ms=v1.start_ms,
                            vault_end_ms=v1.end_ms, n_agents=3))  # fmt: skip
        s.flush()

        def shifted(days: int) -> Span:
            return Span(v1.start_ms + days * DAY_MS, v1.end_ms + days * DAY_MS)

        assert consumed_lineages(s, {"L1"}, shifted(14), 999, 15) == {"L1"}
        assert consumed_lineages(s, {"L1"}, shifted(15), 999, 15) == set()
        assert consumed_lineages(s, {"L1"}, shifted(15), 999) == {"L1"}  # regle d'ADR-032
        assert consumed_lineages(s, {"L1"}, shifted(29), 999, 30) == {"L1"}
        assert consumed_lineages(s, {"L1"}, shifted(30), 999, 30) == set()


def test_persist_records_vault_uses_and_lineage(mem_engine: Engine) -> None:
    cands, ev = _fabricated(6, {0: ("promote", 0.9), 1: ("mutate", 0.5), 2: ("kill", 0.1)})
    root = cands[1].genome_hash
    cands[0] = replace(cands[0], lineage=root, parent_lineages=(root, "other"))
    ev.vault = {cands[0].genome_hash: judge.VaultPerf(0.02, -0.01, 10, 0.0),
                cands[1].genome_hash: judge.VaultPerf(0.0, -0.01, 10, 0.0)}  # fmt: skip
    ev.vault_span = (10 * DAY_MS, 40 * DAY_MS)
    with factory(mem_engine)() as s:
        gen = ArenaGeneration(run_date="2026-06-08")
        s.add(gen)
        s.flush()
        for _ in range(2):  # rejeu : rien n'est duplique
            persist_generation(s, gen, cands, ev, mini_config())
            s.commit()
        uses = {u.lineage: u for u in s.execute(select(ArenaVaultUse)).scalars()}
        assert set(uses) == {root, "other"}
        assert uses[root].n_agents == 2 and uses["other"].n_agents == 1
        assert (uses[root].vault_start_ms, uses[root].vault_end_ms) == (10 * DAY_MS, 40 * DAY_MS)
        rows = {g.genome_hash: g for g in s.execute(select(ArenaGenome)).scalars()}
        assert rows[cands[0].genome_hash].lineage == root
        assert rows[cands[2].genome_hash].lineage == cands[2].genome_hash


def test_second_night_descendants_cannot_reuse_the_vault(
    mem_engine: Engine, mini_store: CandleStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.core.notify.publish", lambda n: None)
    f = factory(mem_engine)
    cfg = mini_config()
    first = run_nightly(RUN_DATE, session_factory=f, store=mini_store, config=cfg)
    assert first["status"] == "done"
    # toutes les lignees de la premiere nuit ont vu son coffre-fort
    with f() as s:
        gen1 = s.get(ArenaGeneration, first["generation_id"])
        assert gen1 is not None
        v0, v1 = json.loads(gen1.windows_json)["vault"]
        done = set(s.execute(select(ArenaVaultUse.lineage)).scalars())
        for g in s.execute(select(ArenaGenome).where(ArenaGenome.is_witness.is_(False))).scalars():
            lin = g.lineage or g.genome_hash
            if lin not in done:
                done.add(lin)
                s.add(ArenaVaultUse(generation_id=gen1.id, lineage=lin, vault_start_ms=v0,
                                    vault_end_ms=v1, n_agents=1))  # fmt: skip
        s.commit()
    second = run_nightly(
        RUN_DATE + timedelta(days=1), session_factory=f, store=mini_store, config=cfg
    )
    assert second["status"] == "done"
    with f() as s:
        gen2 = s.get(ArenaGeneration, second["generation_id"])
        assert gen2 is not None
        summary = json.loads(gen2.summary_json)
        kids = list(
            s.execute(
                select(ArenaGenome, ArenaResult)
                .join(ArenaResult, ArenaResult.genome_id == ArenaGenome.id)
                .where(ArenaResult.generation_id == gen2.id, ArenaGenome.parents_json != "[]")
            )
        )
        assert kids and summary["vault_consumed"] >= len(kids)
        for genome, res in kids:
            assert res.verdict != "promote"
            state = json.loads(res.vault_json).get("state")
            assert state not in ("pass", "near_miss", "fail"), state
            assert genome.lineage in done


# --- (b) regimes ----------------------------------------------------------------------------------


def test_regime_band_is_half_a_standard_deviation() -> None:
    assert judge.JudgeParams().regime_vol_mult == 0.5
    shares_half, shares_one = [], []
    for seed in range(4):
        r = np.random.default_rng(seed).normal(0.0, 0.0008, 30 * 1440)
        close = 100 * np.exp(np.cumsum(r))
        default = judge.classify_regimes(close)[2 * 1440 :]
        assert np.array_equal(default, judge.classify_regimes(close, 1440, 0.5)[2 * 1440 :])
        shares_half.append(float(np.mean(default == judge.REGIME_RANGE)))
        one = judge.classify_regimes(close, 1440, 1.0)[2 * 1440 :]
        shares_one.append(float(np.mean(one == judge.REGIME_RANGE)))
    # marche aleatoire : environ la moitie en range a 0,5 contre plus de 70 % a 1
    assert 0.3 < float(np.mean(shares_half)) < 0.65
    assert float(np.mean(shares_one)) > 0.7
    assert all(h < o for h, o in zip(shares_half, shares_one, strict=True))


# --- migration ------------------------------------------------------------------------------------


def test_lineage_column_added_to_existing_database(tmp_path: Path) -> None:
    eng = create_engine(f"sqlite+pysqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(eng)
    with eng.begin() as conn:
        conn.execute(text('ALTER TABLE "arena_genomes" DROP COLUMN "lineage"'))
        conn.execute(text('DROP TABLE "arena_vault_uses"'))
    assert "lineage" not in {c["name"] for c in inspect(eng).get_columns("arena_genomes")}
    assert "arena_genomes.lineage" in add_missing_columns(eng)
    Base.metadata.create_all(eng)  # init_db : tables manquantes puis colonnes
    insp = inspect(eng)
    assert "lineage" in {c["name"] for c in insp.get_columns("arena_genomes")}
    assert "arena_vault_uses" in insp.get_table_names()
    eng.dispose()
