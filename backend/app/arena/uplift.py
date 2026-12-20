# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Preuve d'apport des modeles du zoo (ADR-031, P2 ; lot 10.8).

Contrefactuel : pour chaque genome juge en passe fine qui ecoute un modele m (brique
`model_forecast:m`, ou `sentiment` pour CryptoBERT), un jumeau identique dont les predicats sur
m sont retires de l'entree et de la sortie (`strip_model` : un noeud ET / OU reste avec un enfant
devient cet enfant ; la sortie disparait si elle n'avait que ce predicat). Le jumeau est simule
sur les memes fenetres de test, puis originaux et jumeaux sont juges ensemble (score du premier
passage du juge, sans voisins ni coffre-fort, meme nombre d'essais que la generation). Un genome
dont l'entree n'est faite que de predicats sur m n'a pas de jumeau (compte `no_twin`) : les
graines a briques externes ont donc au moins deux predicats d'entree.

Apport d'un modele dans une generation : moyennes, sur ses genomes, de score(original) -
score(jumeau) et de rendement net(original) - rendement net(jumeau) sur les fenetres de test
chainees. Il est positif si l'ecart de score est strictement positif, ou nul avec un ecart de
rendement strictement positif.

Regle de retrait (ADR-033, `non_positive_days`) : un modele actif sans aucun tour positif sur
`retire_after` (3) jours mesures consecutifs passe au statut `retired` (consultable, plus propose,
plus utilise par les nouveaux genomes). Les tours d'une meme nuit comptent pour un jour ; un jour
sans genome mesure pour ce modele ne compte pas.

Stockage : `arena_models.contribution_json` (format dans `update_contribution`).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.arena.bricks.specs import ModelForecast, Sentiment
from app.arena.genome import (
    AndNode,
    AnyGenome,
    OrNode,
    Predicate,
    RuleGenome,
    iter_predicates,
    validate_genome,
)

SENTIMENT_MODEL = "cryptobert"
RETIRE_AFTER = 3
HISTORY_KEEP = 10

Cond = Predicate | AndNode | OrNode


def predicate_uses(pred: Predicate, model: str) -> bool:
    b = pred.brick
    if isinstance(b, ModelForecast):
        return b.model_id == model
    return isinstance(b, Sentiment) and model == SENTIMENT_MODEL


def listens_to(genome: AnyGenome, model: str) -> bool:
    if not isinstance(genome, RuleGenome):
        return False
    preds = [*iter_predicates(genome.entry), *iter_predicates(genome.exit)]
    return any(predicate_uses(p, model) for p in preds)


def _strip(cond: Cond | None, model: str) -> dict[str, Any] | None:
    if cond is None:
        return None
    if isinstance(cond, Predicate):
        return None if predicate_uses(cond, model) else cond.model_dump(mode="json")
    kids = [k for k in (_strip(c, model) for c in cond.children) if k is not None]
    if not kids:
        return None
    if len(kids) == 1:
        return kids[0]
    return {"type": cond.type, "children": kids}


def strip_model(genome: RuleGenome, model: str) -> RuleGenome | None:
    """Jumeau sans les predicats sur `model` ; None si l'entree n'aurait plus de predicat ou si
    le genome n'ecoute pas ce modele."""
    if not listens_to(genome, model):
        return None
    entry = _strip(genome.entry, model)
    if entry is None:
        return None
    data = genome.model_dump(mode="json")
    data["entry"] = entry
    data["exit"] = _strip(genome.exit, model)
    twin, _ = validate_genome(data)
    return twin if isinstance(twin, RuleGenome) else None


@dataclass(frozen=True)
class TwinResult:
    model: str
    genome_hash: str
    score: float
    twin_score: float
    net_return: float
    twin_net_return: float


def _mean(xs: Sequence[float]) -> float | None:
    vals = [x for x in xs if math.isfinite(x)]
    return sum(vals) / len(vals) if vals else None


def aggregate(results: Sequence[TwinResult], no_twin: Mapping[str, int]) -> dict[str, Any]:
    """Apport par modele pour une generation : {modele: {n, mean_score_delta, ...}}."""
    out: dict[str, Any] = {}
    models = sorted({r.model for r in results} | set(no_twin))
    for m in models:
        rs = [r for r in results if r.model == m]
        ds = [r.score - r.twin_score for r in rs]
        dr = [r.net_return - r.twin_net_return for r in rs]
        out[m] = {
            "n": len(rs),
            "no_twin": int(no_twin.get(m, 0)),
            "mean_score_delta": _mean(ds),
            "mean_return_delta": _mean(dr),
            "positive_share": (sum(1 for d in ds if d > 0) / len(ds)) if ds else None,
        }
    return out


def is_positive(entry: Mapping[str, Any]) -> bool:
    ds, dr = entry.get("mean_score_delta"), entry.get("mean_return_delta")
    if ds is None:
        return False
    return float(ds) > 0 or (float(ds) == 0 and dr is not None and float(dr) > 0)


def non_positive_days(history: Sequence[Mapping[str, Any]]) -> int:
    """Jours mesures consecutifs, en partant du plus recent, sans aucun tour positif (ADR-033) :
    les tours d'une meme date testent les memes donnees et comptent pour un seul jour."""
    days: list[tuple[str, bool]] = []
    for h in history:  # ordre des generations
        day = str(h.get("run_date") or f"generation-{h.get('generation_id')}")
        positive = bool(h.get("positive"))
        if days and days[-1][0] == day:
            days[-1] = (day, days[-1][1] or positive)
        else:
            days.append((day, positive))
    streak = 0
    for _, positive in reversed(days):
        if positive:
            break
        streak += 1
    return streak


def update_contribution(
    previous: Mapping[str, Any] | None,
    generation_id: int,
    run_date: str,
    stats: Mapping[str, Any],
    retire_after: int = RETIRE_AFTER,
) -> tuple[dict[str, Any], bool]:
    """Nouvel etat de `contribution_json` apres une generation mesuree, et s'il faut retirer le
    modele (`retire_after` jours mesures sans apport, ADR-033). Format :
    {"generations": nombre de generations mesurees,
     "mean_score_delta", "mean_return_delta" : moyennes des moyennes par generation,
     "last" : ecart de score de la derniere generation mesuree,
     "last_generation_id", "non_positive_streak", "retire_after",
     "sum_score_delta", "sum_return_delta", "n_return" : sommes pour les moyennes,
     "history" : les HISTORY_KEEP dernieres generations {generation_id, run_date, n, no_twin,
       mean_score_delta, mean_return_delta, positive_share, positive}}.
    Rejouer une generation deja comptee la remplace (idempotent)."""
    prev = dict(previous or {})
    history = [h for h in prev.get("history") or [] if h.get("generation_id") != generation_id]
    replaced = len(history) != len(prev.get("history") or [])
    entry: dict[str, Any] = {
        "generation_id": generation_id,
        "run_date": run_date,
        "n": int(stats.get("n") or 0),
        "no_twin": int(stats.get("no_twin") or 0),
        "mean_score_delta": stats.get("mean_score_delta"),
        "mean_return_delta": stats.get("mean_return_delta"),
        "positive_share": stats.get("positive_share"),
    }
    entry["positive"] = is_positive(entry)
    measured = entry["mean_score_delta"] is not None
    sums = {k: float(prev.get(k) or 0.0) for k in ("sum_score_delta", "sum_return_delta")}
    gens = int(prev.get("generations") or 0)
    n_ret = int(prev.get("n_return") or 0)
    if replaced:  # retire l'ancienne mesure de cette generation des sommes
        old = next(h for h in prev["history"] if h.get("generation_id") == generation_id)
        if old.get("mean_score_delta") is not None:
            gens -= 1
            sums["sum_score_delta"] -= float(old["mean_score_delta"])
        if old.get("mean_return_delta") is not None:
            n_ret -= 1
            sums["sum_return_delta"] -= float(old["mean_return_delta"])
    if measured:
        gens += 1
        sums["sum_score_delta"] += float(entry["mean_score_delta"])
        history.append(entry)
        if entry["mean_return_delta"] is not None:
            n_ret += 1
            sums["sum_return_delta"] += float(entry["mean_return_delta"])
    history.sort(key=lambda h: int(h["generation_id"]))
    history = history[-HISTORY_KEEP:]
    streak = non_positive_days(history)
    last = history[-1] if history else None
    out = {
        "generations": gens,
        "mean_score_delta": sums["sum_score_delta"] / gens if gens else None,
        "mean_return_delta": sums["sum_return_delta"] / n_ret if n_ret else None,
        "last": last.get("mean_score_delta") if last else None,
        "last_generation_id": last.get("generation_id") if last else None,
        "non_positive_streak": streak,
        "retire_after": retire_after,
        "sum_score_delta": sums["sum_score_delta"],
        "sum_return_delta": sums["sum_return_delta"],
        "n_return": n_ret,
        "history": history,
    }
    for k in ("retired",):
        if k in prev:
            out[k] = prev[k]
    return out, measured and streak >= retire_after


def uplift_view(contribution: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Champ `uplift` de GET /arena/models : {generations, mean_score_delta, mean_return_delta,
    last}, None si aucune generation mesuree."""
    if not contribution or not int(contribution.get("generations") or 0):
        return None
    return {
        "generations": int(contribution["generations"]),
        "mean_score_delta": contribution.get("mean_score_delta"),
        "mean_return_delta": contribution.get("mean_return_delta"),
        "last": contribution.get("last"),
    }


def record_uplift(
    session: Session,
    generation_id: int,
    run_date: str,
    uplift: Mapping[str, Any],
    retire_after: int = RETIRE_AFTER,
) -> dict[str, str]:
    """Met a jour l'apport de chaque modele mesure (session de l'appelant, sans commit) et
    retire ceux qui n'ont pas d'apport positif depuis `retire_after` generations mesurees.
    Renvoie {modele: "retired"} pour les modeles retires par cette generation."""
    import json

    from app.arena.models.registry import ensure_model_row

    changes: dict[str, str] = {}
    for key, stats in sorted(uplift.items()):
        row = ensure_model_row(session, key)
        if row is None:
            continue
        try:
            prev = json.loads(row.contribution_json or "{}")
        except ValueError:
            prev = {}
        data, retire = update_contribution(
            prev if isinstance(prev, dict) else {}, generation_id, run_date, stats, retire_after
        )
        if retire and row.status == "active":
            row.status = "retired"
            data["retired"] = {
                "generation_id": generation_id,
                "run_date": run_date,
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                "reason": (
                    f"aucun apport positif sur {retire_after} jours mesurés "
                    "consécutifs (agents avec le modèle contre jumeaux sans lui)"
                ),
            }
            changes[key] = "retired"
        row.contribution_json = json.dumps(data, ensure_ascii=False, allow_nan=False)
    session.flush()
    return changes
