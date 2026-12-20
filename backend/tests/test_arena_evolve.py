# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Evolution deterministe de l'arene : mutation, croisement, validite, graine, aucun doublon."""

from __future__ import annotations

import random
from typing import Any

import pytest

from app.arena.evolve import (
    CROSSOVER_OPS,
    MUTATION_OPS,
    ORIGIN_CROSSOVER,
    ORIGIN_MUTATION,
    breed,
    crossover,
    mutate,
)
from app.arena.genome import (
    MAX_PREDICATES,
    RuleGenome,
    canonical_json,
    genome_hash,
    iter_predicates,
    parse_genome,
    parse_rule_genome,
    witness_genome,
)
from app.arena.population import generate_population

PAIRS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "ADA/USDT"]


def pred(brick: dict[str, Any], op: str, threshold: float) -> dict[str, Any]:
    return {"type": "predicate", "brick": brick, "op": op, "threshold": threshold}


RSI = pred({"brick": "rsi", "period": 14}, "lt", 30.0)
ROC = pred({"brick": "roc", "period": 60}, "gt", 0.01)
BOLL = pred({"brick": "bollinger", "period": 20, "width": 2.0}, "lt", 0.1)


def rule(**kw: Any) -> RuleGenome:
    base: dict[str, Any] = {
        "kind": "rules",
        "pairs": ["BTC/USDT"],
        "entry": {"type": "and", "children": [RSI, ROC]},
        "exit": BOLL,
        "stop_loss": 0.02,
        "take_profit": 0.03,
        "max_hold_minutes": 240,
        "position_size": 0.25,
    }
    return parse_rule_genome(base | kw)


def n_preds(g: RuleGenome) -> int:
    return len(list(iter_predicates(g.entry))) + len(list(iter_predicates(g.exit)))


def revalidates(g: RuleGenome) -> bool:
    again = parse_genome(canonical_json(g))
    return isinstance(again, RuleGenome) and genome_hash(again) == genome_hash(g)


@pytest.mark.parametrize("op", MUTATION_OPS)
def test_each_mutation_is_valid_and_new(op: str) -> None:
    parent = rule(pairs=["BTC/USDT", "ETH/USDT", "SOL/USDT"]) if op == "remove_pair" else rule()
    made = 0
    for i in range(30):
        out = mutate(parent, random.Random(i), PAIRS, op=op)
        if out is None:
            continue
        child, applied = out
        assert applied == op
        assert isinstance(child, RuleGenome) and revalidates(child)
        assert genome_hash(child) != genome_hash(parent)
        made += 1
    assert made >= 20


def test_basket_mutations_keep_total_exposure_at_most_one() -> None:
    """ADR-038 : ajouter une paire ramene la taille par paire a 1 / n si besoin."""
    universe = [f"{b}/USDT" for b in ("BTC", "ETH", "SOL", "XRP", "ADA", "BNB", "DOGE", "LINK")]
    parent = rule(pairs=universe[:3], position_size=0.33)
    out = mutate(parent, random.Random(1), universe, op="add_pair")
    assert out is not None
    child, _ = out
    assert len(child.pairs) == 4 and child.position_size * 4 <= 1.0
    assert child.position_size == 0.25
    seven = rule(pairs=universe[:6], position_size=1 / 6 - 1e-4)
    out = mutate(seven, random.Random(2), universe, op="add_pair")
    assert out is not None and out[0].position_size * 7 <= 1.0
    full = rule(pairs=universe[:1])
    assert mutate(full, random.Random(3), universe, op="remove_pair") is None


def test_shift_keeps_structure_and_bounds() -> None:
    parent = rule()
    made = 0
    for i in range(50):
        out = mutate(parent, random.Random(i), PAIRS, op="shift")
        if out is None:  # decalage bloque par une borne : pas d'enfant identique au parent
            continue
        made += 1
        child = out[0]
        assert child.pairs == parent.pairs
        assert [p.brick.brick for p in iter_predicates(child.entry)] == ["rsi", "roc"]
        assert 0.002 <= child.stop_loss <= 0.25
        assert 0.002 <= child.take_profit <= 1.0
        assert 5 <= child.max_hold_minutes <= 10080
    assert made >= 40


def test_add_and_remove_predicate() -> None:
    parent = rule()
    added = mutate(parent, random.Random(3), PAIRS, op="add_predicate")
    assert added is not None and n_preds(added[0]) == n_preds(parent) + 1
    removed = mutate(parent, random.Random(3), PAIRS, op="remove_predicate")
    assert removed is not None and n_preds(removed[0]) == n_preds(parent) - 1
    # un seul predicat d'entree et pas de sortie : rien a retirer
    single = rule(entry=RSI, exit=None)
    assert mutate(single, random.Random(0), PAIRS, op="remove_predicate") is None
    # plafond de predicats respecte
    full = rule(
        entry={"type": "and", "children": [RSI, ROC, BOLL, {"type": "or", "children": [RSI, ROC]}]},
        exit=None,
    )
    assert len(list(iter_predicates(full.entry))) == 5
    for i in range(20):
        out = mutate(full, random.Random(i), PAIRS, op="add_predicate")
        if out is not None:
            assert len(list(iter_predicates(out[0].entry))) <= MAX_PREDICATES


def test_change_pair_stays_in_universe() -> None:
    parent = rule(pairs=["BTC/USDT", "ETH/USDT"])
    for i in range(20):
        out = mutate(parent, random.Random(i), PAIRS, op="change_pair")
        assert out is not None
        child = out[0]
        assert len(child.pairs) == 2 and set(child.pairs) <= set(PAIRS)
        assert child.pairs != parent.pairs
    # aucune autre paire disponible
    assert mutate(rule(), random.Random(0), ["BTC/USDT"], op="change_pair") is None


def test_mutation_is_deterministic() -> None:
    parent = rule()
    a = [mutate(parent, random.Random(i), PAIRS) for i in range(20)]
    b = [mutate(parent, random.Random(i), PAIRS) for i in range(20)]
    assert [None if x is None else genome_hash(x[0]) for x in a] == [
        None if x is None else genome_hash(x[0]) for x in b
    ]


@pytest.mark.parametrize("op", CROSSOVER_OPS)
def test_crossover_valid_and_mixes_parents(op: str) -> None:
    a = rule()
    b = rule(
        pairs=["ETH/USDT"],
        entry=pred({"brick": "donchian", "period": 60}, "gt", 0.9),
        exit=None,
        stop_loss=0.05,
        take_profit=0.1,
        max_hold_minutes=1440,
    )
    made = 0
    for i in range(20):
        out = crossover(a, b, random.Random(i), op=op)
        if out is None:
            continue
        child, applied = out
        assert applied == op and revalidates(child)
        assert genome_hash(child) not in {genome_hash(a), genome_hash(b)}
        assert child.pairs == a.pairs  # les paires viennent du premier parent
        if op == "exit":
            assert child.entry == a.entry
            assert (child.stop_loss, child.take_profit, child.max_hold_minutes) == (0.05, 0.1, 1440)
            assert child.exit is None
        else:
            assert child.stop_loss == a.stop_loss
            bricks = {p.brick.brick for p in iter_predicates(child.entry)}
            assert "donchian" in bricks
        made += 1
    assert made >= 10


def test_crossover_of_identical_parents_gives_nothing() -> None:
    a = rule()
    assert crossover(a, a, random.Random(0), op="exit") is None


def seeds(n: int = 12) -> list[RuleGenome]:
    out = [m.genome for m in generate_population(seed=5, size=n, n_structures=4, pairs=PAIRS)]
    return [g for g in out if isinstance(g, RuleGenome)]


def test_breed_counts_unique_and_deterministic() -> None:
    parents = seeds()
    exclude = {genome_hash(parents[0])}
    a = breed(parents, n_mutations=60, n_crossovers=30, seed=7, pairs=PAIRS, exclude=exclude)
    b = breed(parents, n_mutations=60, n_crossovers=30, seed=7, pairs=PAIRS, exclude=exclude)
    c = breed(parents, n_mutations=60, n_crossovers=30, seed=8, pairs=PAIRS, exclude=exclude)
    assert [o.genome_hash for o in a] == [o.genome_hash for o in b]
    assert [o.genome_hash for o in a] != [o.genome_hash for o in c]
    hashes = [o.genome_hash for o in a]
    assert len(hashes) == len(set(hashes)) == 90
    parent_hashes = {genome_hash(p) for p in parents}
    assert not (set(hashes) & parent_hashes)
    assert sum(o.origin == ORIGIN_MUTATION for o in a) == 60
    assert sum(o.origin == ORIGIN_CROSSOVER for o in a) == 30
    for o in a:
        assert revalidates(o.genome) and o.genome_hash == genome_hash(o.genome)
        assert set(o.parents) <= parent_hashes
        assert len(o.parents) == (1 if o.origin == ORIGIN_MUTATION else 2)
        assert set(o.genome.pairs) <= set(PAIRS)


def test_breed_single_parent_mutations_only_and_skips_witnesses() -> None:
    parent = rule()
    out = breed(
        [parent, witness_genome("btc_hold")], n_mutations=10, n_crossovers=5, seed=1, pairs=PAIRS
    )
    assert len(out) == 10
    assert all(o.origin == ORIGIN_MUTATION for o in out)
    assert breed([], n_mutations=10, n_crossovers=5, seed=1, pairs=PAIRS) == []
