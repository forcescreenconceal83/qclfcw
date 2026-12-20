# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Population de depart de l'arene : deterministe, valide, structures x parametrages, temoins."""

from __future__ import annotations

from collections import defaultdict

from app.arena.genome import (
    RuleGenome,
    WitnessGenome,
    canonical_json,
    genome_hash,
    iter_predicates,
    models_used,
    parse_genome,
)
from app.arena.population import Member, generate_population, witness_members
from app.arena.witnesses import witness_family


def _shape(g: RuleGenome) -> tuple[object, ...]:
    entry = [(p.brick.brick, p.op) for p in iter_predicates(g.entry)]
    exit_ = [(p.brick.brick, p.op) for p in iter_predicates(g.exit)]
    return (tuple(g.pairs), g.order_type, tuple(entry), tuple(exit_))


def test_population_is_deterministic() -> None:
    a = generate_population(seed=42, size=200, n_structures=20)
    b = generate_population(seed=42, size=200, n_structures=20)
    c = generate_population(seed=43, size=200, n_structures=20)
    assert [m.genome_hash for m in a] == [m.genome_hash for m in b]
    assert [m.genome_hash for m in a] != [m.genome_hash for m in c]


def test_population_size_structures_and_validity() -> None:
    pop = generate_population(seed=1, size=300, n_structures=30)
    rules = [m for m in pop if m.origin == "seed"]
    assert len(rules) == 300
    hashes = [m.genome_hash for m in pop]
    assert len(set(hashes)) == len(hashes)
    by_family: dict[str, list[Member]] = defaultdict(list)
    for m in rules:
        assert isinstance(m.genome, RuleGenome)
        assert genome_hash(parse_genome(canonical_json(m.genome))) == m.genome_hash
        assert len(m.family) <= 48 and m.label
        by_family[m.family].append(m)
    assert len(by_family) == 30
    for members in by_family.values():
        assert len(members) == 10
        shapes = {_shape(m.genome) for m in members if isinstance(m.genome, RuleGenome)}
        assert len(shapes) == 1  # meme structure, parametrages differents


def test_witnesses_appended() -> None:
    pop = generate_population(seed=1, size=20, n_structures=5)
    wit = [m for m in pop if m.is_witness]
    assert [m.family for m in wit] == [witness_family("cash"), witness_family("btc_hold")]
    assert all(m.origin == "witness" and isinstance(m.genome, WitnessGenome) for m in wit)
    assert [m.genome_hash for m in wit] == [m.genome_hash for m in witness_members()]
    no_wit = generate_population(seed=1, size=20, n_structures=5, include_witnesses=False)
    assert not any(m.is_witness for m in no_wit)


def test_pairs_subset_and_external_bricks() -> None:
    pop = generate_population(
        seed=5,
        size=200,
        n_structures=40,
        pairs=["BTC/USDT", "ETH/USDT"],
        model_ids=["kronos-mini"],
        external_bricks=("model_forecast", "sentiment"),
        include_witnesses=False,
    )
    used_models: set[str] = set()
    bricks: set[str] = set()
    for m in pop:
        assert isinstance(m.genome, RuleGenome)
        assert set(m.genome.pairs) <= {"BTC/USDT", "ETH/USDT"}
        used_models.update(models_used(m.genome))
        bricks.update(p.brick.brick for p in iter_predicates(m.genome.entry))
    assert used_models == {"kronos-mini"}
    assert "sentiment" in bricks
    assert "funding" not in bricks


def test_default_population_has_1000_agents() -> None:
    pop = generate_population(seed=0)
    assert len([m for m in pop if not m.is_witness]) == 1000
    assert len({m.family for m in pop if not m.is_witness}) == 100


def test_seed_baskets_reach_the_whole_universe() -> None:
    """ADR-038 : paniers de 1, 3, 5, 10 et 20 paires, exposition totale au plus 1."""
    from app.arena.genome import RuleGenome
    from app.arena.population import generate_population
    from app.arena.universe import arena_pairs

    members = generate_population(seed=7, size=400, pairs=arena_pairs())
    sizes = {len(m.genome.pairs) for m in members if isinstance(m.genome, RuleGenome)}
    assert {1, 3, 5, 10, 20} <= sizes
    for m in members:
        if isinstance(m.genome, RuleGenome):
            assert m.genome.position_size * len(m.genome.pairs) <= 1.0 + 1e-9
