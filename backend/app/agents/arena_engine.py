# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AI-Engine de l'arene (ADR-031 P8, lot 10.9) : boucle hypothese, genome, test, retour, d'apres
RD-Agent, avec une memoire des hypotheses (`arena_hypotheses`).

Apres chaque generation terminee (`after_generation`, appele en fin de `arena/nightly.py`, ou
relance manuelle par l'API) :
1. **retour** : le resultat des genomes issus de chaque hypothese ouverte met a jour son statut
   (`update_hypotheses`). Confirmee si l'un d'eux, ou un descendant de sa lignee, est promu ou
   mute avec un score au moins egal au seuil de promotion du juge ; refutee si tous ses genomes
   ont ete evalues et que plus aucun membre de leurs lignees n'est vivant ; en attente sinon.
   Refusee si aucun de ses genomes n'est entre dans l'arene. La lecon (deterministe) est
   enregistree ; le LLM peut la reecrire a l'appel suivant (`lessons`).
2. **lecture** : resume de la generation (verdicts, motifs, meilleurs agents avec leur resume en
   francais, familles, lignees, temoins, PBO, modeles du zoo, apport de l'IA) et memoire des
   hypotheses (refutees en premier).
3. **LLM** (`LlmClient.call_json` : JSON valide par `EngineOut`, journal `llm_calls`, budget
   quotidien) : explication du classement, anomalies, au plus K hypotheses falsifiables avec 1 a
   3 genomes chacune, lecons des hypotheses closes.
4. **controle** : chaque genome propose passe par `genome.validate_genome` puis par les regles de
   l'arene (paires du jour, modeles actifs, briques externes seulement sur les paires ou le run
   nocturne a branche leur serie, resume `externals` de la generation, lot 10.8 ; sans ce
   resume, generation anterieure : ni sentiment ni funding) et par la memoire (hachage deja
   evalue, deja en file, ou d'une hypothese refutee). Un genome refuse est journalise avec ses
   motifs et ne part jamais dans l'arene ; les autres vont dans la file (`arena/ai_queue.py`)
   que le run nocturne suivant consomme avec l'origine `ai_engine`.

Le LLM n'ecrit jamais de code et ne passe jamais d'ordre : il produit du texte et des genomes
JSON a vocabulaire fixe, stockes. Sans cle ou sans budget (mode degrade) : aucune proposition,
la mutation deterministe suffit, l'explication est un resume genere par gabarit et les anomalies
sont les detections deterministes.

Apport mesure (`ai_contribution`) : par generation, genomes nes dans la generation, par origine
(`ai_engine`, `mutation`, `crossover`, `seed`) : effectif, passe fine, promus, en mutation,
taux de survie et score moyen.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.agents.base import LlmClient, LlmUnavailableError, get_llm
from app.arena.ai_queue import (
    KIND_ANOMALY,
    KIND_EXPLANATION,
    KIND_PROPOSAL,
    SUBJECT_HYPOTHESIS,
    payload_of,
)
from app.arena.describe import POSITIVE_CODES, REASON_LABELS, describe_genome
from app.arena.externals import catalog_from_summary
from app.arena.genome import (
    MAX_PAIRS,
    RuleGenome,
    bricks_of,
    canonical_json,
    genome_hash,
    genome_json_schema,
    validate_genome,
)
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.models import (
    ArenaAiReview,
    ArenaGeneration,
    ArenaGenome,
    ArenaHypothesis,
    ArenaModel,
    ArenaResult,
    LlmCall,
)
from app.models.arena import ALIVE_STATUSES

log = get_logger(__name__)

AGENT = "arena_engine"
MAX_GENOMES = 3
DEFAULT_PROMOTE_SCORE = 0.5

STATUS_OPEN = "open"  # en attente : en file, en test, ou lignee encore vivante
STATUS_CONFIRMED = "confirmed"
STATUS_REFUTED = "refuted"
STATUS_REJECTED = "rejected"  # aucun genome entre dans l'arene
STATUS_WITHDRAWN = "withdrawn"  # remplacee par une relance avant d'entrer dans l'arene
HYPOTHESIS_STATUSES = (
    STATUS_OPEN,
    STATUS_CONFIRMED,
    STATUS_REFUTED,
    STATUS_REJECTED,
    STATUS_WITHDRAWN,
)
CLOSED_STATUSES = (STATUS_CONFIRMED, STATUS_REFUTED)

COMPARED_ORIGINS = ("ai_engine", "mutation", "crossover", "seed")
# briques externes refusees quand la generation n'indique pas de series externes (generations
# anterieures au lot 10.8) : un genome qui les ecoute ne declencherait jamais
UNSUPPORTED_BRICKS = frozenset({"sentiment", "funding"})
ANOMALY_KINDS = (
    "family_dominance",
    "lineage_exhaustion",
    "witness_drift",
    "model_no_contribution",
    "other",
)
WITNESS_DRIFT = 0.05  # ecart du temoin BTC conserve d'une generation a l'autre (fraction)
FAMILY_DOMINANCE = 0.5  # part des survivants dans une seule famille
SourceKind = Literal["llm", "template"]


# --- sortie du LLM ------------------------------------------------------------------------------


class AnomalyOut(BaseModel):
    kind: Literal[
        "family_dominance", "lineage_exhaustion", "witness_drift", "model_no_contribution", "other"
    ]
    subject: str = Field(default="", max_length=160, description="famille, lignee, modele")
    text: str = Field(min_length=3, max_length=1200, description="constat en francais")


class ProposedHypothesis(BaseModel):
    statement: str = Field(
        min_length=10, max_length=600, description="enonce falsifiable, en francais"
    )
    refuted_if: str = Field(
        default="", max_length=600, description="resultat du juge qui refuterait l'hypothese"
    )
    rationale: str = Field(default="", max_length=2000, description="faits qui la motivent")
    genomes: list[dict[str, Any]] = Field(
        min_length=1,
        max_length=MAX_GENOMES,
        description="1 a 3 genomes 'rules' conformes au schema du genome",
    )


class LessonOut(BaseModel):
    hypothesis_id: int
    lesson: str = Field(min_length=3, max_length=1200)


class EngineOut(BaseModel):
    explanation: str = Field(
        min_length=20,
        max_length=8000,
        description="pourquoi les meilleurs gagnent, pourquoi les autres meurent (francais)",
    )
    anomalies: list[AnomalyOut] = Field(default_factory=list, max_length=12)
    hypotheses: list[ProposedHypothesis] = Field(default_factory=list, max_length=10)
    lessons: list[LessonOut] = Field(default_factory=list, max_length=20)


SYSTEM = """Tu es l'AI-Engine de l'AI Arena, une arene ou des milliers de strategies de trading
spot (genomes JSON a vocabulaire fixe) sont jugees chaque nuit sur un an de bougies minute, frais
et slippage inclus. Tu ne passes jamais d'ordre et tu n'ecris jamais de code : tu expliques,
tu signales et tu proposes des genomes qui seront testes par le juge, qui seul decide.

On te donne le resume de la derniere generation (verdicts, motifs d'elimination, meilleurs
agents avec leur resume, familles, lignees, temoins, PBO, modeles du zoo, apport mesure de tes
propositions passees) et ta memoire d'hypotheses (refutees, confirmees, en attente).

Produis, en francais :
1. `explanation` : pourquoi les meilleurs gagnent et pourquoi les autres meurent, chiffres a
   l'appui (5 a 12 phrases, sans titre markdown).
2. `anomalies` : familles qui dominent, lignees qui s'epuisent (scores qui baissent, coffre-fort
   consomme), derive des temoins, modeles du zoo sans apport. Seulement ce que les faits montrent.
3. `hypotheses` : au plus {k} hypotheses falsifiables, nouvelles, chacune avec un enonce qui
   predit un resultat mesurable par le juge, `refuted_if` (ce qui la refuterait) et 1 a 3
   genomes qui la testent (par exemple une variante et un controle).
4. `lessons` : une lecon courte pour chaque hypothese de `memory.to_learn`.

Regles des genomes (tout ecart les fait rejeter, sans seconde chance) :
- respecter strictement `genome_schema` : kind "rules", version 1, champs et bornes exacts,
  aucun champ en plus, entree en arbre ET / OU de predicats (profondeur 3, 4 enfants et
  6 predicats au plus), seuils dans la plage de la brique ;
- `pairs` : 1 a {max_pairs} paires parmi `allowed_pairs`, position_size x nombre de paires <= 1 ;
- briques techniques (ma_cross, donchian, rsi, bollinger, vwap, volatility, roc) ; briques
  externes seulement d'apres `external_series` (paires couvertes par source) : `model_forecast`
  avec un `model_id` de `active_models` present dans `external_series.forecasts`, `sentiment`
  et `funding` seulement si la source est listee, et toujours sur des paires couvertes ;
- ne repropose ni une hypothese refutee, ni un genome deja evalue : change vraiment l'idee ;
- vise des strategies qui passent les eliminatoires du juge (`judge_params`) : assez de trades,
  drawdown limite, gain net apres frais, au-dessus des temoins, faible surapprentissage.

Exemple de genome valide :
{example}

N'utilise jamais le tiret cadratin."""

EXAMPLE_GENOME: dict[str, Any] = {
    "kind": "rules",
    "version": 1,
    "pairs": ["BTC/USDT"],
    "entry": {
        "type": "and",
        "children": [
            {"type": "predicate", "brick": {"brick": "rsi", "period": 14}, "op": "lt",
             "threshold": 30},
            {"type": "predicate", "brick": {"brick": "volatility", "period": 60, "method": "std"},
             "op": "lt", "threshold": 0.002},
        ],
    },
    "exit": None,
    "stop_loss": 0.02,
    "take_profit": 0.03,
    "max_hold_minutes": 240,
    "position_size": 0.25,
    "order_type": "limit",
    "limit_offset_bps": 5,
    "limit_ttl_minutes": 10,
}  # fmt: skip


def system_prompt(k: int) -> str:
    return SYSTEM.format(
        k=k,
        max_pairs=MAX_PAIRS,
        example=json.dumps(EXAMPLE_GENOME, ensure_ascii=False),
    )


# --- utilitaires --------------------------------------------------------------------------------


def _loads(raw: str | None, default: Any) -> Any:
    try:
        value = json.loads(raw or "null")
    except ValueError:
        return default
    return default if value is None else value


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _ids(raw: str | None) -> list[int]:
    data = _loads(raw, [])
    return [int(x) for x in data if isinstance(x, int | float)] if isinstance(data, list) else []


def clean_text(text: str) -> str:
    """Texte du LLM affiche dans l'interface : sans tiret cadratin ni demi-cadratin."""
    return re.sub(r"\s*\u2014\s*", ", ", text).replace("\u2013", "-").strip()


def normalize_statement(text: str) -> str:
    """Enonce compare a la memoire : minuscules, sans accents ni ponctuation."""
    s = unicodedata.normalize("NFKD", text.lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _pct(x: Any) -> str:
    if not isinstance(x, int | float):
        return "n.d."
    return f"{x * 100:+.1f} %".replace(".", ",")


def _num(x: Any, digits: int = 2) -> str:
    if not isinstance(x, int | float):
        return "n.d."
    return f"{x:.{digits}f}".replace(".", ",")


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(UTC)


def latest_done_generation(session: Session) -> ArenaGeneration | None:
    return session.execute(
        select(ArenaGeneration)
        .where(ArenaGeneration.status == "done")
        .order_by(ArenaGeneration.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def promote_score(session: Session) -> float:
    """Seuil de promotion du juge (version active) : un genome mute au-dela confirme son
    hypothese. Repli sur la valeur par defaut si le juge n'est pas importable (sans numpy)."""
    try:
        from app.arena.judge import load_judge_params
    except ImportError:
        return DEFAULT_PROMOTE_SCORE
    params, _ = load_judge_params(session)
    return float(params.promote_score)


def _reason_codes(res: ArenaResult) -> list[str]:
    metrics = _loads(res.metrics_json, {})
    codes = metrics.get("reason_codes") if isinstance(metrics, dict) else None
    out = [str(c) for c in codes] if isinstance(codes, list) else []
    if res.eliminated_by and res.eliminated_by not in out:
        out.insert(0, res.eliminated_by)
    return [c for c in out if c not in POSITIVE_CODES]


def _labels(counter: Counter[str], k: int = 3) -> str:
    return ", ".join(f"{REASON_LABELS.get(c, c)} ({n})" for c, n in counter.most_common(k))


# --- retour : statut des hypotheses -------------------------------------------------------------


def _proposal_rows(
    session: Session, hypothesis_ids: Sequence[int]
) -> dict[int, list[ArenaAiReview]]:
    out: dict[int, list[ArenaAiReview]] = {h: [] for h in hypothesis_ids}
    if not hypothesis_ids:
        return out
    for row in session.execute(
        select(ArenaAiReview)
        .where(
            ArenaAiReview.kind == KIND_PROPOSAL,
            ArenaAiReview.subject_type == SUBJECT_HYPOTHESIS,
            ArenaAiReview.subject_id.in_(list(hypothesis_ids)),
        )
        .order_by(ArenaAiReview.id)
    ).scalars():
        if row.subject_id is not None:
            out.setdefault(row.subject_id, []).append(row)
    return out


def _close(h: ArenaHypothesis, status: str, lesson: str, now: datetime) -> None:
    h.status = status
    h.lesson = lesson
    h.closed_at = now
    result = _loads(h.result_json, {})
    result = result if isinstance(result, dict) else {}
    result["lesson_auto"] = lesson
    result["lesson_source"] = "auto"
    h.result_json = _dumps(result)


def update_hypotheses(
    session: Session, good_score: float, now: datetime | None = None
) -> dict[str, int]:
    """Met a jour les hypotheses ouvertes d'apres les resultats de leurs genomes et de leurs
    descendants (lignee). Renvoie le nombre d'hypotheses passees a chaque statut."""
    ts = _now(now)
    changed: Counter[str] = Counter()
    hyps = list(
        session.execute(
            select(ArenaHypothesis).where(ArenaHypothesis.status == STATUS_OPEN)
        ).scalars()
    )
    proposals = _proposal_rows(session, [h.id for h in hyps])
    for h in hyps:
        props = proposals.get(h.id, [])
        pending = sum(1 for p in props if p.accepted is None)
        ids = _ids(h.genome_ids_json)
        if not ids:
            if pending == 0 and props:
                motives = [r for p in props for r in payload_of(p).get("reasons", [])]
                why = "; ".join(dict.fromkeys(str(r) for r in motives))[:400]
                lesson = (
                    f"Refusée avant l'arène : aucun génome n'est entré dans une génération ({why})."
                )
                _close(h, STATUS_REJECTED, lesson, ts)
                changed[STATUS_REJECTED] += 1
            continue
        own = list(session.execute(select(ArenaGenome).where(ArenaGenome.id.in_(ids))).scalars())
        hashes = [g.genome_hash for g in own]
        members = list(
            session.execute(
                select(ArenaGenome).where(
                    or_(ArenaGenome.id.in_(ids), ArenaGenome.lineage.in_(hashes))
                )
            ).scalars()
        )
        member_ids = [m.id for m in members]
        rows = list(
            session.execute(
                select(ArenaResult)
                .where(ArenaResult.genome_id.in_(member_ids))
                .order_by(ArenaResult.generation_id)
            ).scalars()
        )
        own_ids = set(ids)
        evaluated = {r.genome_id for r in rows if r.genome_id in own_ids}
        latest: dict[int, ArenaResult] = {}
        for r in rows:
            latest[r.genome_id] = r
        alive = [m for m in members if m.status in ALIVE_STATUSES]
        reasons: Counter[str] = Counter()
        for r in latest.values():
            if r.verdict == "kill":
                reasons.update(_reason_codes(r)[:1])
        good = [
            r
            for r in rows
            if r.verdict == "promote" or (r.verdict == "mutate" and (r.score or 0.0) >= good_score)
        ]
        best = max(rows, key=lambda r: (r.score is not None, r.score or 0.0), default=None)
        result = _loads(h.result_json, {})
        result = result if isinstance(result, dict) else {}
        result.update({
            "genomes": [
                {"id": gid, "verdict": latest[gid].verdict, "score": latest[gid].score,
                 "net_return": latest[gid].net_return, "generation_id": latest[gid].generation_id,
                 "reasons": _reason_codes(latest[gid])[:3]}
                for gid in ids if gid in latest
            ],
            "evaluated": len(evaluated),
            "descendants": len(members) - len(own),
            "alive": len(alive),
            "best": (
                {"genome_id": best.genome_id, "verdict": best.verdict, "score": best.score,
                 "net_return": best.net_return, "max_drawdown": best.max_drawdown,
                 "n_trades": best.n_trades, "generation_id": best.generation_id}
                if best is not None else None
            ),
            "kill_reasons": dict(reasons.most_common(5)),
            "updated_at": ts.isoformat(),
        })  # fmt: skip
        h.result_json = _dumps(result)
        if good:
            g = max(good, key=lambda r: (r.verdict == "promote", r.score or 0.0))
            word = (
                "promu"
                if g.verdict == "promote"
                else f"en mutation avec un score de {_num(g.score)}"
            )
            whose = "génome proposé" if g.genome_id in own_ids else "descendant"
            _close(h, STATUS_CONFIRMED,
                   f"Confirmée en génération {g.generation_id} : le {whose} #{g.genome_id} est "
                   f"{word} ({_pct(g.net_return)} net, drawdown {_pct(g.max_drawdown)}, "
                   f"{g.n_trades} trades).", ts)  # fmt: skip
            changed[STATUS_CONFIRMED] += 1
        elif len(evaluated) == len(own_ids) and not alive and pending == 0:
            n_desc = len(members) - len(own)
            tail = f" et {n_desc} descendant(s)" if n_desc else ""
            motifs = _labels(reasons) or "non précisés"
            _close(h, STATUS_REFUTED,
                   f"Réfutée : {len(own_ids)} génome(s) proposé(s){tail} tués sans bon score ; "
                   f"motifs principaux : {motifs}.", ts)  # fmt: skip
            changed[STATUS_REFUTED] += 1
    session.flush()
    if changed:
        log.info("arena_engine_hypotheses_updated", **dict(changed))
    return dict(changed)


# --- lecture de la generation -------------------------------------------------------------------


def _metrics_subset(metrics: dict[str, Any]) -> dict[str, Any]:
    keep = ("sharpe", "dsr", "loo_sharpe", "pbo", "robustness", "regimes_active",
            "regimes_positive", "winning_windows", "n_windows", "btc_hold_return")  # fmt: skip
    out: dict[str, Any] = {k: metrics.get(k) for k in keep if k in metrics}
    comps = metrics.get("components")
    if isinstance(comps, list):
        out["components"] = {
            str(c[0]): c[1] for c in comps if isinstance(c, list | tuple) and len(c) == 2
        }
    return out


def _summary_fr(genome_json: str) -> str:
    parsed, problems = validate_genome(genome_json)
    return describe_genome(parsed) if parsed is not None else "; ".join(problems)


def _agent_fact(res: ArenaResult, g: ArenaGenome, with_summary: bool = True) -> dict[str, Any]:
    metrics = _loads(res.metrics_json, {})
    metrics = metrics if isinstance(metrics, dict) else {}
    vault = _loads(res.vault_json, {})
    out: dict[str, Any] = {
        "id": g.id,
        "rank": res.rank,
        "verdict": res.verdict,
        "score": res.score,
        "net_return": res.net_return,
        "max_drawdown": res.max_drawdown,
        "n_trades": res.n_trades,
        "family": g.family,
        "origin": g.origin,
        "lineage": (g.lineage or g.genome_hash)[:12],
        "reasons": _reason_codes(res)[:4],
        "vault": vault.get("state") if isinstance(vault, dict) else None,
        "metrics": _metrics_subset(metrics),
    }
    if with_summary:
        out["summary_fr"] = _summary_fr(g.genome_json)
    return out


def _generation_rows(session: Session, gen_id: int) -> list[tuple[ArenaResult, ArenaGenome]]:
    return [
        (r, g)
        for r, g in session.execute(
            select(ArenaResult, ArenaGenome)
            .join(ArenaGenome, ArenaGenome.id == ArenaResult.genome_id)
            .where(ArenaResult.generation_id == gen_id)
        ).all()
    ]


def _history(session: Session, gen: ArenaGeneration, k: int = 6) -> list[dict[str, Any]]:
    gens = list(
        session.execute(
            select(ArenaGeneration)
            .where(ArenaGeneration.status == "done", ArenaGeneration.id <= gen.id)
            .order_by(ArenaGeneration.id.desc())
            .limit(k)
        ).scalars()
    )
    out = []
    for g in reversed(gens):
        s = _loads(g.summary_json, {})
        s = s if isinstance(s, dict) else {}
        v = s.get("verdicts") or {}
        out.append({
            "generation_id": g.id,
            "run_date": g.run_date,
            "btc_hold_test": s.get("btc_hold_test"),
            "btc_hold_vault": s.get("btc_hold_vault"),
            "pbo": s.get("pbo"),
            "promote": v.get("promote", 0),
            "mutate": v.get("mutate", 0),
            "best_score": (s.get("best") or {}).get("score"),
        })  # fmt: skip
    return out


def _lineage_history(
    session: Session, lineages: Sequence[str], gen_ids: Sequence[int]
) -> dict[str, dict[int, float | None]]:
    """Meilleur score par lignee et par generation (lignees donnees, generations donnees)."""
    out: dict[str, dict[int, float | None]] = {lin: {} for lin in lineages}
    if not lineages or not gen_ids:
        return out
    rows = session.execute(
        select(ArenaGenome.lineage, ArenaResult.generation_id, func.max(ArenaResult.score))
        .join(ArenaResult, ArenaResult.genome_id == ArenaGenome.id)
        .where(ArenaGenome.lineage.in_(list(lineages)),
               ArenaResult.generation_id.in_(list(gen_ids)))
        .group_by(ArenaGenome.lineage, ArenaResult.generation_id)
    ).all()  # fmt: skip
    for lin, gid, best in rows:
        out.setdefault(str(lin), {})[int(gid)] = None if best is None else float(best)
    return out


def detect_anomalies(facts: dict[str, Any]) -> list[AnomalyOut]:
    """Anomalies deterministes (mode degrade, et indices donnes au LLM)."""
    out: list[AnomalyOut] = []
    fams = facts.get("families") or []
    survivors = sum(int(f.get("survivors", 0)) for f in fams)
    if survivors >= 4 and fams:
        top = max(fams, key=lambda f: int(f.get("survivors", 0)))
        share = int(top.get("survivors", 0)) / survivors
        if share >= FAMILY_DOMINANCE:
            out.append(AnomalyOut(
                kind="family_dominance", subject=str(top.get("family")),
                text=f"La famille {top.get('family')} porte {round(share * 100)} % des "
                     f"survivants ({top.get('survivors')} sur {survivors}) : la population se "
                     "concentre sur une seule structure.",
            ))  # fmt: skip
    for lin in facts.get("lineages") or []:
        hist = [x for x in lin.get("best_score_history", []) if x.get("best") is not None]
        if len(hist) >= 3:
            scores = [float(x["best"]) for x in hist[-3:]]
            if scores[0] > scores[1] > scores[2]:
                out.append(AnomalyOut(
                    kind="lineage_exhaustion", subject=str(lin.get("lineage")),
                    text=f"La lignée {lin.get('lineage')} s'épuise : meilleur score "
                         f"{', '.join(_num(s) for s in scores)} sur les trois dernières "
                         "générations.",
                ))  # fmt: skip
    hist = [
        h for h in facts.get("history") or [] if isinstance(h.get("btc_hold_test"), int | float)
    ]
    if len(hist) >= 2:
        a, b = float(hist[-2]["btc_hold_test"]), float(hist[-1]["btc_hold_test"])
        if abs(b - a) >= WITNESS_DRIFT:
            out.append(AnomalyOut(
                kind="witness_drift", subject="btc_hold",
                text=f"Le témoin BTC conservé passe de {_pct(a)} à {_pct(b)} sur les fenêtres de "
                     "test : la référence à battre a changé, les verdicts des deux générations "
                     "ne se comparent pas directement.",
            ))  # fmt: skip
    for m in facts.get("models") or []:
        if m.get("status") == "retired":
            out.append(AnomalyOut(
                kind="model_no_contribution", subject=str(m.get("key")),
                text=f"Le modèle {m.get('key')} est retiré du zoo : les agents qui l'écoutent "
                     "ne battent pas leurs jumeaux sans lui.",
            ))  # fmt: skip
    return out


def collect_facts(session: Session, gen: ArenaGeneration) -> dict[str, Any]:
    """Resume de la generation donne au LLM (et au gabarit du mode degrade)."""
    s = _loads(gen.summary_json, {})
    s = s if isinstance(s, dict) else {}
    windows = _loads(gen.windows_json, {})
    windows = windows if isinstance(windows, dict) else {}
    rows = _generation_rows(session, gen.id)
    rules = [(r, g) for r, g in rows if not g.is_witness]
    judged = sorted(
        [(r, g) for r, g in rules if r.sim_pass == "fine"],
        key=lambda x: (x[0].rank is None, x[0].rank or 0),
    )
    survivors = [(r, g) for r, g in judged if r.verdict in ("promote", "mutate")]
    best = (survivors or judged)[:10]
    killed = sorted(
        [(r, g) for r, g in judged if r.verdict == "kill" and r.score is not None],
        key=lambda x: -(x[0].score or 0.0),
    )[:5]
    fam: dict[str, dict[str, Any]] = {}
    for r, g in judged:
        f = fam.setdefault(g.family, {"family": g.family, "fine": 0, "survivors": 0, "best": None})
        f["fine"] += 1
        if r.verdict in ("promote", "mutate"):
            f["survivors"] += 1
        if r.score is not None and (f["best"] is None or r.score > f["best"]):
            f["best"] = r.score
    families = sorted(fam.values(), key=lambda f: (-f["survivors"], -f["fine"]))[:10]
    lin: dict[str, dict[str, Any]] = {}
    for r, g in judged:
        key = g.lineage or g.genome_hash
        x = lin.setdefault(key, {"lineage": key, "agents": 0, "survivors": 0})
        x["agents"] += 1
        if r.verdict in ("promote", "mutate"):
            x["survivors"] += 1
    lineages = sorted(lin.values(), key=lambda x: (-x["survivors"], -x["agents"]))[:10]
    history = _history(session, gen)
    hist_ids = [h["generation_id"] for h in history]
    by_lin = _lineage_history(session, [x["lineage"] for x in lineages], hist_ids)
    for x in lineages:
        scores = by_lin.get(x["lineage"], {})
        x["best_score_history"] = [{"generation_id": i, "best": scores.get(i)} for i in hist_ids
                                   if i in scores]  # fmt: skip
        x["lineage"] = x["lineage"][:12]
    models = [
        {"key": m.key, "family": m.family, "status": m.status,
         "contribution": _loads(m.contribution_json, {})}
        for m in session.execute(select(ArenaModel).order_by(ArenaModel.key)).scalars()
    ]  # fmt: skip
    reasons = s.get("reasons") or {}
    facts: dict[str, Any] = {
        "generation": {
            "id": gen.id,
            "run_date": gen.run_date,
            "population": gen.population,
            "fine_pass": gen.fine_pass_size,
            "verdicts": s.get("verdicts") or {},
            "fast_only": s.get("fast_only"),
            "promoted_to_stage2": s.get("promoted_to_stage2"),
            "basis": s.get("basis"),
            "composition": s.get("composition") or {},
            "pbo": s.get("pbo"),
            "n_trials": s.get("n_trials"),
            "regimes_share": s.get("regimes_share"),
            "vault_consumed": s.get("vault_consumed"),
        },
        "top_reasons": [
            {"code": c, "label": REASON_LABELS.get(c, c), "count": n}
            for c, n in sorted(reasons.items(), key=lambda kv: -int(kv[1]))
            if c not in POSITIVE_CODES
        ][:10],
        "witnesses": {
            "btc_hold_test": s.get("btc_hold_test"),
            "btc_hold_vault": s.get("btc_hold_vault"),
            "cash": 0.0,
        },
        "best_agents": [_agent_fact(r, g) for r, g in best],
        "best_killed": [_agent_fact(r, g) for r, g in killed],
        "families": families,
        "lineages": lineages,
        "history": history,
        "models": models,
        "judge_params": windows.get("params") or {},
        "allowed_pairs": list(windows.get("pairs") or []),
        "active_models": [m["key"] for m in models if m["status"] == "active"],
        "external_series": s.get("externals") if isinstance(s.get("externals"), dict) else None,
        "ai_contribution": ai_contribution(session, limit=10)["totals"],
    }
    facts["anomalies_detected"] = [a.model_dump() for a in detect_anomalies(facts)]
    return facts


def memory_for_prompt(session: Session, limit_refuted: int = 30) -> dict[str, Any]:
    """Memoire des hypotheses donnee au LLM avant toute proposition : refutees d'abord."""

    def items(status: str, k: int) -> list[ArenaHypothesis]:
        return list(
            session.execute(
                select(ArenaHypothesis)
                .where(ArenaHypothesis.status == status)
                .order_by(ArenaHypothesis.id.desc())
                .limit(k)
            ).scalars()
        )

    def brief(h: ArenaHypothesis) -> dict[str, Any]:
        return {"id": h.id, "statement": h.statement, "lesson": h.lesson}

    closed = list(
        session.execute(
            select(ArenaHypothesis)
            .where(ArenaHypothesis.status.in_(CLOSED_STATUSES))
            .order_by(ArenaHypothesis.closed_at.desc(), ArenaHypothesis.id.desc())
            .limit(30)
        ).scalars()
    )
    to_learn = []
    for h in closed:
        result = _loads(h.result_json, {})
        if isinstance(result, dict) and result.get("lesson_source") != "llm":
            to_learn.append({
                "id": h.id, "status": h.status, "statement": h.statement,
                "result": {k: result.get(k) for k in ("best", "kill_reasons", "descendants")},
                "auto_lesson": h.lesson,
            })  # fmt: skip
        if len(to_learn) >= 10:
            break
    return {
        "refuted": [brief(h) for h in items(STATUS_REFUTED, limit_refuted)],
        "confirmed": [brief(h) for h in items(STATUS_CONFIRMED, 10)],
        "open": [brief(h) for h in items(STATUS_OPEN, 10)],
        "to_learn": to_learn,
    }


def _rounded(x: Any, digits: int = 4) -> Any:
    """Nombres arrondis pour le prompt (moins de jetons, meme information)."""
    if isinstance(x, float):
        return round(x, digits)
    if isinstance(x, dict):
        return {k: _rounded(v, digits) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_rounded(v, digits) for v in x]
    return x


def _date_fr(run_date: Any) -> str:
    parts = str(run_date or "").split("-")
    return f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else "n.d."


def user_prompt(facts: dict[str, Any], memory: dict[str, Any], k: int) -> str:
    facts = _rounded(facts)
    return _dumps({
        "max_hypotheses": k,
        "generation_facts": facts,
        "memory": memory,
        "allowed_pairs": facts.get("allowed_pairs", []),
        "active_models": facts.get("active_models", []),
        "external_series": facts.get("external_series") or {},
        "judge_params": facts.get("judge_params", {}),
        "genome_schema": genome_json_schema(),
    })  # fmt: skip


def template_explanation(facts: dict[str, Any]) -> str:
    """Resume par gabarit (mode degrade, sans LLM)."""
    g = facts["generation"]
    v = g.get("verdicts") or {}
    killed = int(v.get("kill", 0)) + int(g.get("fast_only") or 0)
    lines = [
        f"Génération {g['id']} du {_date_fr(g.get('run_date'))} : {g.get('population')} agents, "
        f"{g.get('fine_pass')} en passe fine. {v.get('promote', 0)} promu(s), "
        f"{v.get('mutate', 0)} en mutation, {killed} tué(s) dont "
        f"{g.get('fast_only') or 0} à la passe rapide."
    ]
    best = facts.get("best_agents") or []
    if best:
        b = best[0]
        lines.append(
            f"Meilleur agent #{b['id']} ({b['family']}, origine {b['origin']}) : score "
            f"{_num(b['score'])}, {_pct(b['net_return'])} net, drawdown {_pct(b['max_drawdown'])}, "
            f"{b['n_trades']} trades. {b.get('summary_fr', '')}"
        )
    reasons = facts.get("top_reasons") or []
    if reasons:
        lines.append(
            "Principaux motifs d'élimination : "
            + ", ".join(f"{r['label']} ({r['count']})" for r in reasons[:5])
            + "."
        )
    w = facts.get("witnesses") or {}
    lines.append(
        f"Témoins : BTC conservé {_pct(w.get('btc_hold_test'))} sur les fenêtres de test "
        f"(coffre-fort {_pct(w.get('btc_hold_vault'))}), ne rien faire 0 %. PBO de la "
        f"génération : {_pct(g.get('pbo')).lstrip('+')}."
    )
    lines.append("Résumé généré sans LLM : aucune hypothèse proposée, la mutation déterministe "
                 "fournit seule les descendants.")  # fmt: skip
    return " ".join(lines)


# --- controle et file des propositions ----------------------------------------------------------


def _refuted_hashes(session: Session) -> set[str]:
    refuted = list(
        session.execute(
            select(ArenaHypothesis.id).where(ArenaHypothesis.status == STATUS_REFUTED)
        ).scalars()
    )
    out: set[str] = set()
    if not refuted:
        return out
    for rows in _proposal_rows(session, refuted).values():
        for row in rows:
            h = payload_of(row).get("genome_hash")
            if isinstance(h, str):
                out.add(h)
    return out


def _queued_hashes(session: Session) -> set[str]:
    out: set[str] = set()
    for row in session.execute(
        select(ArenaAiReview).where(
            ArenaAiReview.kind == KIND_PROPOSAL, ArenaAiReview.accepted.is_(None)
        )
    ).scalars():
        h = payload_of(row).get("genome_hash")
        if isinstance(h, str):
            out.add(h)
    return out


def _evaluated(session: Session, h: str) -> bool:
    return (
        session.execute(
            select(ArenaResult.id)
            .join(ArenaGenome, ArenaGenome.id == ArenaResult.genome_id)
            .where(ArenaGenome.genome_hash == h)
            .limit(1)
        ).first()
        is not None
    )


def check_genome(
    raw: Any,
    allowed_pairs: Sequence[str],
    active_models: Sequence[str],
    externals: Mapping[str, Any] | None = None,
) -> tuple[RuleGenome | None, list[str]]:
    """Schema du genome puis regles de l'arene ; (genome, []) si accepte.

    `externals` : series externes branchees par le run nocturne (`externals` du resume de la
    generation). Sans lui, sentiment et funding sont refuses et `model_forecast` n'est controle
    que sur le statut du modele ; avec lui, chaque brique externe exige une serie sur toutes les
    paires du genome."""
    if not isinstance(raw, dict):
        return None, ["genome : objet JSON attendu"]
    genome, reasons = validate_genome(raw)
    if genome is None:
        return None, reasons
    if not isinstance(genome, RuleGenome):
        return None, ["kind : un genome propose doit etre de type rules"]
    problems: list[str] = []
    if allowed_pairs:
        outside = [p for p in genome.pairs if p not in set(allowed_pairs)]
        if outside:
            problems.append(f"pairs : hors des donnees du jour ({', '.join(outside)})")
    catalog = catalog_from_summary(externals)
    for b in bricks_of(genome):
        if b.brick in UNSUPPORTED_BRICKS and catalog is None:
            problems.append(f"brique {b.brick} : pas de serie historique dans l'arene")
        elif b.brick == "model_forecast":
            model_id = getattr(b, "model_id", "")
            if model_id not in set(active_models):
                problems.append(f"model_forecast : modele {model_id} absent ou inactif dans le zoo")
    if catalog is not None:
        problems += [f"brique {p}" for p in catalog.problems(genome)]
    if problems:
        return None, list(dict.fromkeys(problems))
    return genome, []


def withdraw_pending(session: Session, generation_id: int) -> int:
    """Une relance sur la meme generation remplace ses propositions encore en file."""
    n = 0
    hyp_ids: set[int] = set()
    for row in session.execute(
        select(ArenaAiReview).where(
            ArenaAiReview.kind == KIND_PROPOSAL,
            ArenaAiReview.accepted.is_(None),
            ArenaAiReview.generation_id == generation_id,
        )
    ).scalars():
        row.accepted = False
        payload = payload_of(row) | {"reasons": ["remplacée par une relance de l'AI-Engine"]}
        row.payload_json = _dumps(payload)
        if row.subject_id is not None:
            hyp_ids.add(row.subject_id)
        n += 1
    for hid in hyp_ids:
        h = session.get(ArenaHypothesis, hid)
        if h is not None and h.status == STATUS_OPEN and not _ids(h.genome_ids_json):
            h.status = STATUS_WITHDRAWN
            h.closed_at = datetime.now(UTC)
            h.lesson = "Remplacée par une relance de l'AI-Engine avant d'entrer dans l'arène."
    session.flush()
    return n


def queue_hypotheses(
    session: Session,
    generation_id: int,
    proposed: Sequence[ProposedHypothesis],
    k: int,
    allowed_pairs: Sequence[str],
    active_models: Sequence[str],
    llm_call_id: int | None,
    now: datetime | None = None,
    externals: Mapping[str, Any] | None = None,
) -> dict[str, int]:
    """Controle les hypotheses proposees et met les genomes acceptes en file. Au plus `k`
    hypotheses ; un genome refuse est journalise avec ses motifs et n'entre jamais en file."""
    ts = _now(now)
    if len(proposed) > k:
        log.warning("arena_engine_hypotheses_truncated", proposed=len(proposed), kept=k)
    refuted_statements = {
        normalize_statement(s)
        for s in session.execute(
            select(ArenaHypothesis.statement).where(ArenaHypothesis.status == STATUS_REFUTED)
        ).scalars()
    }
    refuted = _refuted_hashes(session)
    queued = _queued_hashes(session)
    batch: set[str] = set()
    keys = ("hypotheses", "hypotheses_queued", "hypotheses_rejected", "genomes_queued",
            "genomes_rejected")  # fmt: skip
    stats: Counter[str] = Counter({k_: 0 for k_ in keys})
    for ph in proposed[:k]:
        statement = clean_text(ph.statement)
        rationale = clean_text(ph.rationale)
        if ph.refuted_if.strip():
            rationale = (rationale + "\n" if rationale else "") + (
                "Réfutée si : " + clean_text(ph.refuted_if)
            )
        hyp = ArenaHypothesis(
            statement=statement,
            rationale=rationale,
            generation_id=generation_id,
            status=STATUS_OPEN,
            llm_call_id=llm_call_id,
            genome_ids_json="[]",
            result_json="{}",
        )
        session.add(hyp)
        session.flush()
        stats["hypotheses"] += 1
        same_as_refuted = normalize_statement(statement) in refuted_statements
        accepted = 0
        for i, raw in enumerate(ph.genomes[:MAX_GENOMES]):
            genome, reasons = check_genome(raw, allowed_pairs, active_models, externals)
            h = genome_hash(genome) if genome is not None else None
            if same_as_refuted:
                reasons = [*reasons, "hypothèse identique à une hypothèse déjà réfutée"]
            if h is not None:
                if h in refuted:
                    reasons.append("génome d'une hypothèse déjà réfutée")
                elif _evaluated(session, h):
                    reasons.append("génome déjà évalué dans l'arène (même hachage)")
                elif h in queued or h in batch:
                    reasons.append("génome déjà en file")
            ok = genome is not None and not reasons
            payload: dict[str, Any] = {
                "index": i,
                "genome": json.loads(canonical_json(genome)) if genome is not None else raw,
                "genome_hash": h,
                "reasons": reasons,
            }
            session.add(ArenaAiReview(
                ts=ts, kind=KIND_PROPOSAL, subject_type=SUBJECT_HYPOTHESIS, subject_id=hyp.id,
                generation_id=generation_id,
                content=describe_genome(genome) if genome is not None else "; ".join(reasons),
                payload_json=_dumps(payload), accepted=None if ok else False,
                llm_call_id=llm_call_id,
            ))  # fmt: skip
            if ok and h is not None:
                batch.add(h)
                accepted += 1
                stats["genomes_queued"] += 1
            else:
                stats["genomes_rejected"] += 1
                log.warning("arena_engine_genome_rejected", hypothesis_id=hyp.id, index=i,
                            reasons=reasons[:5])  # fmt: skip
        if accepted == 0:
            why = "énoncé déjà réfuté" if same_as_refuted else "aucun génome valide et nouveau"
            _close(hyp, STATUS_REJECTED, f"Refusée avant l'arène : {why}.", ts)
            stats["hypotheses_rejected"] += 1
        else:
            stats["hypotheses_queued"] += 1
    session.flush()
    return dict(stats)


def apply_lessons(session: Session, lessons: Iterable[LessonOut]) -> int:
    """Lecons du LLM pour les hypotheses closes (confirmees ou refutees) seulement."""
    n = 0
    for item in lessons:
        h = session.get(ArenaHypothesis, item.hypothesis_id)
        if h is None or h.status not in CLOSED_STATUSES:
            continue
        result = _loads(h.result_json, {})
        result = result if isinstance(result, dict) else {}
        result["lesson_source"] = "llm"
        h.result_json = _dumps(result)
        h.lesson = clean_text(item.lesson)
        n += 1
    session.flush()
    return n


# --- mesure de l'apport -------------------------------------------------------------------------


def _group_stats(rows: Sequence[tuple[str | None, float | None, str]]) -> dict[str, Any]:
    """rows : (verdict, score, sim_pass) des genomes d'une origine."""
    n = len(rows)
    fine = [r for r in rows if r[2] == "fine"]
    promote = sum(1 for r in rows if r[0] == "promote")
    mutate = sum(1 for r in rows if r[0] == "mutate")
    scores = [r[1] for r in fine if r[1] is not None]
    return {
        "n": n,
        "fine": len(fine),
        "promote": promote,
        "mutate": mutate,
        "kill": n - promote - mutate,
        "promote_rate": promote / n if n else None,
        "mutate_rate": mutate / n if n else None,
        "survival_rate": (promote + mutate) / n if n else None,
        "fine_survival_rate": (promote + mutate) / len(fine) if fine else None,
        "mean_score": sum(scores) / len(scores) if scores else None,
    }


def ai_contribution(session: Session, limit: int = 30) -> dict[str, Any]:
    """Survie des genomes nes dans chaque generation, par origine (IA contre mutation
    deterministe, croisement et graines). Les propositions de l'IA passent toujours en passe
    fine : `fine_survival_rate` compare a armes egales."""
    gens = list(
        session.execute(
            select(ArenaGeneration)
            .where(ArenaGeneration.status == "done")
            .order_by(ArenaGeneration.id.desc())
            .limit(limit)
        ).scalars()
    )
    per_gen: list[dict[str, Any]] = []
    total: dict[str, list[tuple[str | None, float | None, str]]] = {o: [] for o in COMPARED_ORIGINS}
    for gen in reversed(gens):
        rows = session.execute(
            select(ArenaGenome.origin, ArenaResult.verdict, ArenaResult.score, ArenaResult.sim_pass)
            .join(ArenaGenome, ArenaGenome.id == ArenaResult.genome_id)
            .where(
                ArenaResult.generation_id == gen.id,
                ArenaGenome.birth_generation_id == gen.id,
                ArenaGenome.is_witness.is_(False),
            )
        ).all()
        groups: dict[str, list[tuple[str | None, float | None, str]]] = {}
        for origin, verdict, score, sim_pass in rows:
            if origin in COMPARED_ORIGINS:
                item = (verdict, score, str(sim_pass))
                groups.setdefault(str(origin), []).append(item)
                total[str(origin)].append(item)
        per_gen.append({
            "generation_id": gen.id,
            "run_date": gen.run_date,
            "groups": {o: _group_stats(groups[o]) for o in COMPARED_ORIGINS if o in groups},
        })  # fmt: skip
    return {
        "generations": per_gen,
        "totals": {o: _group_stats(total[o]) for o in COMPARED_ORIGINS if total[o]},
    }


def llm_costs(session: Session, now: datetime | None = None) -> dict[str, Any]:
    ts = _now(now)
    start = datetime(ts.year, ts.month, ts.day, tzinfo=UTC)
    total, calls = session.execute(
        select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0), func.count()).where(
            LlmCall.agent == AGENT
        )
    ).one()
    today, calls_today = session.execute(
        select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0), func.count()).where(
            LlmCall.agent == AGENT, LlmCall.ts >= start
        )
    ).one()
    return {
        "total_usd": float(total or 0.0),
        "today_usd": float(today or 0.0),
        "calls": int(calls or 0),
        "calls_today": int(calls_today or 0),
    }


# --- boucle -------------------------------------------------------------------------------------


def _last_call_id(session: Session) -> int | None:
    value = session.execute(
        select(func.max(LlmCall.id)).where(LlmCall.agent == AGENT)
    ).scalar_one_or_none()
    return int(value) if value is not None else None


def run_engine(
    session: Session,
    generation_id: int | None = None,
    llm: LlmClient | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Un passage de l'AI-Engine sur une generation terminee (la derniere par defaut), dans la
    session de l'appelant (flush, sans commit). Renvoie un rapport."""
    cfg = settings or get_settings()
    ts = _now(now)
    gen = (
        session.get(ArenaGeneration, generation_id)
        if generation_id is not None
        else latest_done_generation(session)
    )
    if gen is None or gen.status != "done":
        return {"status": "no_generation", "generation_id": generation_id}
    k = max(0, int(cfg.arena_engine_max_hypotheses))
    statuses = update_hypotheses(session, promote_score(session), ts)
    facts = collect_facts(session, gen)
    memory = memory_for_prompt(session)
    client = llm or get_llm()

    out: EngineOut | None = None
    degraded: str | None = None
    call_id: int | None = None
    if not client.available:
        degraded = "clé LLM absente"
    else:
        before = _last_call_id(session)
        try:
            out = client.call_json(
                session, AGENT, system_prompt(k), user_prompt(facts, memory, k), EngineOut,
                max_tokens=int(cfg.arena_engine_max_tokens),
            )  # fmt: skip
        except LlmUnavailableError as exc:
            degraded = str(exc)
        except Exception as exc:  # noqa: BLE001
            degraded = f"réponse du LLM refusée : {type(exc).__name__}"
            log.warning("arena_engine_llm_failed", error=str(exc)[:300])
        after = _last_call_id(session)
        call_id = after if after != before else None

    source: SourceKind = "llm" if out is not None else "template"
    explanation = clean_text(out.explanation) if out is not None else template_explanation(facts)
    anomalies = out.anomalies if out is not None else detect_anomalies(facts)
    review = ArenaAiReview(
        ts=ts, kind=KIND_EXPLANATION, subject_type="generation", subject_id=gen.id,
        generation_id=gen.id, content=explanation, llm_call_id=call_id, payload_json="{}",
    )  # fmt: skip
    session.add(review)
    session.flush()
    for a in anomalies:
        session.add(ArenaAiReview(
            ts=ts, kind=KIND_ANOMALY, subject_type="review", subject_id=review.id,
            generation_id=gen.id, content=clean_text(a.text),
            payload_json=_dumps({"kind": a.kind, "subject": clean_text(a.subject),
                                 "source": source}),
            llm_call_id=call_id,
        ))  # fmt: skip
    queued: dict[str, int] = {}
    lessons = 0
    withdrawn = 0
    if out is not None:
        lessons = apply_lessons(session, out.lessons)
        if out.hypotheses and k > 0:
            withdrawn = withdraw_pending(session, gen.id)
            queued = queue_hypotheses(
                session, gen.id, out.hypotheses, k, facts["allowed_pairs"],
                facts["active_models"], call_id, ts, facts.get("external_series"),
            )  # fmt: skip
    report: dict[str, Any] = {
        "status": "done",
        "generation_id": gen.id,
        "review_id": review.id,
        "source": source,
        "degraded_reason": degraded,
        "llm_call_id": call_id,
        "statuses": statuses,
        "anomalies": len(anomalies),
        "lessons": lessons,
        "withdrawn": withdrawn,
        **{k_: v for k_, v in queued.items()},
    }
    review.payload_json = _dumps({
        "source": source,
        "degraded_reason": degraded,
        "model": client.model if source == "llm" else None,
        "report": {k_: v for k_, v in report.items() if k_ not in ("status",)},
    })  # fmt: skip
    session.flush()
    log.info("arena_engine_done", **{k_: v for k_, v in report.items() if k_ != "status"})
    return report


# --- execution (verrou, apres le run nocturne, arriere-plan) -----------------------------------

_LOCK = threading.Lock()
SessionFactory = Callable[[], Session]


def is_running() -> bool:
    return _LOCK.locked()


def _factory(session_factory: SessionFactory | None) -> SessionFactory:
    if session_factory is not None:
        return session_factory
    from app.core.db import get_session_factory

    return get_session_factory()


def _run_held(
    generation_id: int | None, session_factory: SessionFactory | None, llm: LlmClient | None
) -> dict[str, Any]:
    """Passage avec le verrou deja pris ; le libere a la fin."""
    try:
        with _factory(session_factory)() as session:
            report = run_engine(session, generation_id, llm=llm)
            session.commit()
            return report
    finally:
        _LOCK.release()


def run_locked(
    generation_id: int | None = None,
    *,
    session_factory: SessionFactory | None = None,
    llm: LlmClient | None = None,
    wait_s: float = 0.0,
) -> dict[str, Any]:
    """`run_engine` dans sa propre session, commit a la fin ; refuse si un passage tourne deja
    (apres `wait_s` secondes d'attente)."""
    acquired = _LOCK.acquire(timeout=wait_s) if wait_s > 0 else _LOCK.acquire(blocking=False)
    if not acquired:
        log.warning("arena_engine_busy", generation_id=generation_id)
        return {"status": "busy"}
    return _run_held(generation_id, session_factory, llm)


def after_generation(
    generation_id: int, *, session_factory: SessionFactory | None = None
) -> dict[str, Any]:
    """Appele par le run nocturne une fois la generation enregistree."""
    return run_locked(generation_id, session_factory=session_factory, wait_s=900.0)


def start_in_background(
    generation_id: int | None = None,
    *,
    session_factory: SessionFactory | None = None,
    llm: LlmClient | None = None,
) -> threading.Thread | None:
    """Relance manuelle (API) dans un thread ; None si un passage tourne deja. Le verrou est
    pris ici, avant le thread : deux demandes simultanees ne peuvent pas passer toutes les deux."""
    if not _LOCK.acquire(blocking=False):
        return None

    def target() -> None:
        try:
            _run_held(generation_id, session_factory, llm)
        except Exception as exc:  # noqa: BLE001
            log.warning("arena_engine_failed", error=str(exc)[:300])

    thread = threading.Thread(target=target, name="arena-engine", daemon=True)
    try:
        thread.start()
    except Exception:
        _LOCK.release()
        raise
    return thread
