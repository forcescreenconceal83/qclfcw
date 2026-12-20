# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Evolution deterministe de l'arene (ADR-031, repli sans LLM de l'AI-Engine).

Mutation d'un genome "rules" (un operateur par appel) :
- `shift` : decalage borne de 1 a 3 parametres numeriques (seuils, periodes, stop, prise de
  profit, duree, taille, decalage et delai des ordres limite), d'un a trois pas de
  `genome.neighbors`, ramene dans les bornes du schema ;
- `add_predicate` : ajout d'un predicat tire dans le vocabulaire (entree, ou sortie une fois
  sur quatre), dans la limite de `MAX_PREDICATES` et de `MAX_CHILDREN` ;
- `remove_predicate` : retrait d'un predicat (un noeud ET / OU reste avec un enfant devient cet
  enfant ; la sortie disparait si son dernier predicat est retire) ;
- `change_pair` : remplacement d'une paire par une autre paire disponible ;
- `add_pair` / `remove_pair` (ADR-038) : une paire de plus ou de moins dans le panier ; la taille
  par paire est ramenee a 1 / nombre de paires si l'exposition totale depasserait 1.

Croisement de deux genomes valides (les paires, la taille et le type d'ordre viennent du premier
parent) :
- `entry` : un sous-arbre de l'entree du premier parent est remplace par un sous-arbre de
  l'entree du second ;
- `exit` : condition de sortie, stop, prise de profit et duree maximale du second parent.

Tout resultat repasse par le schema du genome (`validate_genome`) : un enfant invalide est
ecarte. Un enfant identique a un parent, deja produit ou exclu (hachage) est ecarte aussi. Le
hasard vient d'un `random.Random` fourni, ou de la graine de `breed` : memes entrees, memes
enfants.

Module pur : aucune entree-sortie.
"""

from __future__ import annotations

import json
import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from app.arena.bricks.specs import TECHNICAL_BRICKS
from app.arena.genome import (
    MAX_CHILDREN,
    MAX_PAIRS,
    MAX_PREDICATES,
    AnyGenome,
    RuleGenome,
    _brick_at,
    _leaves,
    _moved,
    _set,
    _step,
    genome_hash,
    iter_predicates,
    per_pair_size,
    validate_genome,
)
from app.arena.population import _predicate, _slot

ORIGIN_MUTATION = "mutation"
ORIGIN_CROSSOVER = "crossover"
MUTATION_OPS = (
    "shift",
    "add_predicate",
    "remove_predicate",
    "change_pair",
    "add_pair",
    "remove_pair",
)
MUTATION_WEIGHTS = (0.50, 0.12, 0.12, 0.10, 0.08, 0.08)
CROSSOVER_OPS = ("entry", "exit")

Path = tuple[str | int, ...]


@dataclass(frozen=True)
class Offspring:
    genome: RuleGenome
    genome_hash: str
    origin: str  # mutation | crossover
    parents: tuple[str, ...]  # hachages des parents
    operator: str


def _copy(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = json.loads(json.dumps(data))
    return out


def _valid(data: dict[str, Any]) -> RuleGenome | None:
    genome, _ = validate_genome(data)
    return genome if isinstance(genome, RuleGenome) else None


def _get(data: Any, path: Path) -> Any:
    node = data
    for key in path:
        node = node[key]
    return node


def _put(data: dict[str, Any], path: Path, value: Any) -> None:
    if not path:
        raise ValueError("chemin vide")
    parent = _get(data, path[:-1])
    parent[path[-1]] = value


def _subtrees(node: dict[str, Any], path: Path) -> list[Path]:
    """Chemins de tous les noeuds d'un arbre de conditions (racine comprise)."""
    out = [path]
    if node.get("type") in ("and", "or"):
        for i, child in enumerate(node["children"]):
            out.extend(_subtrees(child, (*path, "children", i)))
    return out


def _predicate_paths(node: dict[str, Any]) -> list[Path]:
    """Chemins des predicats, relatifs a la racine de l'arbre."""
    return [p for p in _subtrees(node, ()) if _get(node, p)["type"] == "predicate"]


# --- mutation -----------------------------------------------------------------------------------


def _shift(genome: RuleGenome, rng: random.Random) -> dict[str, Any] | None:
    data = genome.model_dump(mode="json")
    leaves = list(_leaves(genome))
    if not leaves:
        return None
    n_moves = min(len(leaves), rng.choice((1, 1, 2, 3)))
    for path, value, lo, hi, is_int in rng.sample(leaves, n_moves):
        step = _step(path, value, lo, hi, is_int, _brick_at(data, path))
        sign = rng.choice((-1, 1))
        _set(data, path, _moved(value, step * rng.choice((1, 2, 3)), sign, lo, hi, is_int))
    return data


def _add_predicate(
    genome: RuleGenome, rng: random.Random, bricks: Sequence[str]
) -> dict[str, Any] | None:
    data = genome.model_dump(mode="json")
    target = "exit" if rng.random() < 0.25 else "entry"
    cond = genome.exit if target == "exit" else genome.entry
    if len(list(iter_predicates(cond))) >= MAX_PREDICATES:
        return None
    new = _predicate(rng, _slot(rng, bricks), ())
    node = data[target]
    if node is None:
        data[target] = new
    elif node["type"] == "predicate":
        data[target] = {"type": rng.choice(("and", "and", "or")), "children": [node, new]}
    elif len(node["children"]) < MAX_CHILDREN:
        node["children"].append(new)
    else:
        data[target] = {"type": "and", "children": [node, new]}
    return data


def _remove_predicate(genome: RuleGenome, rng: random.Random) -> dict[str, Any] | None:
    data = genome.model_dump(mode="json")
    options: list[tuple[str, Path]] = []
    if len(list(iter_predicates(genome.entry))) >= 2:
        options += [("entry", p) for p in _predicate_paths(data["entry"])]
    if genome.exit is not None:
        options += [("exit", p) for p in _predicate_paths(data["exit"])]
    if not options:
        return None
    target, path = rng.choice(options)
    if not path:  # la sortie n'a qu'un predicat : elle disparait
        data[target] = None
        return data
    root = data[target]
    parent_path = path[:-2]
    parent = _get(root, parent_path)
    del parent["children"][int(path[-1])]
    if len(parent["children"]) == 1:
        only = parent["children"][0]
        if parent_path:
            _put(root, parent_path, only)
        else:
            data[target] = only
    return data


def _change_pair(
    genome: RuleGenome, rng: random.Random, pairs: Sequence[str]
) -> dict[str, Any] | None:
    others = [p for p in pairs if p not in genome.pairs]
    if not others:
        return None
    data = genome.model_dump(mode="json")
    i = rng.randrange(len(genome.pairs))
    data["pairs"][i] = rng.choice(others)
    return data


def _resize_basket(
    genome: RuleGenome, rng: random.Random, pairs: Sequence[str], grow: bool
) -> dict[str, Any] | None:
    data = genome.model_dump(mode="json")
    if grow:
        others = [p for p in pairs if p not in genome.pairs]
        if not others or len(genome.pairs) >= MAX_PAIRS:
            return None
        data["pairs"] = sorted([*genome.pairs, rng.choice(others)])
    else:
        if len(genome.pairs) <= 1:
            return None
        drop = rng.randrange(len(genome.pairs))
        data["pairs"] = [p for i, p in enumerate(genome.pairs) if i != drop]
    n = len(data["pairs"])
    if data["position_size"] * n > 1.0:
        data["position_size"] = per_pair_size(n)
    return data


def mutate(
    genome: RuleGenome,
    rng: random.Random,
    pairs: Sequence[str],
    op: str | None = None,
    bricks: Sequence[str] = TECHNICAL_BRICKS,
) -> tuple[RuleGenome, str] | None:
    """Un genome mute valide et different du parent, avec l'operateur applique ; None si
    l'operateur ne s'applique pas ou donne un genome invalide ou identique."""
    chosen = op or rng.choices(MUTATION_OPS, weights=MUTATION_WEIGHTS)[0]
    if chosen == "shift":
        data = _shift(genome, rng)
    elif chosen == "add_predicate":
        data = _add_predicate(genome, rng, bricks)
    elif chosen == "remove_predicate":
        data = _remove_predicate(genome, rng)
    elif chosen == "change_pair":
        data = _change_pair(genome, rng, pairs)
    elif chosen == "add_pair":
        data = _resize_basket(genome, rng, pairs, grow=True)
    elif chosen == "remove_pair":
        data = _resize_basket(genome, rng, pairs, grow=False)
    else:
        raise ValueError(f"operateur de mutation inconnu : {chosen}")
    if data is None:
        return None
    child = _valid(data)
    if child is None or genome_hash(child) == genome_hash(genome):
        return None
    return child, chosen


# --- croisement ---------------------------------------------------------------------------------


def crossover(
    a: RuleGenome, b: RuleGenome, rng: random.Random, op: str | None = None
) -> tuple[RuleGenome, str] | None:
    """Enfant valide de a et b, different des deux parents ; None sinon."""
    chosen = op or rng.choice(CROSSOVER_OPS)
    data = a.model_dump(mode="json")
    other = b.model_dump(mode="json")
    if chosen == "entry":
        dst = rng.choice(_subtrees(data["entry"], ()))
        src = rng.choice(_subtrees(other["entry"], ()))
        piece = _copy(_get(other["entry"], src))
        if dst:
            _put(data["entry"], dst, piece)
        else:
            data["entry"] = piece
    elif chosen == "exit":
        for key in ("exit", "stop_loss", "take_profit", "max_hold_minutes"):
            data[key] = other[key]
    else:
        raise ValueError(f"operateur de croisement inconnu : {chosen}")
    child = _valid(data)
    if child is None:
        return None
    h = genome_hash(child)
    if h in (genome_hash(a), genome_hash(b)):
        return None
    return child, chosen


# --- generation de descendants ------------------------------------------------------------------


def breed(
    parents: Sequence[AnyGenome],
    n_mutations: int,
    n_crossovers: int,
    seed: int | str,
    pairs: Sequence[str],
    exclude: Collection[str] = (),
    bricks: Sequence[str] = TECHNICAL_BRICKS,
) -> list[Offspring]:
    """Descendants uniques des parents (temoins ignores), dans un ordre deterministe :
    mutations (parents pris a tour de role), puis croisements (couples tires au hasard, deux
    parents distincts au moins). Les hachages des parents et `exclude` ne sont jamais produits.
    Le nombre demande peut ne pas etre atteint si l'espace est trop petit (essais bornes)."""
    rules = [g for g in parents if isinstance(g, RuleGenome)]
    hashes = [genome_hash(g) for g in rules]
    seen: set[str] = set(hashes) | set(exclude)
    out: list[Offspring] = []
    if not rules:
        return out
    rng = random.Random(f"arena-evolve:{seed}")

    made = attempts = 0
    while made < n_mutations and attempts < 20 * max(1, n_mutations):
        k = attempts % len(rules)
        attempts += 1
        res = mutate(rules[k], rng, pairs, bricks=bricks)
        if res is None:
            continue
        child, op = res
        h = genome_hash(child)
        if h in seen:
            continue
        seen.add(h)
        out.append(Offspring(child, h, ORIGIN_MUTATION, (hashes[k],), op))
        made += 1

    distinct = len(set(hashes))
    made = attempts = 0
    while distinct >= 2 and made < n_crossovers and attempts < 20 * max(1, n_crossovers):
        attempts += 1
        i, j = rng.sample(range(len(rules)), 2)
        if hashes[i] == hashes[j]:
            continue
        res = crossover(rules[i], rules[j], rng)
        if res is None:
            continue
        child, op = res
        h = genome_hash(child)
        if h in seen:
            continue
        seen.add(h)
        out.append(Offspring(child, h, ORIGIN_CROSSOVER, (hashes[i], hashes[j]), op))
        made += 1
    return out
