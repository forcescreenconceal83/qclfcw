# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Population de depart de l'arene (ADR-031) : structures de regles x parametrages, temoins.

Generation deterministe a partir d'une graine. Une "structure" fixe la forme de la strategie :
paires, forme de l'arbre d'entree (predicat seul, ET, OU, ET avec un OU), briques et operateurs,
condition de sortie eventuelle, type d'ordre. Un "parametrage" tire les periodes, seuils, stop,
prise de profit, duree, taille, decalage et delai dans des grilles bornees. Les grilles
discretes favorisent le partage des series entre agents (cache par paire de la passe rapide).

Taille par defaut du module : 1 000 agents (100 structures x 10 parametrages) ; le run nocturne
passe sa propre taille (`arena.size`, 5 000 depuis le 2026-11-03, voir `arena/settings.py`),
briques techniques seulement ; les briques externes s'ajoutent quand leurs donnees existent
(`require_brick` : graines qui ecoutent forcement une source externe, lot 10.8).
Les temoins `cash` et `btc_hold` sont ajoutes avec l'origine `witness`.

Module pur : aucune entree-sortie.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.arena.bricks.specs import TECHNICAL_BRICKS, TYPICAL_THRESHOLDS
from app.arena.genome import (
    MAX_PAIRS,
    AnyGenome,
    GenomeError,
    genome_hash,
    parse_rule_genome,
    per_pair_size,
    witness_genome,
)
from app.arena.universe import arena_pairs
from app.arena.witnesses import WITNESSES, witness_family

DEFAULT_SIZE = 1000
DEFAULT_STRUCTURES = 100
ORIGIN_SEED = "seed"
ORIGIN_WITNESS = "witness"

PERIODS = (5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 360, 480, 720, 1440)
RSI_PERIODS = (3, 5, 7, 9, 14, 21, 28, 42, 60, 90)
ROC_PERIODS = (1, 3, 5, 10, 15, 30, 60, 120, 240, 480, 1440)
FAST_PERIODS = (3, 5, 8, 10, 15, 20, 30, 45, 60, 120, 240)
WIDTHS = (1.5, 2.0, 2.5, 3.0)
STOPS = (0.005, 0.01, 0.015, 0.02, 0.03, 0.05, 0.08)
TAKE_PROFITS = (0.005, 0.01, 0.015, 0.02, 0.03, 0.05, 0.1)
HOLDS = (15, 30, 60, 120, 240, 480, 1440, 2880)
SIZES = (0.1, 0.2, 0.25, 0.33)
# paniers de paires des nouvelles graines (ADR-038) : petits paniers specialises, grands paniers
# qui testent une regle sur une large part de l'univers
BASKETS = (1, 3, 5, 10, 20)
BASKET_WEIGHTS = (0.25, 0.25, 0.20, 0.15, 0.15)
# taille par paire d'un grand panier, en part de 1 / nombre de paires (exposition totale <= 1)
BASKET_SIZE_SHARES = (1.0, 0.75, 0.5)
OFFSETS_BPS = (0.0, 2.0, 5.0, 10.0, 20.0)
TTLS = (1, 3, 5, 10, 15, 30)

SHAPES = ("single", "and2", "or2", "and_or")
SHAPE_WEIGHTS = (0.3, 0.35, 0.15, 0.2)
OPS = ("gt", "lt", "cross_above", "cross_below")


@dataclass(frozen=True)
class Member:
    genome: AnyGenome
    genome_hash: str
    origin: str  # seed | witness (codes de models/arena.GENOME_ORIGINS)
    family: str  # structure "s012-rsi+roc" ou "witness:<cle>"
    label: str
    is_witness: bool = False


@dataclass(frozen=True)
class Slot:
    """Un predicat de la structure : brique, operateur et choix discrets figes."""

    brick: str
    op: str
    variant: str = ""  # ma_cross : sma | ema ; volatility : std | atr


@dataclass(frozen=True)
class Structure:
    index: int
    pairs: tuple[str, ...]
    shape: str
    entry: tuple[Slot, ...]
    exit: Slot | None
    order_type: str

    @property
    def family(self) -> str:
        names = "+".join(dict.fromkeys(s.brick for s in self.entry))
        return f"s{self.index:03d}-{names}"[:48]

    @property
    def label(self) -> str:
        entry = " ".join(f"{s.brick} {s.op}" for s in self.entry)
        sortie = f", sortie {self.exit.brick} {self.exit.op}" if self.exit else ""
        return f"{self.shape} : {entry}{sortie} ; {self.order_type} ; {', '.join(self.pairs)}"


def _slot(rng: random.Random, bricks: Sequence[str]) -> Slot:
    brick = rng.choice(list(bricks))
    variant = ""
    if brick == "ma_cross":
        variant = rng.choice(("sma", "ema"))
    elif brick == "volatility":
        variant = rng.choice(("std", "atr"))
    return Slot(brick=brick, op=rng.choice(OPS), variant=variant)


def _structure(
    index: int,
    rng: random.Random,
    pairs: Sequence[str],
    bricks: Sequence[str],
    require: str | None = None,
) -> Structure:
    n_pairs = min(len(pairs), rng.choices(BASKETS, weights=BASKET_WEIGHTS)[0], MAX_PAIRS)
    chosen = tuple(sorted(rng.sample(list(pairs), n_pairs)))
    if require is None:
        shape = rng.choices(SHAPES, weights=SHAPE_WEIGHTS)[0]
    else:  # au moins deux predicats : le jumeau sans la brique externe reste defini
        shape = rng.choices(SHAPES[1:], weights=SHAPE_WEIGHTS[1:])[0]
    n_slots = {"single": 1, "and2": 2, "or2": 2, "and_or": 3}[shape]
    entry = tuple(_slot(rng, bricks) for _ in range(n_slots))
    if require is not None:
        k = rng.randrange(n_slots)
        others = tuple(_slot(rng, TECHNICAL_BRICKS) for _ in range(n_slots))
        entry = tuple(
            Slot(brick=require, op=rng.choice(OPS)) if i == k else others[i] for i in range(n_slots)
        )
    exit_slot = _slot(rng, bricks) if rng.random() < 0.5 else None
    order_type = "limit" if rng.random() < 0.7 else "market"
    return Structure(index, chosen, shape, entry, exit_slot, order_type)


def _threshold(rng: random.Random, brick: str) -> float:
    lo, hi = TYPICAL_THRESHOLDS[brick]
    x = rng.uniform(lo, hi)
    return float(round(x)) if brick == "rsi" else float(f"{x:.3g}")


def _brick_params(rng: random.Random, slot: Slot, model_ids: Sequence[str]) -> dict[str, Any]:
    b = slot.brick
    if b == "ma_cross":
        fast = rng.choice(FAST_PERIODS)
        slow = rng.choice([p for p in PERIODS if p >= 2 * fast] or [2880])
        return {"brick": b, "fast": fast, "slow": slow, "kind": slot.variant}
    if b == "rsi":
        return {"brick": b, "period": rng.choice(RSI_PERIODS)}
    if b == "roc":
        return {"brick": b, "period": rng.choice(ROC_PERIODS)}
    if b == "bollinger":
        return {"brick": b, "period": rng.choice(PERIODS), "width": rng.choice(WIDTHS)}
    if b == "volatility":
        return {"brick": b, "period": rng.choice(PERIODS), "method": slot.variant}
    if b in ("donchian", "vwap"):
        return {"brick": b, "period": rng.choice(PERIODS)}
    if b == "model_forecast":
        return {"brick": b, "model_id": rng.choice(list(model_ids))}
    return {"brick": b}  # sentiment, funding


def _predicate(rng: random.Random, slot: Slot, model_ids: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "predicate",
        "brick": _brick_params(rng, slot, model_ids),
        "op": slot.op,
        "threshold": _threshold(rng, slot.brick),
    }


def _entry(rng: random.Random, s: Structure, model_ids: Sequence[str]) -> dict[str, Any]:
    preds = [_predicate(rng, slot, model_ids) for slot in s.entry]
    if s.shape == "single":
        return preds[0]
    if s.shape == "and2":
        return {"type": "and", "children": preds}
    if s.shape == "or2":
        return {"type": "or", "children": preds}
    return {"type": "and", "children": [preds[0], {"type": "or", "children": preds[1:]}]}


def _params(rng: random.Random, s: Structure, model_ids: Sequence[str]) -> dict[str, Any]:
    sizes = [x for x in SIZES if x * len(s.pairs) <= 1.0] or [
        per_pair_size(len(s.pairs), f) for f in BASKET_SIZE_SHARES
    ]
    return {
        "kind": "rules",
        "pairs": list(s.pairs),
        "entry": _entry(rng, s, model_ids),
        "exit": _predicate(rng, s.exit, model_ids) if s.exit else None,
        "stop_loss": rng.choice(STOPS),
        "take_profit": rng.choice(TAKE_PROFITS),
        "max_hold_minutes": rng.choice(HOLDS),
        "position_size": rng.choice(sizes),
        "order_type": s.order_type,
        "limit_offset_bps": rng.choice(OFFSETS_BPS),
        "limit_ttl_minutes": rng.choice(TTLS),
    }


def witness_members() -> list[Member]:
    out: list[Member] = []
    for key, label in WITNESSES:
        g = witness_genome(key)
        out.append(Member(g, genome_hash(g), ORIGIN_WITNESS, witness_family(key), label, True))
    return out


def generate_population(
    seed: int = 0,
    size: int = DEFAULT_SIZE,
    n_structures: int = DEFAULT_STRUCTURES,
    pairs: Sequence[str] | None = None,
    model_ids: Sequence[str] = (),
    external_bricks: Sequence[str] = (),
    include_witnesses: bool = True,
    require_brick: str | None = None,
) -> list[Member]:
    """`size` agents repartis sur `n_structures` structures (graine fixe), puis les temoins.

    `external_bricks` (model_forecast, sentiment, funding) n'entrent dans le vocabulaire que si
    demandes ; model_forecast exige au moins un `model_ids`. `require_brick` : chaque structure
    a au moins deux predicats d'entree, dont un sur cette brique (graines a briques externes du
    run nocturne, lot 10.8), les autres etant techniques.
    """
    universe = list(pairs) if pairs is not None else arena_pairs()
    bricks = list(TECHNICAL_BRICKS)
    for b in external_bricks:
        if b == "model_forecast" and not model_ids:
            continue
        bricks.append(b)
    if require_brick == "model_forecast" and not model_ids:
        return witness_members() if include_witnesses else []
    n_structures = max(1, min(n_structures, size)) if size > 0 else 0
    tag = f":{require_brick}" if require_brick else ""
    srng = random.Random(f"arena-structures:{seed}{tag}")
    structures = [_structure(i, srng, universe, bricks, require_brick) for i in range(n_structures)]

    members: list[Member] = []
    seen: set[str] = set()
    for s in structures:
        quota = size // n_structures + (1 if s.index < size % n_structures else 0)
        prng = random.Random(f"arena-params:{seed}:{s.index}")
        made = attempts = 0
        while made < quota and attempts < 50 * quota:
            attempts += 1
            try:
                g = parse_rule_genome(_params(prng, s, model_ids))
            except GenomeError:
                continue
            h = genome_hash(g)
            if h in seen:
                continue
            seen.add(h)
            members.append(Member(g, h, ORIGIN_SEED, s.family, s.label))
            made += 1
    if include_witnesses:
        members.extend(witness_members())
    return members
