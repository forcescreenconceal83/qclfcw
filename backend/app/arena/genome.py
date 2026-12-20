# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Genome d'un agent de l'arene (ADR-031, P5, d'apres DARWIN) : graphe JSON a vocabulaire fixe.

Un genome "rules" decrit une strategie sans code :
- `pairs` : 1 a 20 paires de l'univers (ADR-038 ; 3 au plus avant) ;
- `entry` : condition d'entree, arbre ET / OU de predicats sur des briques (`bricks/specs.py`) ;
- `exit` : condition de sortie facultative, plus stop, prise de profit et duree maximale ;
- `position_size` : fraction de l'equity engagee par paire a l'entree ;
- `order_type` : limite post-only (defaut, maker 0 %) ou marche (taker 0,09 %) ;
- `limit_offset_bps` et `limit_ttl_minutes` : decalage du prix limite et delai d'annulation.

Un genome "witness" designe un temoin (`cash`, `btc_hold`). Le LLM de l'AI-Engine (lot 10.9)
recoit `genome_json_schema()` et compose des genomes "rules" ; il n'ecrit jamais de code et tout
genome passe par `validate_genome`, qui rejette avec un motif lisible.

Module pur : aucune entree-sortie.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Iterator, Mapping
from typing import Annotated, Any, Literal

import annotated_types
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import ErrorDetails

from app.arena.bricks.specs import (
    THRESHOLD_BOUNDS,
    TYPICAL_THRESHOLDS,
    AnyBrick,
    BrickSpec,
    ModelForecast,
    brick_key,
)
from app.arena.universe import arena_pairs

SCHEMA_VERSION = 1
MAX_PAIRS = 20  # tout l'univers (ADR-038)


def per_pair_size(n_pairs: int, share: float = 1.0) -> float:
    """Taille par paire pour engager `share` de l'equity sur `n_pairs` paires, arrondie par
    defaut a 1e-4 pour que taille x paires reste <= 1, et au moins 0,01 (borne du schema)."""
    return max(0.01, math.floor(share / n_pairs * 10_000) / 10_000)


MAX_DEPTH = 3  # un predicat seul a une profondeur de 1
MAX_CHILDREN = 4
MAX_PREDICATES = 6
WITNESS_KEYS = ("cash", "btc_hold")

Op = Literal["gt", "lt", "cross_above", "cross_below"]


class GenomeError(ValueError):
    """Genome invalide ; `reasons` liste les motifs lisibles (chemin : probleme)."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__("; ".join(reasons))


class _Node(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Predicate(_Node):
    """Compare la serie d'une brique a un seuil, a la cloture de chaque bougie."""

    type: Literal["predicate"] = "predicate"
    brick: BrickSpec
    op: Op = Field(
        description="gt : au-dessus ; lt : en dessous ; cross_above / cross_below : croisement "
        "du seuil a cette bougie"
    )
    threshold: float = Field(description="seuil, dans la plage propre a la brique")

    @field_validator("threshold")
    @classmethod
    def _round(cls, v: float) -> float:
        return round(v, 8)

    @model_validator(mode="after")
    def _threshold_in_range(self) -> Predicate:
        lo, hi = THRESHOLD_BOUNDS[self.brick.brick]
        if not lo <= self.threshold <= hi:
            raise ValueError(
                f"seuil {self.threshold:g} hors de la plage [{lo:g}, {hi:g}] "
                f"de la brique {self.brick.brick}"
            )
        return self


class AndNode(_Node):
    """Vrai si tous les enfants sont vrais."""

    type: Literal["and"] = "and"
    children: Annotated[list[Condition], Field(min_length=2, max_length=MAX_CHILDREN)]


class OrNode(_Node):
    """Vrai si au moins un enfant est vrai."""

    type: Literal["or"] = "or"
    children: Annotated[list[Condition], Field(min_length=2, max_length=MAX_CHILDREN)]


Condition = Annotated[Predicate | AndNode | OrNode, Field(discriminator="type")]
AndNode.model_rebuild()
OrNode.model_rebuild()


class RuleGenome(_Node):
    """Strategie a regles composee de briques. Toutes les bornes sont strictes."""

    kind: Literal["rules"] = "rules"
    version: Literal[1] = 1
    pairs: Annotated[list[str], Field(min_length=1, max_length=MAX_PAIRS)] = Field(
        description="paires tradees, sous-ensemble de l'univers de l'arene (1 a 20)"
    )
    entry: Condition = Field(description="condition d'entree evaluee a la cloture de la bougie")
    exit: Condition | None = Field(
        default=None, description="condition de sortie facultative (en plus des stops)"
    )
    stop_loss: Annotated[float, Field(ge=0.002, le=0.25)] = Field(
        description="stop sous le prix d'entree, en fraction (0.02 = -2 %), execute au marche"
    )
    take_profit: Annotated[float, Field(ge=0.002, le=1.0)] = Field(
        description="prise de profit au-dessus du prix d'entree, en fraction"
    )
    max_hold_minutes: Annotated[int, Field(ge=5, le=10080)] = Field(
        description="duree maximale de detention, sortie forcee au marche"
    )
    position_size: Annotated[float, Field(ge=0.01, le=1.0)] = Field(
        description="fraction de l'equity engagee par paire a l'entree ; taille x paires <= 1"
    )
    order_type: Literal["limit", "market"] = Field(
        default="limit", description="limit : post-only maker 0 % ; market : taker 0,09 %"
    )
    limit_offset_bps: Annotated[float, Field(ge=0.0, le=200.0)] = Field(
        default=0.0,
        description="decalage du prix limite en points de base (achat sous le close, vente "
        "au-dessus)",
    )
    limit_ttl_minutes: Annotated[int, Field(ge=1, le=240)] = Field(
        default=5, description="delai avant annulation d'un ordre limite non execute"
    )

    @field_validator("stop_loss", "take_profit", "position_size")
    @classmethod
    def _round_fractions(cls, v: float) -> float:
        return round(v, 6)

    @field_validator("limit_offset_bps")
    @classmethod
    def _round_bps(cls, v: float) -> float:
        return round(v, 2)

    @field_validator("pairs")
    @classmethod
    def _pairs_in_universe(cls, v: list[str]) -> list[str]:
        universe = set(arena_pairs())
        unknown = [p for p in v if p not in universe]
        if unknown:
            raise ValueError(f"paire(s) hors de l'univers de l'arene : {', '.join(unknown)}")
        if len(set(v)) != len(v):
            raise ValueError("paire en double")
        return sorted(v)

    @model_validator(mode="after")
    def _structure(self) -> RuleGenome:
        problems: list[str] = []
        for name, cond in (("entry", self.entry), ("exit", self.exit)):
            if cond is None:
                continue
            if depth(cond) > MAX_DEPTH:
                problems.append(f"{name} : profondeur {depth(cond)} > {MAX_DEPTH}")
            n = len(list(iter_predicates(cond)))
            if n > MAX_PREDICATES:
                problems.append(f"{name} : {n} predicats > {MAX_PREDICATES}")
        if self.position_size * len(self.pairs) > 1.0 + 1e-9:
            problems.append(
                f"position_size x nombre de paires = {self.position_size * len(self.pairs):g} > 1"
            )
        if problems:
            raise ValueError(" ; ".join(problems))
        return self


class WitnessGenome(_Node):
    """Temoin : `cash` (ne rien faire) ou `btc_hold` (acheter et garder du BTC)."""

    kind: Literal["witness"] = "witness"
    version: Literal[1] = 1
    witness: Literal["cash", "btc_hold"]


Genome = Annotated[RuleGenome | WitnessGenome, Field(discriminator="kind")]
AnyGenome = RuleGenome | WitnessGenome
GENOME_ADAPTER: TypeAdapter[AnyGenome] = TypeAdapter(Genome)


# --- arbre ----------------------------------------------------------------------------------


def depth(cond: Predicate | AndNode | OrNode) -> int:
    if isinstance(cond, Predicate):
        return 1
    return 1 + max(depth(c) for c in cond.children)


def iter_predicates(cond: Predicate | AndNode | OrNode | None) -> Iterator[Predicate]:
    """Predicats de l'arbre, en profondeur d'abord, dans l'ordre du JSON."""
    if cond is None:
        return
    if isinstance(cond, Predicate):
        yield cond
        return
    for child in cond.children:
        yield from iter_predicates(child)


def bricks_of(genome: AnyGenome) -> list[AnyBrick]:
    if isinstance(genome, WitnessGenome):
        return []
    preds = [*iter_predicates(genome.entry), *iter_predicates(genome.exit)]
    return [p.brick for p in preds]


def brick_keys(genome: AnyGenome) -> list[str]:
    return sorted({brick_key(b) for b in bricks_of(genome)})


def models_used(genome: AnyGenome) -> list[str]:
    """Modeles du zoo ecoutes (pour arena_genomes.models_json et la preuve d'apport)."""
    return sorted({b.model_id for b in bricks_of(genome) if isinstance(b, ModelForecast)})


# --- validation, serialisation, hachage ---------------------------------------------------------

_MESSAGES: dict[str, str] = {
    "missing": "champ obligatoire manquant",
    "extra_forbidden": "champ inconnu",
    "union_tag_not_found": "discriminant manquant",
    "string_pattern_mismatch": "format invalide",
    "int_parsing": "entier attendu",
    "int_from_float": "entier attendu",
    "float_parsing": "nombre attendu",
    "json_invalid": "JSON invalide",
    "list_type": "liste attendue",
    "model_type": "objet attendu",
}


def _reason(err: ErrorDetails) -> str:
    loc = ".".join(str(x) for x in err["loc"]) or "genome"
    ctx: dict[str, Any] = dict(err.get("ctx") or {})
    t = err["type"]
    if t == "greater_than_equal":
        msg = f"doit etre >= {ctx.get('ge')}"
    elif t == "less_than_equal":
        msg = f"doit etre <= {ctx.get('le')}"
    elif t == "too_short":
        msg = f"au moins {ctx.get('min_length')} element(s)"
    elif t == "too_long":
        msg = f"au plus {ctx.get('max_length')} element(s)"
    elif t == "literal_error":
        msg = f"valeur non admise, attendu {ctx.get('expected')}"
    elif t == "union_tag_invalid":
        msg = f"valeur inconnue {ctx.get('tag')!r}, attendu {ctx.get('expected_tags')}"
    elif t == "value_error":
        msg = str(err["msg"]).removeprefix("Value error, ")
    else:
        msg = _MESSAGES.get(t, str(err["msg"]))
    return f"{loc} : {msg}"


def validate_genome(
    data: Mapping[str, Any] | str | bytes,
) -> tuple[AnyGenome | None, list[str]]:
    """(genome, []) si valide, sinon (None, motifs lisibles)."""
    try:
        if isinstance(data, str | bytes):
            return GENOME_ADAPTER.validate_json(data), []
        return GENOME_ADAPTER.validate_python(dict(data)), []
    except ValidationError as exc:
        return None, [_reason(e) for e in exc.errors()]


def parse_genome(data: Mapping[str, Any] | str | bytes) -> AnyGenome:
    genome, reasons = validate_genome(data)
    if genome is None:
        raise GenomeError(reasons)
    return genome


def parse_rule_genome(data: Mapping[str, Any] | str | bytes) -> RuleGenome:
    """Comme parse_genome, mais refuse les temoins (chemin des genomes proposes)."""
    genome = parse_genome(data)
    if not isinstance(genome, RuleGenome):
        raise GenomeError(["kind : un genome propose doit etre de type rules"])
    return genome


def canonical_json(genome: AnyGenome) -> str:
    """JSON canonique : cles triees, sans espaces, valeurs par defaut explicites."""
    return json.dumps(
        genome.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )


def genome_hash(genome: AnyGenome) -> str:
    return hashlib.sha256(canonical_json(genome).encode()).hexdigest()


def genome_json_schema() -> dict[str, Any]:
    """JSON Schema des genomes "rules", donne au LLM de l'AI-Engine (lot 10.9)."""
    return RuleGenome.model_json_schema()


def witness_genome(key: str) -> WitnessGenome:
    genome = parse_genome({"kind": "witness", "witness": key})
    assert isinstance(genome, WitnessGenome)
    return genome


# --- voisins (test de robustesse) ---------------------------------------------------------------

FieldPath = tuple[str | int, ...]


def _field_bounds(model: BaseModel, name: str) -> tuple[float | None, float | None]:
    lo: float | None = None
    hi: float | None = None
    for m in type(model).model_fields[name].metadata:
        if isinstance(m, annotated_types.Ge):
            lo = float(m.ge)  # type: ignore[arg-type]
        elif isinstance(m, annotated_types.Le):
            hi = float(m.le)  # type: ignore[arg-type]
    return lo, hi


def _leaves(
    model: BaseModel, path: FieldPath = ()
) -> Iterator[tuple[FieldPath, float, float, float, bool]]:
    """Parametres numeriques bornes : (chemin, valeur, borne basse, borne haute, entier)."""
    for name in type(model).model_fields:
        value = getattr(model, name)
        here = (*path, name)
        if isinstance(value, BaseModel):
            yield from _leaves(value, here)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, BaseModel):
                    yield from _leaves(item, (*here, i))
        elif isinstance(value, bool) or not isinstance(value, int | float):
            continue
        else:
            if isinstance(model, Predicate) and name == "threshold":
                lo, hi = THRESHOLD_BOUNDS[model.brick.brick]
            else:
                blo, bhi = _field_bounds(model, name)
                if blo is None or bhi is None:
                    continue
                lo, hi = blo, bhi
            yield here, float(value), lo, hi, isinstance(value, int)


def _step(
    model_path: FieldPath, value: float, lo: float, hi: float, is_int: bool, brick: str
) -> float:
    if is_int:
        return float(max(1, round(0.1 * abs(value))))
    if model_path[-1] == "threshold":
        tlo, thi = TYPICAL_THRESHOLDS[brick]
        return 0.05 * (thi - tlo)
    return max(0.1 * abs(value), 0.01 * (hi - lo))


def _brick_at(data: dict[str, Any], path: FieldPath) -> str:
    node: Any = data
    for key in path[:-1]:
        node = node[key]
    if isinstance(node, dict) and isinstance(node.get("brick"), dict):
        return str(node["brick"]["brick"])
    return ""


def _set(data: dict[str, Any], path: FieldPath, value: float) -> None:
    node: Any = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value


def _moved(value: float, step: float, sign: int, lo: float, hi: float, is_int: bool) -> float:
    new = min(hi, max(lo, value + sign * step))
    return float(round(new)) if is_int else new


def neighbors(genome: AnyGenome, k: int, seed: int = 0) -> list[RuleGenome]:
    """Jusqu'a k genomes voisins valides et distincts (petits decalages des parametres numeriques,
    meme structure), deterministes pour un genome et une graine. D'abord les decalages d'un seul
    parametre d'un pas, puis des decalages combines si k est plus grand."""
    if isinstance(genome, WitnessGenome) or k <= 0:
        return []
    base = genome.model_dump(mode="json")
    own = genome_hash(genome)
    leaves = list(_leaves(genome))
    steps = [_step(p, v, lo, hi, isi, _brick_at(base, p)) for p, v, lo, hi, isi in leaves]
    rng = random.Random(int(own[:12], 16) ^ seed)

    seen: set[str] = {own}
    singles: list[RuleGenome] = []

    def _try(data: dict[str, Any], out: list[RuleGenome]) -> None:
        candidate, _ = validate_genome(data)
        if not isinstance(candidate, RuleGenome):
            return
        h = genome_hash(candidate)
        if h in seen:
            return
        seen.add(h)
        out.append(candidate)

    for (path, value, lo, hi, is_int), step in zip(leaves, steps, strict=True):
        for sign in (-1, 1):
            data = json.loads(json.dumps(base))
            _set(data, path, _moved(value, step, sign, lo, hi, is_int))
            _try(data, singles)
    if k <= len(singles):
        keep = sorted(rng.sample(range(len(singles)), k))
        return [singles[i] for i in keep]

    combos: list[RuleGenome] = []
    attempts = 0
    while len(singles) + len(combos) < k and attempts < 30 * k:
        attempts += 1
        data = json.loads(json.dumps(base))
        moved = 0
        for (path, value, lo, hi, is_int), step in zip(leaves, steps, strict=True):
            if rng.random() < 0.3:
                sign = rng.choice((-1, 1))
                _set(data, path, _moved(value, step * rng.choice((1, 2)), sign, lo, hi, is_int))
                moved += 1
        if moved:
            _try(data, combos)
    return singles + combos
