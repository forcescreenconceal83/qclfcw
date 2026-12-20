# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""File des genomes proposes par l'AI-Engine (lot 10.9), consommee par le run nocturne.

Une proposition est une ligne `arena_ai_reviews` de type `proposal` :
- `accepted` vide : en file, le prochain run nocturne la prend ;
- `accepted` vrai : entree dans une generation (`payload.consumed_generation_id`,
  `payload.genome_id`) ;
- `accepted` faux : rejetee (schema, doublon, hypothese refutee) ou ecartee a la composition
  (`payload.reasons`).

`subject_id` pointe l'hypothese (`arena_hypotheses`) ; `generation_id` est la generation que
l'AI-Engine a lue pour proposer. Le genome stocke est le JSON canonique valide par
`genome.validate_genome` : un genome invalide n'est jamais mis en file.

Aucun numpy ici : l'API et l'AI-Engine l'importent sans les dependances de simulation.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.arena.genome import RuleGenome, genome_hash, validate_genome
from app.core.logging import get_logger
from app.models import ArenaAiReview, ArenaGenome, ArenaHypothesis

log = get_logger(__name__)

KIND_PROPOSAL = "proposal"
KIND_EXPLANATION = "explanation"
KIND_ANOMALY = "anomaly"
SUBJECT_HYPOTHESIS = "hypothesis"
NOT_COMPOSED = (
    "écarté à la composition : paire absente des données du jour, génome déjà tué ou "
    "population pleine"
)


@dataclass(frozen=True)
class AiProposal:
    review_id: int
    hypothesis_id: int | None
    genome: RuleGenome
    genome_hash: str


def _payload(row: ArenaAiReview) -> dict[str, Any]:
    try:
        data = json.loads(row.payload_json or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def payload_of(row: ArenaAiReview) -> dict[str, Any]:
    return _payload(row)


def pending_ai_proposals(session: Session) -> list[AiProposal]:
    """Propositions en file, dans l'ordre d'arrivee. Un genome devenu invalide (schema change
    depuis la proposition) est ignore ici et rejete au marquage."""
    out: list[AiProposal] = []
    rows = session.execute(
        select(ArenaAiReview)
        .where(ArenaAiReview.kind == KIND_PROPOSAL, ArenaAiReview.accepted.is_(None))
        .order_by(ArenaAiReview.id)
    ).scalars()
    for row in rows:
        payload = _payload(row)
        genome, _ = validate_genome(payload.get("genome") or {})
        if not isinstance(genome, RuleGenome):
            continue
        out.append(AiProposal(row.id, row.subject_id, genome, genome_hash(genome)))
    return out


def _set_payload(row: ArenaAiReview, updates: Mapping[str, Any]) -> None:
    payload = _payload(row) | dict(updates)
    row.payload_json = json.dumps(payload, ensure_ascii=False)


def apply_ai_proposals(
    session: Session,
    generation_id: int,
    proposals: Sequence[AiProposal],
    composed: Collection[str],
) -> dict[str, int]:
    """Marque la file apres la composition d'une generation (session de l'appelant, sans commit,
    dans la transaction qui ecrit les genomes) : les propositions entrees sont liees a leur
    genome et a leur hypothese, les autres sont rejetees avec leur motif. Les propositions
    devenues invalides restees en file sont rejetees aussi."""
    included = set(composed)
    by_hash: dict[str, ArenaGenome] = {}
    hashes = sorted({p.genome_hash for p in proposals if p.genome_hash in included})
    if hashes:
        for g in session.execute(
            select(ArenaGenome).where(ArenaGenome.genome_hash.in_(hashes))
        ).scalars():
            by_hash[g.genome_hash] = g
    taken = {p.review_id for p in proposals}
    n_in = n_out = 0
    for p in proposals:
        row = session.get(ArenaAiReview, p.review_id)
        if row is None or row.accepted is not None:
            continue
        genome_row = by_hash.get(p.genome_hash)
        if genome_row is None:
            row.accepted = False
            _set_payload(row, {"reasons": [NOT_COMPOSED], "consumed_generation_id": generation_id})
            n_out += 1
            continue
        row.accepted = True
        _set_payload(row, {"consumed_generation_id": generation_id, "genome_id": genome_row.id})
        if genome_row.origin == "ai_engine" and genome_row.hypothesis_id is None:
            genome_row.hypothesis_id = p.hypothesis_id
        if p.hypothesis_id is not None:
            hyp = session.get(ArenaHypothesis, p.hypothesis_id)
            if hyp is not None:
                ids = [int(x) for x in json.loads(hyp.genome_ids_json or "[]")]
                if genome_row.id not in ids:
                    hyp.genome_ids_json = json.dumps([*ids, genome_row.id])
        n_in += 1
    # propositions en file devenues illisibles (pas dans `proposals`)
    for row in session.execute(
        select(ArenaAiReview).where(
            ArenaAiReview.kind == KIND_PROPOSAL, ArenaAiReview.accepted.is_(None)
        )
    ).scalars():
        if row.id in taken:
            continue
        genome, _ = validate_genome(_payload(row).get("genome") or {})
        if isinstance(genome, RuleGenome):
            continue  # arrivee apres la lecture de la file : prise au prochain run
        row.accepted = False
        _set_payload(row, {"reasons": ["génome devenu invalide pour le schéma courant"]})
        n_out += 1
    session.flush()
    log.info("arena_ai_proposals_applied", generation_id=generation_id, included=n_in,
             dropped=n_out)  # fmt: skip
    return {"queued": len(proposals), "included": n_in, "dropped": n_out}
