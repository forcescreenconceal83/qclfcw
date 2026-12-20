# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Run nocturne de l'etage 1 de l'arene (ADR-031, lot 10.7) : generation du jour, passe rapide,
passe fine, juge en deux passages, verdicts, promotion a l'etage 2.

Composition de la generation (`compose_generation`, pur) pour `size` agents (5 000 par defaut
depuis le 2026-11-03),
plus les deux temoins :
1. les survivants d'hier : les agents `promote` sont repris tels quels (passe fine garantie) ;
   les agents `mutate` n'entrent que par leurs mutations (`mutations_per_mutate` chacun) ;
2. les propositions de l'AI-Engine en file (lot 10.9, `arena/ai_queue.py`), origine `ai_engine`,
   passe fine garantie ; apres la composition, chaque proposition est marquee entree (liee a son
   genome et a son hypothese) ou ecartee avec son motif, dans la transaction des resultats ;
3. des mutations et des croisements des meilleurs (`offspring_share` de la population, dont
   `crossover_share` de croisements) : les meilleurs sont les survivants d'hier ; si la
   generation precedente n'a eu aucun survivant, son top 10 par score du juge sert de base
   (decision du proprietaire) ;
4. de nouvelles graines (`population.generate_population`, graine du jour) pour completer ;
5. les temoins `cash` et `btc_hold`.
Aucun doublon (hachage) ; un genome deja tue n'est jamais reintroduit ; un genome dont une paire
manque aux donnees du jour est ecarte. Chaque candidat porte sa lignee (ADR-032) : hachage de
l'ancetre racine en suivant le premier parent, et les lignees de ses deux parents pour un
croisement.

Evaluation (`evaluate_population`, sans I/O une fois la fenetre de marche chargee), comme
`scripts/arena_judge_demo.py` (lot 10.6) :
- periode : les `lookback_days` (365) jours qui precedent la date du run, paires completes sur
  cette periode (couverture de BTC/USDT a un jour pres) ; fenetres glissantes selection puis
  test et coffre-fort final (`judge.plan_from_params`) ;
- passe rapide (vectorbt) sur la premiere fenetre de selection, top `top_n` (500) vers la passe
  fine, plus les agents a passe fine garantie et les temoins ;
- passe fine sur chaque fenetre de test, juge (premier passage), voisins et coffre-fort des
  seuls candidats non tues, juge (second passage).

Series externes (lot 10.8, `arena/externals.py`) : avant la composition, le run lit les
previsions stockees des modeles actifs du zoo (apres leur fin d'entrainement), le sentiment
CryptoBERT et le funding Bybit (lecture seule). Les deux passes les lisent par les briques
`model_forecast:<m>`, `sentiment` et `funding`, alignees sans fuite. Une part `external_share`
(20 %) des nouvelles graines ecoute une source disponible sur ses paires ; un genome qui ecoute
une source absente sur l'une de ses paires, ou un modele qui n'est plus actif, est ecarte comme
un genome dont une paire manque. LightGBM (`models/lgbm.py`) est reentraine juste avant, sur
les folds du jour (un modele par paire et par fold, fenetre de selection seulement) ; ses
previsions remplacent celles de la nuit precedente et ne sont lues que s'il a ete reentraine
cette nuit. Le resume de la generation (`externals`, `lgbm`, `uplift`) donne les paires
couvertes par source, que l'AI-Engine utilise pour controler ses propositions.

Preuve d'apport (`arena/uplift.py`) : apres le juge, chaque genome juge qui ecoute un modele
mesure est simule sans ce modele (jumeau) sur les memes fenetres de test ; l'apport par modele
est enregistre dans `arena_models` avec la persistance, et un modele sans apport positif sur
`retire_after` generations mesurees consecutives passe `retired`.

Anti-surapprentissage de l'evolution (ADR-032) :
- nombre d'essais du Sharpe deflate cumule : genomes distincts evalues en passe fine dans les
  generations precedentes (`count_prior_trials`), plus les nouveaux de la generation du jour ;
- plafond de promotions par lignee (`max_promotions_per_lineage` du juge) ;
- coffre-fort a usage unique par lignee : une lignee deja evaluee dans une generation anterieure
  sur une periode qui chevauche le coffre-fort du jour (`consumed_lineages`, table
  `arena_vault_uses`) n'est pas evaluee sur ce coffre-fort et ne peut pas etre promue.

Tours (ADR-033) : une generation par date et par tour (`round_no`), au plus `rounds_per_day`
tours par date. Le tour n repart du dernier tour termine ; a partir du tour 2, la part des
descendants vaut `extra_round_offspring_share` et la graine AAAAMMJJ x 100 + n. Le plafond
`max_promoted` est partage par les tours d'une date.

Persistance (`persist_generation`, une seule transaction a la fin du run) :
- `arena_genomes` : un genome par hachage, avec parents (ids), origine (`seed`, `mutation`,
  `crossover`, `ai_engine`, `witness`), lignee et generation de naissance ; un genome deja connu
  garde son origine ;
- `arena_vault_uses` : une ligne par lignee evaluee sur le coffre-fort du jour ;
- `arena_results` : une ligne par agent. Agents de la passe fine : verdict, score, motifs,
  metriques du juge, metriques de la passe rapide, courbe d'equite des fenetres de test chainees
  (`equity_points` points au plus, base 1), coffre-fort. Agents arretes a la passe rapide :
  verdict `kill`, motif `fast_pass`, score vide. Temoins : rendement compose des fenetres de
  test, sans verdict. Rang : verdict (promote, mutate, kill), puis score decroissant, puis
  agents arretes a la passe rapide par score rapide ;
- statut des genomes de l'etage 1 : `alive` si promote ou mutate, `killed` si kill ; les
  genomes vivants de l'etage 1 absents de la generation (parents en mutation remplaces par leurs
  enfants) passent `retired`. Les etages 2 et 3 ne sont pas modifies ici (lot 10.10), sauf la
  promotion : les `max_promoted` (50) meilleurs `promote` encore a l'etage 1 passent a l'etage 2
  avec une ligne d'historique dans `arena_stage`, sauf un agent deja retrograde de l'etage 2
  (`arena/pipeline.py`), qui n'y remonte jamais ;
- `arena_generations` : date du run (`run_date`), fenetres, effectifs, survivants, durees par
  etape, memoire maximale, version des seuils du juge, statut `running`, `done` ou `failed`.

Reglages (lot 10.11, `arena/settings.py`) : sans config explicite (job, interface), la taille de
la population, le top de la passe fine, les promus, la base de repli, les parts de descendants, de
croisements et de graines externes et les mutations par agent viennent de la version active de
`strategy_params` (engine `arena`, cle `nightly`), avec repli sur les defauts de `NightlyConfig`.
Une config explicite (script, tests) est gardee telle quelle.

Idempotence : une generation par date de run. Relancer une date deja faite ne fait rien ; une
generation `failed` (ou `running` depuis plus de `stale_after_h` heures) est reprise dans la
meme ligne. Un verrou de processus interdit deux runs simultanes.

Garde-fous : sans numpy, pandas ou vectorbt, ou avec moins de `min_pairs` paires completes, le
run se met en veille avec un avertissement (aucune ligne creee). Le run lui-meme ne fait aucun
appel LLM : une fois la generation enregistree, il passe la main a l'AI-Engine
(`agents/arena_engine.after_generation`, `ai_engine` de la config) qui met a jour la memoire des
hypotheses, explique le classement et remplit la file pour la nuit suivante. Un echec de
l'AI-Engine est journalise et ne touche pas la generation.
"""

from __future__ import annotations

import contextlib
import gc
import importlib.util
import json
import math
import resource
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.arena.ai_queue import AiProposal, apply_ai_proposals
from app.arena.ai_queue import pending_ai_proposals as _pending_ai_proposals
from app.arena.bricks.compute import PairContext
from app.arena.bricks.external import Externals
from app.arena.bricks.specs import EXTERNAL_BRICKS, AnyBrick
from app.arena.describe import FAST_PASS_CODE
from app.arena.evolve import breed
from app.arena.externals import ExternalCatalog, ForecastSource, load_catalog, read_funding
from app.arena.genome import (
    AnyGenome,
    RuleGenome,
    WitnessGenome,
    bricks_of,
    canonical_json,
    genome_hash,
    models_used,
    neighbors,
    parse_genome,
    witness_genome,
)
from app.arena.judge import (
    VERDICT_KILL,
    VERDICT_MUTATE,
    VERDICT_PROMOTE,
    AgentRecord,
    Judgement,
    JudgeParams,
    Span,
    VaultPerf,
    Verdict,
    WindowPlan,
    classify_regimes,
    judge_generation,
    load_judge_params,
    oos_sharpe,
    plan_from_params,
    regime_breakdown,
    window_perf,
)
from app.arena.market import MarketWindow, load_market_window
from app.arena.population import ORIGIN_SEED, ORIGIN_WITNESS, generate_population, witness_members
from app.arena.signals import SignalStore
from app.arena.simulate import BTC_PAIR, SimParams, simulate
from app.arena.store import STEP_MS, CandleStore, FloatArray, IntArray
from app.arena.sweep import FastResult, SweepParams, fast_pass, rank, select_top
from app.arena.universe import arena_pairs
from app.arena.uplift import (
    RETIRE_AFTER,
    TwinResult,
    aggregate,
    listens_to,
    record_uplift,
    strip_model,
)
from app.core.logging import get_logger
from app.models import (
    ArenaGeneration,
    ArenaGenome,
    ArenaResult,
    ArenaStageEvent,
    ArenaVaultUse,
)

log = get_logger(__name__)

DAY_MS = 86_400_000
LGBM_KEY = "lgbm"
ORIGIN_AI = "ai_engine"
ROLE_SURVIVOR = "survivor"
REQUIRED_MODULES = ("numpy", "pandas", "vectorbt")
STATUS_RUNNING, STATUS_DONE, STATUS_FAILED = "running", "done", "failed"
VERDICT_ORDER = {VERDICT_PROMOTE: 0, VERDICT_MUTATE: 1, VERDICT_KILL: 2}


# --- configuration ------------------------------------------------------------------------------


@dataclass(frozen=True)
class NightlyConfig:
    size: int = 5000  # agents hors temoins (5 000 par defaut depuis le 2026-11-03)
    top_n: int = 500  # passe fine
    max_promoted: int = 50  # promotions a l'etage 2 par date, tous tours confondus
    fallback_top: int = 10  # base de la generation suivante si aucun survivant
    offspring_share: float = 0.3  # part de mutations et croisements des meilleurs (70 % aleatoires)
    crossover_share: float = 0.3  # part des croisements parmi ces descendants
    mutations_per_mutate: int = 5  # enfants de chaque agent en mutation
    lookback_days: int = 365
    min_pairs: int = 5
    warmup_days: float = 2.0
    fine_cache: int = 512  # series de briques gardees par paire, passe fine
    fast_cache: int = 128  # idem, passe rapide
    equity_points: int = 200
    stale_after_h: float = 6.0
    seed: int | None = None  # defaut : AAAAMMJJ de la date du run
    pairs: tuple[str, ...] | None = None  # defaut : univers de l'arene
    judge_overrides: Mapping[str, Any] = field(default_factory=dict)  # tests, reglages
    ai_engine: bool = True  # AI-Engine apres une generation terminee (lot 10.9)
    externals: bool = True  # series externes du zoo, sentiment, funding (lot 10.8)
    funding: bool = True  # funding Bybit (table funding_rates, lecture seule)
    external_share: float = 0.2  # part des nouvelles graines qui ecoutent une source externe
    lgbm: bool = True  # reentrainement nocturne de LightGBM avant la composition
    uplift: bool = True  # preuve d'apport des modeles (jumeaux sans le modele)
    retire_after: int = RETIRE_AFTER  # jours mesures sans apport avant retrait (ADR-033)
    rounds_per_day: int = 10  # tours par date (ADR-033)
    extra_round_offspring_share: float = 0.1  # part des descendants a partir du tour 2


def missing_dependencies() -> list[str]:
    return [m for m in REQUIRED_MODULES if importlib.util.find_spec(m) is None]


def day_ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp() * 1000)


def peak_memory_mb() -> float:
    """Memoire residente maximale du processus depuis son demarrage (Mo)."""
    rss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return rss / 1e6 if sys.platform == "darwin" else rss / 1e3  # octets sur macOS, Ko sinon


# --- donnees ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DataPeriod:
    pairs: list[str]
    start_ms: int
    end_ms: int


def data_period(
    store: CandleStore, run_date: date, lookback_days: int, requested: Sequence[str] | None = None
) -> DataPeriod | None:
    """Paires completes et periode [debut, fin) avant la date du run. None sans BTC/USDT."""
    ref_first, ref_last = store.first_ts(BTC_PAIR), store.last_ts(BTC_PAIR)
    if ref_first is None or ref_last is None:
        return None
    end = min(ref_last + STEP_MS, day_ms(run_date))
    first_day = (ref_first + DAY_MS - 1) // DAY_MS * DAY_MS  # minuit UTC suivant
    start = max(end - lookback_days * DAY_MS, first_day)
    if end <= start:
        return None
    pairs: list[str] = []
    lasts: list[int] = []
    for pair in requested or arena_pairs():
        first, last = store.first_ts(pair), store.last_ts(pair)
        if first is None or last is None:
            continue
        if first <= start + DAY_MS and last + STEP_MS >= end - DAY_MS:
            pairs.append(pair)
            lasts.append(last + STEP_MS)
    if BTC_PAIR not in pairs:
        return None
    return DataPeriod(pairs, start, min([end, *lasts]))


# --- composition (pur) --------------------------------------------------------------------------


@dataclass(frozen=True)
class PreviousAgent:
    """Agent de la generation precedente : survivant, ou membre du top par score."""

    genome: RuleGenome
    genome_hash: str
    verdict: str | None
    score: float | None
    family: str = ""
    origin: str = ORIGIN_SEED
    lineage: str = ""  # ancetre racine (hachage) ; vide : l'agent lui-meme

    @property
    def lineage_key(self) -> str:
        return self.lineage or self.genome_hash


@dataclass(frozen=True)
class Candidate:
    genome: AnyGenome
    genome_hash: str
    role: str  # survivor | ai_engine | mutation | crossover | seed | witness
    origin: str  # origine de naissance (GENOME_ORIGINS)
    parents: tuple[str, ...] = ()  # hachages
    family: str = ""
    label: str = ""
    is_witness: bool = False
    forced_fine: bool = False
    lineage: str = ""  # ancetre racine par le premier parent ; vide : le candidat lui-meme
    parent_lineages: tuple[str, ...] = ()  # lignee de chaque parent (croisement : deux)

    @property
    def lineage_key(self) -> str:
        return self.lineage or self.genome_hash

    @property
    def vault_lineages(self) -> tuple[str, ...]:
        """Lignees dont le coffre-fort est consomme par l'evaluation de ce candidat."""
        return tuple(dict.fromkeys((self.lineage_key, *self.parent_lineages)))


@dataclass(frozen=True)
class Composition:
    candidates: list[Candidate]
    basis: str  # survivors | top_score | none
    counts: dict[str, int]


def compose_generation(
    previous: Sequence[PreviousAgent],
    size: int,
    seed: int,
    pairs: Sequence[str],
    config: NightlyConfig | None = None,
    ai_proposals: Sequence[RuleGenome] = (),
    exclude: Collection[str] = (),
    catalog: ExternalCatalog | None = None,
) -> Composition:
    """Generation du jour : `size` agents uniques plus les temoins. Voir l'en-tete.

    `catalog` : series externes de la nuit. Un genome qui ecoute une source externe absente
    sur l'une de ses paires (ou un modele inactif) est ecarte ; une part `external_share` des
    nouvelles graines ecoute une source disponible. Sans catalogue, aucun controle."""
    cfg = config or NightlyConfig()
    allowed = set(pairs)
    excluded = set(exclude)
    seen: set[str] = set()
    out: list[Candidate] = []

    def usable(g: RuleGenome) -> bool:
        return set(g.pairs) <= allowed and (catalog is None or catalog.supports(g))

    def add(c: Candidate) -> bool:
        if len(out) >= size or c.genome_hash in seen:
            return False
        seen.add(c.genome_hash)
        out.append(c)
        return True

    prev = [p for p in previous if usable(p.genome)]
    survivors = [p for p in prev if p.verdict in (VERDICT_PROMOTE, VERDICT_MUTATE)]
    if survivors:
        basis_agents, basis = survivors, "survivors"
    else:
        scored = [p for p in prev if p.score is not None]
        scored.sort(key=lambda p: (-(p.score or 0.0), p.genome_hash))
        basis_agents = scored[: cfg.fallback_top]
        basis = "top_score" if basis_agents else "none"
    family_of = {p.genome_hash: p.family for p in prev}
    lineage_of = {p.genome_hash: p.lineage_key for p in prev}

    # 1. survivors promus, tels quels
    for p in survivors:
        if p.verdict == VERDICT_PROMOTE:
            add(Candidate(p.genome, p.genome_hash, ROLE_SURVIVOR, p.origin, (), p.family,
                          "survivant promu", forced_fine=True,
                          lineage=p.lineage_key))  # fmt: skip
    # 2. propositions de l'AI-Engine
    for g in ai_proposals:
        h = genome_hash(g)
        if usable(g) and h not in excluded:
            add(Candidate(g, h, ORIGIN_AI, ORIGIN_AI, (), "ai_engine", "proposition de l'AI-Engine",
                          forced_fine=True))  # fmt: skip

    def add_offspring(items: Sequence[Any]) -> None:
        for o in items:
            if not usable(o.genome):
                continue
            fam = family_of.get(o.parents[0], "")
            short = " x ".join(h[:8] for h in o.parents)
            word = "mutation" if o.origin == "mutation" else "croisement"
            lineages = tuple(lineage_of.get(h, h) for h in o.parents)
            add(Candidate(o.genome, o.genome_hash, o.origin, o.origin, o.parents, fam,
                          f"{word} ({o.operator}) de {short}", lineage=lineages[0],
                          parent_lineages=lineages))  # fmt: skip

    blocked = excluded | {p.genome_hash for p in prev}
    # 3. mutations des agents en mutation (ils n'entrent que par leurs enfants)
    for p in survivors:
        if p.verdict == VERDICT_MUTATE:
            kids = breed([p.genome], cfg.mutations_per_mutate, 0, f"{seed}:m:{p.genome_hash}",
                         pairs, exclude=blocked | seen)  # fmt: skip
            add_offspring(kids)
    # 4. mutations et croisements des meilleurs
    n_off = max(0, round(size * cfg.offspring_share) - len(out))
    if basis_agents and n_off > 0:
        n_cross = round(n_off * cfg.crossover_share) if len(basis_agents) >= 2 else 0
        kids = breed([p.genome for p in basis_agents], n_off - n_cross, n_cross, f"{seed}:b",
                     pairs, exclude=blocked | seen)  # fmt: skip
        add_offspring(kids)
    # 5. nouvelles graines : d'abord celles qui ecoutent une source externe, a parts egales
    # entre les sources, puis les graines techniques
    sources = [src for src in (catalog.sources() if catalog is not None else []) if src.pairs]
    n_ext = round(max(0, size - len(out)) * cfg.external_share) if sources else 0
    for k, src in enumerate(sources):
        quota = n_ext // len(sources) + (1 if k < n_ext % len(sources) else 0)
        if quota <= 0:
            continue
        members = generate_population(
            seed=seed + 7_919 * (k + 1),
            size=quota + max(2, quota // 5),
            n_structures=max(1, min(50, quota)),
            pairs=src.pairs,
            model_ids=[src.model_id] if src.model_id else (),
            include_witnesses=False,
            require_brick=src.brick,
        )
        added = 0
        for m in members:
            if added >= quota:
                break
            if m.genome_hash in blocked or not isinstance(m.genome, RuleGenome):
                continue
            if usable(m.genome) and add(Candidate(m.genome, m.genome_hash, ORIGIN_SEED,
                                                  ORIGIN_SEED, (), m.family, m.label)):  # fmt: skip
                added += 1
    attempt = 0
    while len(out) < size and attempt < 5:
        need = size - len(out)
        members = generate_population(
            seed=seed + attempt * 1_000_003,
            size=need + max(10, need // 10),
            n_structures=max(1, min(100, need)),
            pairs=pairs,
            include_witnesses=False,
        )
        for m in members:
            if m.genome_hash not in blocked and (
                not isinstance(m.genome, RuleGenome) or usable(m.genome)
            ):
                add(Candidate(m.genome, m.genome_hash, ORIGIN_SEED, ORIGIN_SEED, (), m.family,
                              m.label))  # fmt: skip
        attempt += 1
    # 6. temoins
    for m in witness_members():
        seen.add(m.genome_hash)
        out.append(Candidate(m.genome, m.genome_hash, ORIGIN_WITNESS, ORIGIN_WITNESS, (), m.family,
                             m.label, is_witness=True))  # fmt: skip
    counts = dict(Counter(c.role for c in out))
    return Composition(out, basis, counts)


# --- evaluation ---------------------------------------------------------------------------------

Regimes = tuple[dict[str, float], dict[str, int]]


class SlicedContext(PairContext):
    """Briques calculees avec un echauffement, renvoyees a partir de `offset` (fenetre jugee)."""

    def __init__(
        self,
        pair: str,
        market: MarketWindow,
        offset: int,
        max_cached: int = 512,
        externals: Externals | None = None,
    ) -> None:
        super().__init__(pair, market.ts, market.bars[pair], externals, max_cached=max_cached)
        self.offset = offset

    def series(self, spec: AnyBrick) -> FloatArray:
        return super().series(spec)[self.offset :]


class Evaluator:
    """Passe fine d'un lot de genomes sur une fenetre, briques echauffees, regimes du BTC."""

    def __init__(
        self,
        market: MarketWindow,
        regime_labels: np.ndarray,
        params: JudgeParams,
        warmup_days: float,
        cache: int,
        externals: Externals | None = None,
    ) -> None:
        self.market = market
        self.labels = regime_labels
        self.params = params
        self.warmup_ms = int(warmup_days * DAY_MS)
        self.cache = cache
        self.externals = externals

    def run(self, genomes: Sequence[AnyGenome], span: Span) -> list[tuple[Any, Regimes]]:
        ts: IntArray = self.market.ts
        a = int(np.searchsorted(ts, span.start_ms - self.warmup_ms))
        s = int(np.searchsorted(ts, span.start_ms))
        b = int(np.searchsorted(ts, span.end_ms))
        warm = self.market.slice(a, b)
        test = self.market.slice(s, b)
        ctxs = {
            p: SlicedContext(p, warm, s - a, self.cache, self.externals) for p in self.market.pairs
        }
        sim_params = SimParams(max_equity_points=b - s + 1)
        out: list[tuple[Any, Regimes]] = []
        for g in genomes:
            res = simulate(g, test, sim_params, contexts=ctxs)
            wp = window_perf(res, span.start_ms, span.end_ms, self.params.period_minutes)
            reg = regime_breakdown(res.trades, ts, self.labels, res.initial_capital)
            out.append((wp, reg))
        return out


def merge_regimes(parts: Sequence[Regimes]) -> Regimes:
    pnl: dict[str, float] = {}
    cnt: dict[str, int] = {}
    for p, c in parts:
        for k, v in p.items():
            pnl[k] = pnl.get(k, 0.0) + v
        for k, n in c.items():
            cnt[k] = cnt.get(k, 0) + n
    return pnl, cnt


def test_grid(plan: WindowPlan, period_minutes: int) -> IntArray:
    """Instants des rendements par periode des fenetres de test chainees (cf. window_perf)."""
    pms = period_minutes * STEP_MS
    parts = []
    for fold in plan.folds:
        k = max(1, (fold.test.end_ms - fold.test.start_ms) // pms)
        parts.append(fold.test.start_ms + pms * np.arange(1, k + 1, dtype=np.int64))
    return np.concatenate(parts) if parts else np.empty(0, dtype=np.int64)


def equity_curve(
    returns: Sequence[float], grid: IntArray, start_ms: int, max_points: int
) -> dict[str, list[Any]]:
    """Courbe d'equite base 1 sous-echantillonnee : {"ts": [ms], "v": [equite]}."""
    r = np.asarray(returns, dtype=np.float64)
    eq = np.concatenate(([1.0], np.cumprod(1.0 + r)))
    ts = np.concatenate(([start_ms], grid[: r.shape[0]]))
    n = int(eq.shape[0])
    idx = (
        np.unique(np.linspace(0, n - 1, max_points).round().astype(np.int64))
        if n > max_points
        else np.arange(n)
    )
    return {"ts": [int(x) for x in ts[idx]], "v": [round(float(x), 6) for x in eq[idx]]}


@dataclass
class Evaluation:
    fast: list[FastResult]  # un resultat par candidat, dans l'ordre des candidats
    fine: list[int]  # candidats regles passes en fine
    judgement: Judgement
    btc_windows: list[Any]
    btc_vault: float | None
    btc_vault_dd: float | None
    vault: dict[str, VaultPerf]
    equity: dict[str, dict[str, list[Any]]]
    regimes_share: dict[str, float]
    neighbors_simulated: int
    durations: dict[str, float]
    vault_span: tuple[int, int] | None = None
    n_trials_generation: int = 0  # genomes regles juges en passe fine cette nuit
    vault_consumed: int = 0  # candidats en passe fine dont la lignee a consomme le coffre-fort
    uplift: dict[str, Any] = field(default_factory=dict)  # preuve d'apport par modele


def cumulative_trials(
    prior_count: int, seen_before: Collection[str], current: Iterable[str]
) -> int:
    """Nombre d'essais cumule du DSR (ADR-032) : genomes distincts deja evalues en passe fine
    (`prior_count`), plus ceux du jour qui n'en font pas partie (`seen_before`)."""
    seen = set(seen_before)
    return prior_count + len({h for h in current if h not in seen})


def evaluate_population(
    candidates: Sequence[Candidate],
    market: MarketWindow,
    plan: WindowPlan,
    params: JudgeParams,
    config: NightlyConfig,
    seed: int,
    prior_trials: int = 0,
    seen_before: Collection[str] = (),
    vault_consumed: Collection[str] = (),
    externals: Externals | None = None,
    uplift_models: Sequence[str] = (),
) -> Evaluation:
    """Passe rapide, passe fine, juge en deux passages (voir l'en-tete). Sans I/O.

    `externals` : series externes de la nuit (previsions, sentiment, funding), lues par les
    briques externes dans les deux passes, alignees sans fuite (`bricks/external.align_asof`).
    `uplift_models` : modeles dont on mesure l'apport (jumeaux sans le modele, `arena/uplift`).

    `prior_trials` et `seen_before` : essais des generations precedentes (`count_prior_trials`,
    `prior_trial_hashes`). `vault_consumed` : hachages des candidats dont une lignee a deja
    consomme le coffre-fort du jour ; ils ne sont pas evalues dessus."""
    cfg = config
    genomes = [c.genome for c in candidates]
    durations: dict[str, float] = {}

    # 1. passe rapide sur la premiere fenetre de selection
    t = time.perf_counter()
    sel = plan.folds[0].selection
    i0 = int(np.searchsorted(market.ts, sel.start_ms))
    i1 = int(np.searchsorted(market.ts, sel.end_ms))
    sel_market = market.slice(i0, i1)
    contexts = {
        p: PairContext(p, sel_market.ts, sel_market.bars[p], externals, max_cached=cfg.fast_cache)
        for p in market.pairs
    }
    fast = fast_pass(genomes, sel_market, SweepParams(), contexts=contexts)
    chosen = select_top(fast, cfg.top_n)
    chosen += [i for i, c in enumerate(candidates) if c.forced_fine and i not in set(chosen)]
    rules = [i for i in chosen if not candidates[i].is_witness]
    del contexts, sel_market
    gc.collect()
    durations["fast"] = time.perf_counter() - t
    log.info("arena_nightly_fast_done", seconds=round(durations["fast"], 1), selected=len(rules))

    # 2. passe fine sur les fenetres de test
    t = time.perf_counter()
    labels = classify_regimes(
        market.bars[BTC_PAIR].close, params.regime_ma_minutes, params.regime_vol_mult
    )
    share = {k: round(float(np.mean(labels == v)), 3) for k, v in (("bull", 1), ("bear", -1),
                                                                    ("range", 0))}  # fmt: skip
    ev = Evaluator(market, labels, params, cfg.warmup_days, cfg.fine_cache, externals)
    hold = witness_genome("btc_hold")
    per_agent: dict[int, list[tuple[Any, Regimes]]] = {i: [] for i in rules}
    btc_windows: list[Any] = []
    for fold in plan.folds:
        res = ev.run([genomes[i] for i in rules] + [hold], fold.test)
        for i, r in zip(rules, res[:-1], strict=True):
            per_agent[i].append(r)
        btc_windows.append(res[-1][0])
        gc.collect()
    records = [
        AgentRecord(
            candidates[i].genome_hash,
            tuple(w for w, _ in per_agent[i]),
            *merge_regimes([r for _, r in per_agent[i]]),
        )
        for i in rules
    ]
    durations["fine"] = time.perf_counter() - t
    log.info("arena_nightly_fine_done", seconds=round(durations["fine"], 1), agents=len(records))

    # 3. juge, premier passage
    t = time.perf_counter()
    fine_hashes = [candidates[i].genome_hash for i in rules]
    trials = cumulative_trials(prior_trials, seen_before, fine_hashes)
    lineages = {candidates[i].genome_hash: candidates[i].lineage_key for i in rules}
    consumed = set(vault_consumed) & set(fine_hashes)
    first = judge_generation(
        records, btc_windows, params, n_trials=trials, vault_consumed=consumed, lineages=lineages
    )
    cands = first.candidates()
    durations["judge_first"] = time.perf_counter() - t

    # 4. voisins et coffre-fort des candidats (une seule evaluation du coffre-fort chacun)
    t = time.perf_counter()
    by_hash = {candidates[i].genome_hash: i for i in rules}
    neigh_genomes = {
        h: list(neighbors(genomes[by_hash[h]], params.neighbors_k, seed=seed)) for h in cands
    }
    flat = [(h, g) for h, gs in neigh_genomes.items() for g in gs]
    neigh_windows: list[list[Any]] = [[] for _ in flat]
    if flat:
        for fold in plan.folds:
            res = ev.run([g for _, g in flat], fold.test)
            for k, (wp, _) in enumerate(res):
                neigh_windows[k].append(wp)
            gc.collect()
    neigh_sharpe: dict[str, list[float]] = {h: [] for h in cands}
    for (h, _), ws in zip(flat, neigh_windows, strict=True):
        neigh_sharpe[h].append(oos_sharpe(ws, params.period_minutes))
    vault: dict[str, VaultPerf] = {}
    btc_vault: float | None = None
    btc_vault_dd: float | None = None
    if plan.vault is not None:
        to_vault = [h for h in cands if h not in consumed]
        vres = ev.run([genomes[by_hash[h]] for h in to_vault] + [hold], plan.vault)
        btc_vault = float(vres[-1][0].net_return)
        btc_vault_dd = float(vres[-1][0].max_drawdown)
        for h, (wp, _) in zip(to_vault, vres[:-1], strict=True):
            vault[h] = VaultPerf(wp.net_return, wp.max_drawdown, wp.n_trades, btc_vault)
    durations["neighbors_vault"] = time.perf_counter() - t

    # 5. juge, second passage
    t = time.perf_counter()
    final = judge_generation(
        records, btc_windows, params, n_trials=trials, neighbors=neigh_sharpe, vault=vault,
        vault_consumed=consumed, lineages=lineages,
    )  # fmt: skip
    durations["judge_second"] = time.perf_counter() - t

    # 6. preuve d'apport : jumeaux sans chaque modele, memes fenetres de test
    t = time.perf_counter()
    uplift = measure_uplift(
        uplift_models, [(candidates[i].genome_hash, genomes[i]) for i in rules], records,
        btc_windows, plan, params, ev, trials,
    )  # fmt: skip
    durations["uplift"] = time.perf_counter() - t

    grid = test_grid(plan, params.period_minutes)
    start = plan.folds[0].test.start_ms
    equity = {
        r.genome_hash: equity_curve(
            [x for w in r.windows for x in w.returns], grid, start, cfg.equity_points
        )
        for r in records
    }
    return Evaluation(
        fast=fast,
        fine=rules,
        judgement=final,
        btc_windows=btc_windows,
        btc_vault=btc_vault,
        btc_vault_dd=btc_vault_dd,
        vault=vault,
        equity=equity,
        regimes_share=share,
        neighbors_simulated=len(flat),
        durations=durations,
        vault_span=(plan.vault.start_ms, plan.vault.end_ms) if plan.vault is not None else None,
        n_trials_generation=len(set(fine_hashes)),
        vault_consumed=len(consumed),
        uplift=uplift,
    )


def measure_uplift(
    models: Sequence[str],
    judged: Sequence[tuple[str, AnyGenome]],
    records: Sequence[AgentRecord],
    btc_windows: Sequence[Any],
    plan: WindowPlan,
    params: JudgeParams,
    ev: Evaluator,
    n_trials: int,
) -> dict[str, Any]:
    """Apport de chaque modele (voir `arena/uplift.py`) : jumeaux des genomes juges qui l'ecoutent,
    simules sur les fenetres de test, juges avec les originaux (premier passage)."""
    if not models or not records:
        return {}
    twins: list[tuple[str, str, AnyGenome]] = []  # (modele, hachage de l'original, jumeau)
    no_twin: Counter[str] = Counter()
    for h, g in judged:
        if not isinstance(g, RuleGenome):
            continue
        for m in models:
            if not listens_to(g, m):
                continue
            twin = strip_model(g, m)
            if twin is None:
                no_twin[m] += 1
            else:
                twins.append((m, h, twin))
    if not twins:
        return aggregate([], no_twin)
    parts: list[list[tuple[Any, Regimes]]] = [[] for _ in twins]
    for fold in plan.folds:
        res = ev.run([g for _, _, g in twins], fold.test)
        for k, r in enumerate(res):
            parts[k].append(r)
        gc.collect()
    twin_records = [
        AgentRecord(f"twin:{m}:{h}", tuple(w for w, _ in parts[k]),
                    *merge_regimes([r for _, r in parts[k]]))
        for k, (m, h, _) in enumerate(twins)
    ]  # fmt: skip
    both = judge_generation([*records, *twin_records], btc_windows, params, n_trials=n_trials)
    by = both.by_hash()
    results = [
        TwinResult(m, h, by[h].score, by[f"twin:{m}:{h}"].score, by[h].metrics.net_return,
                   by[f"twin:{m}:{h}"].metrics.net_return)
        for m, h, _ in twins
    ]  # fmt: skip
    return aggregate(results, no_twin)


# --- persistance --------------------------------------------------------------------------------


def _clean(x: Any) -> Any:
    """JSON strict : NaN et infinis deviennent null, tuples des listes."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_clean(v) for v in x]
    return x


def _dumps(x: Any) -> str:
    return json.dumps(_clean(x), ensure_ascii=False, separators=(",", ":"))


def _pct(x: float | None) -> str:
    return "n.d." if x is None else f"{x * 100:+.1f} %".replace(".", ",")


def _fast_dict(r: FastResult) -> dict[str, Any]:
    return {
        "net_return": r.net_return,
        "max_drawdown": r.max_drawdown,
        "n_trades": r.n_trades,
        "score": r.score,
    }


def _compound(rets: Sequence[float]) -> float:
    return float(np.prod(1.0 + np.asarray(rets, dtype=np.float64))) - 1.0


def _genome_rows(session: Session, hashes: Sequence[str]) -> dict[str, ArenaGenome]:
    out: dict[str, ArenaGenome] = {}
    unique = sorted(set(hashes))
    for k in range(0, len(unique), 500):
        chunk = unique[k : k + 500]
        for row in session.execute(
            select(ArenaGenome).where(ArenaGenome.genome_hash.in_(chunk))
        ).scalars():
            out[row.genome_hash] = row
    return out


def killed_hashes(session: Session) -> set[str]:
    return set(
        session.execute(
            select(ArenaGenome.genome_hash).where(ArenaGenome.status == "killed")
        ).scalars()
    )


def latest_done_generation(
    session: Session, before: date | None = None, round_no: int = 1
) -> ArenaGeneration | None:
    """Derniere generation terminee ; avec `before`, la derniere avant le tour `round_no` de
    cette date : tours precedents de la meme date, sinon dates anterieures (ADR-033)."""
    q = select(ArenaGeneration).where(ArenaGeneration.status == STATUS_DONE)
    if before is None:
        return session.execute(q.order_by(ArenaGeneration.id.desc()).limit(1)).scalar_one_or_none()
    key = before.isoformat()
    q = q.where(
        or_(
            ArenaGeneration.run_date < key,
            and_(ArenaGeneration.run_date == key, ArenaGeneration.round_no < round_no),
        )
    ).order_by(
        ArenaGeneration.run_date.desc(), ArenaGeneration.round_no.desc(), ArenaGeneration.id.desc()
    )
    return session.execute(q.limit(1)).scalar_one_or_none()


def promoted_same_date(session: Session, gen: ArenaGeneration) -> int:
    """Promotions a l'etage 2 deja ecrites par les autres tours de la date de `gen` : le
    plafond `max_promoted` est partage par tous les tours d'une date (ADR-033)."""
    if gen.run_date is None:
        return 0
    return int(
        session.execute(
            select(func.count())
            .select_from(ArenaStageEvent)
            .join(ArenaGeneration, ArenaGeneration.id == ArenaStageEvent.generation_id)
            .where(
                ArenaGeneration.run_date == gen.run_date,
                ArenaGeneration.id != gen.id,
                ArenaStageEvent.from_stage == 1,
                ArenaStageEvent.to_stage == 2,
            )
        ).scalar_one()
    )


def load_previous(session: Session, generation_id: int, fallback_top: int) -> list[PreviousAgent]:
    """Survivants (promote, mutate) et top `fallback_top` par score d'une generation."""
    base = (
        select(ArenaResult, ArenaGenome)
        .join(ArenaGenome, ArenaGenome.id == ArenaResult.genome_id)
        .where(ArenaResult.generation_id == generation_id, ArenaGenome.is_witness.is_(False))
    )
    rows = list(
        session.execute(base.where(ArenaResult.verdict.in_((VERDICT_PROMOTE, VERDICT_MUTATE))))
    )
    rows += list(
        session.execute(
            base.where(ArenaResult.score.is_not(None))
            .order_by(ArenaResult.score.desc(), ArenaGenome.genome_hash)
            .limit(fallback_top)
        )
    )
    out: list[PreviousAgent] = []
    seen: set[str] = set()
    lineage = resolve_lineages(session, [gen for _, gen in rows])
    for res, gen in rows:
        if gen.genome_hash in seen:
            continue
        seen.add(gen.genome_hash)
        genome = parse_genome(gen.genome_json)
        if not isinstance(genome, RuleGenome):
            continue
        out.append(
            PreviousAgent(
                genome,
                gen.genome_hash,
                res.verdict,
                res.score,
                gen.family,
                gen.origin,
                lineage[gen.genome_hash],
            )
        )
    return out


def resolve_lineages(session: Session, rows: Sequence[ArenaGenome]) -> dict[str, str]:
    """Lignee de chaque genome (hachage de l'ancetre racine par le premier parent). La colonne
    `lineage` est lue quand elle est remplie ; sinon (genomes anterieurs a ADR-032) on remonte
    `parents_json`."""
    out: dict[str, str] = {}
    by_id: dict[int, ArenaGenome] = {}

    def fetch(gid: int) -> ArenaGenome | None:
        if gid not in by_id:
            row = session.get(ArenaGenome, gid)
            if row is None:
                return None
            by_id[gid] = row
        return by_id[gid]

    for row in rows:
        cur = row
        for _ in range(10_000):  # garde contre un cycle
            if cur.lineage:
                break
            parents = json.loads(cur.parents_json or "[]")
            parent = fetch(int(parents[0])) if parents else None
            if parent is None:
                break
            cur = parent
        out[row.genome_hash] = cur.lineage or cur.genome_hash
    return out


def count_prior_trials(session: Session, generation_id: int) -> int:
    """Genomes distincts (temoins exclus) evalues en passe fine hors de cette generation."""
    q = (
        select(func.count(func.distinct(ArenaResult.genome_id)))
        .join(ArenaGenome, ArenaGenome.id == ArenaResult.genome_id)
        .where(
            ArenaResult.sim_pass == "fine",
            ArenaResult.generation_id != generation_id,
            ArenaGenome.is_witness.is_(False),
        )
    )
    return int(session.execute(q).scalar_one())


def prior_trial_hashes(session: Session, hashes: Sequence[str], generation_id: int) -> set[str]:
    """Parmi `hashes`, ceux deja evalues en passe fine dans une autre generation."""
    out: set[str] = set()
    unique = sorted(set(hashes))
    for k in range(0, len(unique), 500):
        chunk = unique[k : k + 500]
        out.update(
            session.execute(
                select(ArenaGenome.genome_hash)
                .join(ArenaResult, ArenaResult.genome_id == ArenaGenome.id)
                .where(
                    ArenaGenome.genome_hash.in_(chunk),
                    ArenaResult.sim_pass == "fine",
                    ArenaResult.generation_id != generation_id,
                )
                .distinct()
            ).scalars()
        )
    return out


def consumed_lineages(
    session: Session,
    lineages: Collection[str],
    vault: Span,
    generation_id: int,
    cooldown_days: int | None = None,
) -> set[str]:
    """Lignees deja evaluees, dans une autre generation, sur un coffre-fort qui chevauche
    `vault` (ADR-032). Avec `cooldown_days` (ADR-034), seules comptent les evaluations sur un
    coffre-fort commence moins de `cooldown_days` jours avant celui-ci : passe ce delai, la
    lignee retrouve un coffre-fort, dont au moins `cooldown_days` jours qu'elle n'a jamais vus."""
    out: set[str] = set()
    floor = vault.start_ms - cooldown_days * DAY_MS if cooldown_days is not None else None
    unique = sorted(set(lineages))
    for k in range(0, len(unique), 500):
        chunk = unique[k : k + 500]
        out.update(
            session.execute(
                select(ArenaVaultUse.lineage).where(
                    ArenaVaultUse.lineage.in_(chunk),
                    ArenaVaultUse.generation_id != generation_id,
                    ArenaVaultUse.vault_start_ms < vault.end_ms,
                    ArenaVaultUse.vault_end_ms > vault.start_ms,
                    *(() if floor is None else (ArenaVaultUse.vault_start_ms > floor,)),
                )
            ).scalars()
        )
    return out


def zoo_sources(session: Session) -> tuple[list[ForecastSource], int | None]:
    """Modeles actifs du zoo (statut en base, defaut du registre sinon) : sources de prevision
    avec leur fin d'entrainement, et fin d'entrainement de CryptoBERT (None s'il est inactif :
    pas de sentiment)."""
    from app.arena.externals import SENTIMENT_MODEL
    from app.arena.models.registry import MODELS
    from app.models import ArenaModel

    statuses = {m.key: m.status for m in session.execute(select(ArenaModel)).scalars()}
    forecasts: list[ForecastSource] = []
    sentiment_cutoff: int | None = None
    for info in MODELS:
        if statuses.get(info.key, info.default_status) != "active":
            continue
        if info.kind == "forecast":
            wf = info.cutoff.kind == "walk_forward"
            forecasts.append(ForecastSource(info.key, info.cutoff.ms, walk_forward=wf))
        elif info.key == SENTIMENT_MODEL:
            sentiment_cutoff = info.cutoff.ms
    return forecasts, sentiment_cutoff


def uplift_models(catalog: ExternalCatalog) -> list[str]:
    """Modeles du zoo mesures cette nuit : previsions disponibles, CryptoBERT si sentiment."""
    from app.arena.uplift import SENTIMENT_MODEL

    out = [m for m, pairs in sorted(catalog.forecast_pairs.items()) if pairs]
    return out + ([SENTIMENT_MODEL] if catalog.sentiment_pairs else [])


def uses_externals(genome: AnyGenome) -> bool:
    return any(b.brick in EXTERNAL_BRICKS for b in bricks_of(genome))


FundingReader = Callable[[Sequence[str], int, int], dict[str, Any]]


def load_funding(
    factory: SessionFactory,
    period: DataPeriod,
    cfg: NightlyConfig,
    funding_reader: FundingReader | None = None,
) -> dict[str, Any] | None:
    """Taux de funding de la periode (lecture seule) ; None si desactive ou illisible."""
    if not (cfg.externals and cfg.funding):
        return None
    try:
        if funding_reader is not None:
            return funding_reader(period.pairs, period.start_ms, period.end_ms)
        with factory() as session:
            return read_funding(session, period.pairs, period.start_ms, period.end_ms)
    except Exception as exc:  # noqa: BLE001
        log.warning("arena_nightly_funding_unavailable", error=str(exc)[:300])
        return None


def load_externals(
    factory: SessionFactory,
    signals: SignalStore,
    period: DataPeriod,
    cfg: NightlyConfig,
    funding: dict[str, Any] | None = None,
    skip: Collection[str] = (),
) -> ExternalCatalog:
    """Series externes de la nuit (modeles de `skip` exclus) ; un echec de lecture est
    journalise et la nuit continue sans series externes."""
    if not cfg.externals:
        return ExternalCatalog.empty()
    with factory() as session:
        forecasts, sentiment_cutoff = zoo_sources(session)
    forecasts = [f for f in forecasts if f.key not in set(skip)]
    try:
        return load_catalog(
            signals, period.pairs, period.start_ms, period.end_ms, forecasts,
            sentiment_cutoff, sentiment=sentiment_cutoff is not None, funding=funding,
        )  # fmt: skip
    except Exception as exc:  # noqa: BLE001
        log.warning("arena_nightly_externals_unavailable", error=str(exc)[:300])
        return ExternalCatalog.empty()


def run_lgbm_step(
    factory: SessionFactory,
    market: MarketWindow,
    plan: WindowPlan,
    signals: SignalStore,
    catalog: ExternalCatalog,
    cfg: NightlyConfig,
) -> dict[str, Any] | None:
    """Reentrainement nocturne de LightGBM (lot 10.8) avant la composition : un modele par paire
    et par fold, previsions ecrites dans `signals` (modele `lgbm`), fin du dernier entrainement
    dans `arena_models`. None si desactive, inactif, sans lightgbm ou en echec (journalise : la
    nuit continue sans `model_forecast:lgbm`)."""
    if not (cfg.externals and cfg.lgbm):
        return None
    with factory() as session:
        forecasts, _ = zoo_sources(session)
    if LGBM_KEY not in {f.key for f in forecasts}:
        return None
    if importlib.util.find_spec("lightgbm") is None:
        log.warning("arena_lgbm_skipped", reason="lightgbm absent")
        return None
    try:
        from app.arena.models.lgbm import train_and_store
        from app.arena.models.registry import record_training

        report = train_and_store(market, plan, signals, catalog.externals)
        summary = report.summary()
        end = report.last_train_end
        if end is not None:
            with factory() as session:
                record_training(session, LGBM_KEY, datetime.fromtimestamp(end / 1000, UTC), summary)
                session.commit()
        log.info("arena_lgbm_done", **{k: v for k, v in summary.items()
                                        if k != "seconds_per_pair"})  # fmt: skip
        return summary
    except Exception as exc:  # noqa: BLE001
        log.warning("arena_lgbm_failed", error=str(exc)[:300])
        return None


def pending_ai_proposals(session: Session) -> list[AiProposal]:
    """File des propositions de l'AI-Engine (lot 10.9, `arena/ai_queue.py`)."""
    return _pending_ai_proposals(session)


def externals_report(
    catalog: ExternalCatalog, candidates: Sequence[Candidate], ev: Evaluation
) -> dict[str, Any]:
    """Disponibilite des series externes et parcours des genomes qui les ecoutent."""
    verdicts = ev.judgement.by_hash()
    ext = [c for c in candidates if not c.is_witness and uses_externals(c.genome)]
    fine = [c for c in ext if c.genome_hash in verdicts]
    surv = [c for c in fine if verdicts[c.genome_hash].verdict in (VERDICT_PROMOTE, VERDICT_MUTATE)]
    return {
        **catalog.summary(),
        "candidates": len(ext),
        "fine": len(fine),
        "survivors": len(surv),
        "promoted": sum(1 for c in fine if verdicts[c.genome_hash].verdict == VERDICT_PROMOTE),
    }


def _verdict_sort_key(v: Verdict) -> tuple[int, float, str]:
    return (VERDICT_ORDER[v.verdict], -v.score, v.genome_hash)


def persist_generation(
    session: Session,
    gen: ArenaGeneration,
    candidates: Sequence[Candidate],
    ev: Evaluation,
    config: NightlyConfig,
) -> dict[str, Any]:
    """Ecrit genomes, resultats, statuts et promotions de la generation (session de l'appelant,
    sans commit). Idempotent pour une generation : ses resultats precedents sont remplaces."""
    cfg = config
    verdicts = ev.judgement.by_hash()
    rows = _genome_rows(session, [c.genome_hash for c in candidates])
    parent_rows = _genome_rows(session, [h for c in candidates for h in c.parents])
    for c in candidates:
        if c.genome_hash in rows:
            continue
        row = ArenaGenome(
            genome_hash=c.genome_hash,
            genome_json=canonical_json(c.genome),
            schema_version=1,
            family=c.family[:48],
            origin=c.origin,
            parents_json=json.dumps([parent_rows[h].id for h in c.parents if h in parent_rows]),
            models_json=json.dumps(models_used(c.genome)),
            birth_generation_id=gen.id,
            is_witness=c.is_witness,
            status="alive",
            stage=1,
            label=c.label[:128],
            lineage=None if c.is_witness else c.lineage_key,
        )
        session.add(row)
        rows[c.genome_hash] = row
    session.flush()

    # coffre-fort consomme par les lignees evaluees dessus (rejeu : remplace)
    session.execute(delete(ArenaVaultUse).where(ArenaVaultUse.generation_id == gen.id))
    vault_users: dict[str, list[int]] = {}
    if ev.vault_span is not None:
        for c in candidates:
            if c.genome_hash in ev.vault:
                for lin in c.vault_lineages:
                    vault_users.setdefault(lin, []).append(rows[c.genome_hash].id)
        for lin, ids in sorted(vault_users.items()):
            session.add(ArenaVaultUse(
                generation_id=gen.id, lineage=lin, vault_start_ms=ev.vault_span[0],
                vault_end_ms=ev.vault_span[1], n_agents=len(ids),
                genome_ids_json=json.dumps(sorted(ids)),
            ))  # fmt: skip
    session.flush()

    # resultats : remplace ceux d'une tentative precedente de la meme generation
    for old in session.execute(
        select(ArenaResult).where(ArenaResult.generation_id == gen.id)
    ).scalars():
        session.delete(old)
    session.flush()

    fast_by_hash = {candidates[r.index].genome_hash: r for r in ev.fast}
    judged = sorted(verdicts.values(), key=_verdict_sort_key)
    fast_only = [
        r for r in rank(ev.fast)
        if not r.is_witness and candidates[r.index].genome_hash not in verdicts
    ]  # fmt: skip
    rank_of: dict[str, int] = {}
    for k, jv in enumerate(judged):
        rank_of[jv.genome_hash] = k + 1
    for k, r in enumerate(fast_only):
        rank_of[candidates[r.index].genome_hash] = len(judged) + k + 1
    n_rules = len(judged) + len(fast_only)
    reason_counts: Counter[str] = Counter()
    btc_test = _compound([w.net_return for w in ev.btc_windows])
    btc_dd = min((w.max_drawdown for w in ev.btc_windows), default=0.0)

    for c in candidates:
        row = rows[c.genome_hash]
        fr = fast_by_hash.get(c.genome_hash)
        if c.is_witness:
            is_btc = isinstance(c.genome, WitnessGenome) and c.genome.witness == "btc_hold"
            session.add(ArenaResult(
                generation_id=gen.id, genome_id=row.id, sim_pass="fine",
                net_return=btc_test if is_btc else 0.0,
                max_drawdown=btc_dd if is_btc else 0.0,
                n_trades=len(ev.btc_windows) if is_btc else 0,
                reason="temoin",
                metrics_json=_dumps({
                    "window_returns": [w.net_return for w in ev.btc_windows] if is_btc
                    else [0.0] * len(ev.btc_windows),
                    "fast": _fast_dict(fr) if fr else None,
                }),
                vault_json=_dumps({
                    "net_return": ev.btc_vault if is_btc else 0.0,
                    "max_drawdown": ev.btc_vault_dd if is_btc else 0.0,
                }),
            ))  # fmt: skip
            continue
        v = verdicts.get(c.genome_hash)
        if v is None:
            assert fr is not None
            text = (
                f"ecarte par la passe rapide : rang {rank_of[c.genome_hash]} sur {n_rules}, "
                f"{_pct(fr.net_return)} net, drawdown {_pct(fr.max_drawdown)} sur la fenetre de "
                f"selection (top {cfg.top_n} retenu)"
            )
            reason_counts[FAST_PASS_CODE] += 1
            session.add(ArenaResult(
                generation_id=gen.id, genome_id=row.id, sim_pass="fast",
                net_return=fr.net_return, max_drawdown=fr.max_drawdown, n_trades=fr.n_trades,
                score=None, rank=rank_of[c.genome_hash], verdict=VERDICT_KILL,
                eliminated_by=FAST_PASS_CODE, reason=text,
                metrics_json=_dumps({
                    "fast": _fast_dict(fr),
                    "reasons": [{"code": FAST_PASS_CODE, "text": text}],
                    "pairs": list(getattr(c.genome, "pairs", [])),
                    "role": c.role,
                }),
            ))  # fmt: skip
            continue
        codes = sorted({r.code for r in v.reasons})
        reason_counts.update(codes)
        metrics = v.metrics.as_dict()
        metrics.update({
            "fast": _fast_dict(fr) if fr else None,
            "reasons": [{"code": r.code, "text": r.text} for r in v.reasons],
            "reason_codes": codes,
            "equity": ev.equity.get(c.genome_hash),
            "pairs": list(getattr(c.genome, "pairs", [])),
            "role": c.role,
        })  # fmt: skip
        vault = (
            {"state": v.vault_state} | (
                {"net_return": v.vault.net_return, "max_drawdown": v.vault.max_drawdown,
                 "n_trades": v.vault.n_trades, "btc_hold_return": v.vault.btc_hold_return}
                if v.vault is not None else {}
            )
        )  # fmt: skip
        session.add(ArenaResult(
            generation_id=gen.id, genome_id=row.id, sim_pass="fine",
            net_return=v.metrics.net_return, max_drawdown=v.metrics.max_drawdown,
            n_trades=v.metrics.n_trades, score=v.score, rank=rank_of[c.genome_hash],
            verdict=v.verdict, eliminated_by=v.eliminated_by, reason=v.reason_text,
            metrics_json=_dumps(metrics), vault_json=_dumps(vault),
        ))  # fmt: skip

    # statuts de l'etage 1
    in_gen: set[int] = set()
    for c in candidates:
        if c.is_witness:
            continue
        row = rows[c.genome_hash]
        in_gen.add(row.id)
        if row.stage != 1:
            continue
        verdict = verdicts[c.genome_hash].verdict if c.genome_hash in verdicts else VERDICT_KILL
        row.status = "alive" if verdict in (VERDICT_PROMOTE, VERDICT_MUTATE) else "killed"

    # promotion a l'etage 2 : les meilleurs promote encore a l'etage 1 ; une promotion deja
    # ecrite par cette generation (rejeu) compte dans le plafond et n'est pas dupliquee
    already = set(
        session.execute(
            select(ArenaStageEvent.genome_id).where(ArenaStageEvent.generation_id == gen.id)
        ).scalars()
    )
    promoted_rows: list[ArenaGenome] = [r for r in rows.values() if r.id in already]
    cap = max(0, cfg.max_promoted - promoted_same_date(session, gen))
    # un agent retrograde de l'etage 2 (lot 10.10) n'y remonte jamais : seuls ses descendants
    demoted = set(
        session.execute(
            select(ArenaStageEvent.genome_id).where(
                ArenaStageEvent.from_stage == 2, ArenaStageEvent.to_stage == 1
            )
        ).scalars()
    )
    for v in judged:
        if v.verdict != VERDICT_PROMOTE or len(promoted_rows) >= cap:
            continue
        row = rows[v.genome_hash]
        if row.stage != 1 or row.id in already or row.id in demoted:
            continue
        row.stage = 2
        promoted_rows.append(row)
        vault_txt = _pct(v.vault.net_return) if v.vault is not None else "n.d."
        session.add(ArenaStageEvent(
            genome_id=row.id, from_stage=1, to_stage=2, generation_id=gen.id,
            reason=(
                f"promu par la generation {gen.id} : score {_num(v.score)}, "
                f"{_pct(v.metrics.net_return)} net sur les fenetres de test, drawdown "
                f"{_pct(v.metrics.max_drawdown)}, {v.metrics.n_trades} trades, coffre-fort "
                f"{vault_txt}"
            ),
            metrics_json=_dumps({
                "score": v.score, "net_return": v.metrics.net_return,
                "max_drawdown": v.metrics.max_drawdown, "n_trades": v.metrics.n_trades,
                "vault_return": v.vault.net_return if v.vault is not None else None,
            }),
        ))  # fmt: skip

    # parents en mutation et anciens vivants de l'etage 1 absents de la generation
    retired = session.execute(  # type: ignore[attr-defined]
        update(ArenaGenome)
        .where(
            ArenaGenome.stage == 1,
            ArenaGenome.status == "alive",
            ArenaGenome.is_witness.is_(False),
            ArenaGenome.id.not_in(in_gen) if in_gen else ArenaGenome.id.is_not(None),
        )
        .values(status="retired")
    ).rowcount
    session.flush()

    counts = ev.judgement.counts()
    best = judged[0] if judged else None
    return {
        "verdicts": counts,
        "fast_only": len(fast_only),
        "promoted_to_stage2": len(promoted_rows),
        "promoted_ids": [r.id for r in promoted_rows],
        "vault_lineages": len(vault_users),
        "retired": int(retired or 0),
        "reasons": dict(reason_counts.most_common()),
        "btc_hold_test": btc_test,
        "btc_hold_vault": ev.btc_vault,
        "best": (
            {
                "genome_id": rows[best.genome_hash].id,
                "genome_hash": best.genome_hash,
                "verdict": best.verdict,
                "score": best.score,
                "net_return": best.metrics.net_return,
                "max_drawdown": best.metrics.max_drawdown,
                "n_trades": best.metrics.n_trades,
            }
            if best is not None
            else None
        ),
    }


def _num(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


# --- notification -------------------------------------------------------------------------------


def _duration(seconds: float) -> str:
    s = round(seconds)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} h {(s % 3600) // 60:02d} min"


def notify_generation(gen: ArenaGeneration, summary: Mapping[str, Any]) -> None:
    """Resume Discord de la generation (categorie arena). Sortie seulement."""
    from app.core.notify import Notification, page_url, publish

    v = summary.get("verdicts", {})
    best = summary.get("best")
    best_txt = (
        f"#{best['genome_id']} : score {_num(best['score'])}, {_pct(best['net_return'])} net, "
        f"{best['verdict']}"
        if best
        else "aucun"
    )
    fields = {
        "Promus a l'etage 2": str(summary.get("promoted_to_stage2", 0)),
        "Meilleur agent": best_txt,
        "Temoins": (
            f"BTC conserve {_pct(summary.get('btc_hold_test'))} (coffre-fort "
            f"{_pct(summary.get('btc_hold_vault'))}), ne rien faire 0 %"
        ),
        "Duree": (
            f"{_duration(summary.get('durations', {}).get('total', 0.0))}, memoire "
            f"{_num(summary.get('memory_mb', 0.0) / 1000, 1)} Go"
        ),
    }
    publish(
        Notification(
            category="arena",
            severity="info",
            title=f"Arene : generation {gen.id} terminee ({gen.run_date}, tour {gen.round_no})",
            body=(
                f"{gen.population} agents, {gen.fine_pass_size} en passe fine : "
                f"{v.get(VERDICT_PROMOTE, 0)} a promouvoir, {v.get(VERDICT_MUTATE, 0)} en "
                f"mutation, {v.get(VERDICT_KILL, 0) + summary.get('fast_only', 0)} tues."
            ),
            fields=fields,
            url=page_url("/arena/generations"),
            dedup_key=f"arena:generation:{gen.id}",
        )
    )


def notify_failure(gen: ArenaGeneration, error: str) -> None:
    from app.core.notify import Notification, page_url, publish

    publish(
        Notification(
            category="arena",
            severity="warning",
            title=f"Arene : generation {gen.id} en echec ({gen.run_date})",
            body=error[:500],
            url=page_url("/arena/generations"),
            dedup_key=f"arena:generation-failed:{gen.id}",
        )
    )


# --- run ----------------------------------------------------------------------------------------

_RUN_LOCK = threading.Lock()
SessionFactory = Callable[[], Session]


def is_running() -> bool:
    return _RUN_LOCK.locked()


def _default_factory() -> SessionFactory:
    from app.core.db import get_session_factory

    return get_session_factory()


def run_nightly(
    run_date: date | None = None,
    *,
    session_factory: SessionFactory | None = None,
    store: CandleStore | None = None,
    config: NightlyConfig | None = None,
    notify: bool = True,
    signals: SignalStore | None = None,
    funding_reader: FundingReader | None = None,
) -> dict[str, Any]:
    """Tour suivant de la date (ADR-033), idempotent par date et par tour : `already_done` une
    fois `rounds_per_day` tours termines. Renvoie un rapport (statut, id, tour, effectifs).

    `signals` : previsions et sentiment stockes (defaut : meme racine que les bougies).
    `funding_reader` : lecture des taux de funding (defaut : table funding_rates de la base
    du run, en lecture)."""
    if not _RUN_LOCK.acquire(blocking=False):
        log.warning("arena_nightly_busy")
        return {"status": "busy"}
    try:
        return _run(run_date, session_factory, store, config, notify, signals, funding_reader)
    finally:
        _RUN_LOCK.release()


def resolve_config(
    session: Session, config: NightlyConfig | None, base: NightlyConfig | None = None
) -> NightlyConfig:
    """Config effective du run : une config explicite (script, tests) est gardee telle quelle ;
    sinon, les parametres reglables de la version active (lot 10.11, `arena/settings.py`)
    remplacent les defauts de `NightlyConfig`, qui servent de repli sans version en base."""
    if config is not None:
        return config
    from app.arena.settings import apply_to_config, load_nightly_settings

    settings, _ = load_nightly_settings(session)
    return apply_to_config(base or NightlyConfig(), settings)


def _skip(reason: str, **kw: Any) -> dict[str, Any]:
    log.warning("arena_nightly_skipped", reason=reason, **kw)
    return {"status": "skipped", "reason": reason, **kw}


def _run(
    run_date: date | None,
    session_factory: SessionFactory | None,
    store: CandleStore | None,
    config: NightlyConfig | None,
    notify: bool,
    signals: SignalStore | None = None,
    funding_reader: FundingReader | None = None,
) -> dict[str, Any]:
    t_start = time.perf_counter()
    cfg = config or NightlyConfig()
    missing = missing_dependencies()
    if missing:
        return _skip("dependances manquantes", missing=missing)
    factory = session_factory or _default_factory()
    day = run_date or datetime.now(UTC).date()
    key = day.isoformat()

    with factory() as session:
        cfg = resolve_config(session, config, cfg)
        rows = list(
            session.execute(
                select(ArenaGeneration)
                .where(ArenaGeneration.run_date == key)
                .order_by(ArenaGeneration.round_no, ArenaGeneration.id)
            ).scalars()
        )
        done = [g for g in rows if g.status == STATUS_DONE]
        # un tour inacheve (en echec, ou en cours depuis trop longtemps) est repris dans sa ligne
        existing = next((g for g in rows if g.status != STATUS_DONE), None)
        if existing is not None and existing.status == STATUS_RUNNING:
            started = existing.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=UTC)
            if datetime.now(UTC) - started < timedelta(hours=cfg.stale_after_h):
                return _skip("generation du jour deja en cours", generation_id=existing.id)
        if existing is not None:
            round_no = existing.round_no or 1
        else:
            round_no = max((g.round_no or 1 for g in done), default=0) + 1
            if round_no > cfg.rounds_per_day:
                log.info(
                    "arena_nightly_already_done", run_date=key, generation_id=done[-1].id,
                    rounds=len(done), rounds_per_day=cfg.rounds_per_day,
                )  # fmt: skip
                return {
                    "status": "already_done",
                    "generation_id": done[-1].id,
                    "run_date": key,
                    "rounds": len(done),
                    "rounds_per_day": cfg.rounds_per_day,
                }
        params, params_version = load_judge_params(session)
    base_seed = cfg.seed if cfg.seed is not None else int(day.strftime("%Y%m%d"))
    seed = base_seed if round_no == 1 else base_seed * 100 + round_no
    if round_no > 1:  # tours supplementaires : surtout de l'exploration (ADR-033)
        cfg = replace(cfg, offspring_share=cfg.extra_round_offspring_share)
    if cfg.judge_overrides:
        params = JudgeParams.model_validate(
            params.model_dump(mode="python") | dict(cfg.judge_overrides)
        )

    st = store or CandleStore()
    period = data_period(st, day, cfg.lookback_days, cfg.pairs)
    n_pairs = len(period.pairs) if period is not None else 0
    if period is None or n_pairs < cfg.min_pairs:
        return _skip("donnees insuffisantes", pairs=n_pairs, min_pairs=cfg.min_pairs)
    plan = plan_from_params(period.start_ms, period.end_ms, params)
    if not plan.folds or plan.vault is None:
        return _skip("periode trop courte", days=round((period.end_ms - period.start_ms) / DAY_MS))

    windows = {
        "start": period.start_ms,
        "end": period.end_ms,
        "pairs": period.pairs,
        "folds": [
            {"selection": [f.selection.start_ms, f.selection.end_ms],
             "test": [f.test.start_ms, f.test.end_ms]}
            for f in plan.folds
        ],
        "vault": [plan.vault.start_ms, plan.vault.end_ms],
        "params": params.model_dump(mode="json"),
    }  # fmt: skip

    with factory() as session:
        gen = session.get(ArenaGeneration, existing.id) if existing is not None else None
        if gen is None:
            gen = ArenaGeneration(run_date=key, round_no=round_no)
            session.add(gen)
        gen.started_at = datetime.now(UTC)
        gen.finished_at = None
        gen.status = STATUS_RUNNING
        gen.error = None
        gen.seed = seed
        gen.params_version = params_version
        gen.windows_json = _dumps(windows)
        session.commit()
        gen_id = gen.id
    log.info(
        "arena_nightly_start", generation_id=gen_id, run_date=key, round=round_no,
        pairs=period.pairs,
        folds=len(plan.folds), size=cfg.size,
    )  # fmt: skip

    try:
        with factory() as session:
            prev_gen = latest_done_generation(session, before=day, round_no=round_no)
            previous = load_previous(session, prev_gen.id, cfg.fallback_top) if prev_gen else []
            exclude = killed_hashes(session)
            proposals = pending_ai_proposals(session)
        t = time.perf_counter()
        market = load_market_window(st, period.pairs, period.start_ms, period.end_ms)
        t_load = time.perf_counter() - t
        t = time.perf_counter()
        sig = signals or SignalStore(st.root)
        funding = load_funding(factory, period, cfg, funding_reader)
        # LightGBM d'abord (reentraine sur les folds du jour), puis toutes les series ; sans
        # reentrainement cette nuit, ses previsions d'un autre decoupage ne sont pas lues
        catalog = load_externals(factory, sig, period, cfg, funding, skip={LGBM_KEY})
        t_externals = time.perf_counter() - t
        t = time.perf_counter()
        lgbm_report = run_lgbm_step(factory, market, plan, sig, catalog, cfg)
        t_lgbm = time.perf_counter() - t
        if lgbm_report is not None:
            t = time.perf_counter()
            catalog = load_externals(factory, sig, period, cfg, funding)
            t_externals += time.perf_counter() - t
        log.info("arena_nightly_externals", generation_id=gen_id, **catalog.summary())
        t = time.perf_counter()
        comp = compose_generation(
            previous, cfg.size, seed, period.pairs, cfg, [p.genome for p in proposals], exclude,
            catalog,
        )  # fmt: skip
        rule_cands = [c for c in comp.candidates if not c.is_witness]
        with factory() as session:
            prior_trials = count_prior_trials(session, gen_id)
            seen_before = prior_trial_hashes(session, [c.genome_hash for c in rule_cands], gen_id)
            spent = consumed_lineages(
                session,
                {lin for c in rule_cands for lin in c.vault_lineages},
                plan.vault,
                gen_id,
                params.vault_cooldown_days,
            )
        vault_blocked = {c.genome_hash for c in rule_cands if spent & set(c.vault_lineages)}
        t_compose = time.perf_counter() - t
        log.info(
            "arena_nightly_composed", generation_id=gen_id, basis=comp.basis,
            previous_generation=prev_gen.id if prev_gen else None, counts=comp.counts,
            bars=len(market),
        )  # fmt: skip
        ev = evaluate_population(
            comp.candidates, market, plan, params, cfg, seed,
            prior_trials=prior_trials, seen_before=seen_before, vault_consumed=vault_blocked,
            externals=catalog.externals,
            uplift_models=uplift_models(catalog) if cfg.uplift else (),
        )  # fmt: skip
        del market
        gc.collect()

        t = time.perf_counter()
        with factory() as session:
            gen = session.get(ArenaGeneration, gen_id)
            assert gen is not None
            report = persist_generation(session, gen, comp.candidates, ev, cfg)
            ai_queue = apply_ai_proposals(
                session,
                gen.id,
                proposals,
                {c.genome_hash for c in comp.candidates if c.role == ORIGIN_AI},
            )
            models_retired = record_uplift(session, gen.id, key, ev.uplift, cfg.retire_after)
            durations = {
                "externals": t_externals,
                "lgbm": t_lgbm,
                "compose": t_compose,
                "load": t_load,
                **ev.durations,
                "persist": time.perf_counter() - t,
                "total": time.perf_counter() - t_start,
            }
            counts = report["verdicts"]
            summary = {
                **report,
                "round": round_no,
                "rounds_per_day": cfg.rounds_per_day,
                "basis": comp.basis,
                "previous_generation_id": prev_gen.id if prev_gen else None,
                "composition": comp.counts,
                "pairs": period.pairs,
                "durations": {k: round(v, 2) for k, v in durations.items()},
                "memory_mb": round(peak_memory_mb(), 1),
                "pbo": ev.judgement.pbo,
                "n_trials": ev.judgement.n_trials,
                "n_trials_prior": prior_trials,
                "n_trials_generation": ev.n_trials_generation,
                "vault_consumed": len(vault_blocked),
                "vault_consumed_fine": ev.vault_consumed,
                "lineages_vault_consumed": len(spent),
                "neighbors_simulated": ev.neighbors_simulated,
                "vault_evaluated": len(ev.vault),
                "regimes_share": ev.regimes_share,
                "ai_proposals": ai_queue,
                "externals": externals_report(catalog, comp.candidates, ev),
                "lgbm": lgbm_report,
                "uplift": ev.uplift,
                "models_retired": models_retired,
            }
            gen.status = STATUS_DONE
            gen.finished_at = datetime.now(UTC)
            gen.population = sum(1 for c in comp.candidates if not c.is_witness)
            gen.fine_pass_size = len(ev.fine)
            gen.survivors = counts[VERDICT_PROMOTE] + counts[VERDICT_MUTATE]
            gen.promoted = counts[VERDICT_PROMOTE]
            gen.fast_pass_s = round(ev.durations["fast"], 2)
            gen.fine_pass_s = round(ev.durations["fine"], 2)
            gen.summary_json = _dumps(summary)
            session.commit()
            log.info(
                "arena_nightly_done", generation_id=gen_id, run_date=key,
                population=gen.population, fine=gen.fine_pass_size, verdicts=counts,
                promoted_to_stage2=report["promoted_to_stage2"], best=report["best"],
                seconds=summary["durations"], memory_mb=summary["memory_mb"],
            )  # fmt: skip
            if notify:
                notify_generation(gen, summary)
            result = {
                "status": STATUS_DONE,
                "generation_id": gen_id,
                "run_date": key,
                "round": round_no,
                "population": gen.population,
                "fine_pass": gen.fine_pass_size,
                "verdicts": counts,
                "promoted_to_stage2": report["promoted_to_stage2"],
                "seconds": summary["durations"]["total"],
                "memory_mb": summary["memory_mb"],
            }
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"[:2000]
        log.exception("arena_nightly_failed", generation_id=gen_id, error=error[:300])
        with factory() as session:
            gen = session.get(ArenaGeneration, gen_id)
            if gen is not None:
                gen.status = STATUS_FAILED
                gen.finished_at = datetime.now(UTC)
                gen.error = error
                gen.summary_json = _dumps(
                    {
                        "memory_mb": round(peak_memory_mb(), 1),
                        "seconds": round(time.perf_counter() - t_start, 1),
                    }
                )
                session.commit()
                if notify:
                    notify_failure(gen, error)
        raise
    if cfg.ai_engine:
        result["ai_engine"] = run_ai_engine_after(factory, gen_id)
    return result


def run_ai_engine_after(factory: SessionFactory, generation_id: int) -> dict[str, Any]:
    """AI-Engine sur la generation qui vient de se terminer (memoire des hypotheses, explication,
    file de la nuit suivante). Un echec est journalise et n'affecte pas la generation."""
    try:
        from app.agents.arena_engine import after_generation

        return after_generation(generation_id, session_factory=factory)
    except Exception as exc:  # noqa: BLE001
        log.warning("arena_ai_engine_failed", generation_id=generation_id, error=str(exc)[:300])
        return {"status": "failed", "error": str(exc)[:300]}


def start_in_background(**kwargs: Any) -> threading.Thread | None:
    """Lance `run_nightly` dans un thread ; None si un run est deja en cours."""
    if is_running():
        return None

    def target() -> None:
        # erreur deja journalisee et stockee dans la generation
        with contextlib.suppress(Exception):
            run_nightly(**kwargs)

    thread = threading.Thread(target=target, name="arena-nightly", daemon=True)
    thread.start()
    return thread
