# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AI Arena (ADR-031) : routes /arena, separees des trois autres applications."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.arena.describe import POSITIVE_CODES, REASON_LABELS
from app.arena.witnesses import WITNESSES, witness_family
from app.core.db import get_db
from app.models import ArenaGeneration, ArenaGenome, ArenaResult, ArenaStageEvent
from app.models.arena import ALIVE_STATUSES

router = APIRouter(prefix="/arena", tags=["arena"])


class StagesOut(BaseModel):
    historical: int
    paper: int
    live: int


class GenerationOut(BaseModel):
    id: int
    run_date: str | None = None
    round_no: int = 1  # tour dans la date (ADR-033)
    started_at: datetime
    finished_at: datetime | None
    status: str
    population: int
    survivors: int


class WitnessOut(BaseModel):
    key: str
    label: str
    return_net: float | None


class DataStatusOut(BaseModel):
    status: str  # vide | partiel | à jour | en retard (affiche tel quel par le frontend)
    pairs: int
    first_ts: datetime | None
    last_ts: datetime | None


class OverviewOut(BaseModel):
    stages: StagesOut
    last_generation: GenerationOut | None
    witnesses: list[WitnessOut]
    data: DataStatusOut
    live_locked: bool
    rounds_today: int = 0  # tours termines aujourd'hui (UTC)
    rounds_per_day: int = 1  # plafond de tours par date (ADR-033)


def _stage_counts(db: Session) -> StagesOut:
    rows = db.execute(
        select(ArenaGenome.stage, func.count())
        .where(ArenaGenome.status.in_(ALIVE_STATUSES), ArenaGenome.is_witness.is_(False))
        .group_by(ArenaGenome.stage)
    ).all()
    counts = {int(stage): int(n) for stage, n in rows}
    return StagesOut(historical=counts.get(1, 0), paper=counts.get(2, 0), live=counts.get(3, 0))


def _witnesses(db: Session, generation_id: int | None) -> list[WitnessOut]:
    returns: dict[str, float | None] = {}
    if generation_id is not None:
        rows = db.execute(
            select(ArenaGenome.family, ArenaResult.net_return)
            .join(ArenaResult, ArenaResult.genome_id == ArenaGenome.id)
            .where(ArenaResult.generation_id == generation_id, ArenaGenome.is_witness.is_(True))
        ).all()
        returns = {str(family): net for family, net in rows}
    return [
        WitnessOut(key=key, label=label, return_net=returns.get(witness_family(key)))
        for key, label in WITNESSES
    ]


class GapOut(BaseModel):
    start: datetime
    end: datetime
    minutes: int


class PairCoverageOut(BaseModel):
    pair: str
    first_ts: datetime | None
    last_ts: datetime | None
    rows: int
    expected_rows: int
    missing_minutes: int
    n_gaps: int
    largest_gaps: list[GapOut]
    lag_s: float | None
    fresh: bool


class CoverageOut(BaseModel):
    generated_at: datetime
    status: str  # vide | partiel | à jour | en retard | indisponible
    expected_pairs: int
    stale_after_s: float
    pairs: list[PairCoverageOut]


def candle_store() -> Any:
    """Store des bougies minute ; None si numpy manque (image Docker a reconstruire)."""
    try:
        from app.arena.store import CandleStore
    except ImportError:
        return None
    return CandleStore()


def _dt(ts_ms: int | None) -> datetime | None:
    return None if ts_ms is None else datetime.fromtimestamp(ts_ms / 1000, tz=UTC)


def _coverage(store: Any, now: datetime) -> CoverageOut:
    from app.arena.store import STALE_AFTER_S, data_status
    from app.arena.universe import arena_pairs

    now_ms = int(now.timestamp() * 1000)
    pairs = arena_pairs()
    out: list[PairCoverageOut] = []
    for pair in pairs:
        cov = store.coverage(pair, now_ms)
        largest = sorted(cov.gaps, key=lambda g: -g.minutes)[:10]
        out.append(
            PairCoverageOut(
                pair=pair,
                first_ts=_dt(cov.first_ts),
                last_ts=_dt(cov.last_ts),
                rows=cov.rows,
                expected_rows=cov.expected_rows,
                missing_minutes=cov.missing_minutes,
                n_gaps=len(cov.gaps),
                largest_gaps=[
                    GapOut(start=_dt(g.start_ms), end=_dt(g.end_ms), minutes=g.minutes)
                    for g in largest
                ],
                lag_s=cov.lag_s,
                fresh=cov.lag_s is not None and cov.lag_s <= STALE_AFTER_S,
            )
        )
    return CoverageOut(
        generated_at=now,
        status=data_status([c.lag_s for c in out], expected_pairs=len(pairs)),
        expected_pairs=len(pairs),
        stale_after_s=STALE_AFTER_S,
        pairs=out,
    )


def _unavailable(now: datetime) -> CoverageOut:
    from app.arena.universe import arena_pairs

    return CoverageOut(
        generated_at=now,
        status="indisponible",
        expected_pairs=len(arena_pairs()),
        stale_after_s=0.0,
        pairs=[],
    )


def _data_status(store: Any) -> DataStatusOut:
    if store is None:
        return DataStatusOut(status="indisponible", pairs=0, first_ts=None, last_ts=None)
    cov = _coverage(store, datetime.now(UTC))
    known = [p for p in cov.pairs if p.rows > 0]
    firsts = [p.first_ts for p in known if p.first_ts is not None]
    lasts = [p.last_ts for p in known if p.last_ts is not None]
    return DataStatusOut(
        status=cov.status,
        pairs=len(known),
        first_ts=min(firsts) if firsts else None,
        last_ts=max(lasts) if lasts else None,
    )


@router.get("/overview", response_model=OverviewOut)
def overview(db: Session = Depends(get_db), store: Any = Depends(candle_store)) -> OverviewOut:
    gen = db.execute(
        select(ArenaGeneration).order_by(ArenaGeneration.id.desc()).limit(1)
    ).scalar_one_or_none()
    last = (
        GenerationOut(
            id=gen.id,
            run_date=gen.run_date,
            round_no=gen.round_no or 1,
            started_at=gen.started_at,
            finished_at=gen.finished_at,
            status=gen.status,
            population=gen.population,
            survivors=gen.survivors,
        )
        if gen is not None
        else None
    )
    return OverviewOut(
        stages=_stage_counts(db),
        last_generation=last,
        # temoins de la derniere generation terminee (une generation en cours n'en a pas)
        witnesses=_witnesses(db, _latest_done_id(db)),
        data=_data_status(store),
        # etage 3 bloque tant que le proprietaire n'a pas signe ADR-031 (aucun code live)
        live_locked=not _live_active(db),
        rounds_today=_rounds_done(db, datetime.now(UTC).date().isoformat()),
        rounds_per_day=_rounds_per_day(db),
    )


def _rounds_done(db: Session, run_date: str) -> int:
    return int(
        db.execute(
            select(func.count()).where(
                ArenaGeneration.run_date == run_date, ArenaGeneration.status == "done"
            )
        ).scalar_one()
    )


def _rounds_per_day(db: Session) -> int:
    """Plafond de tours par date (reglage `nightly.rounds_per_day`, ADR-033) ; 1 sans numpy."""
    try:
        from app.arena.settings import load_nightly_settings
    except ImportError:
        return 1
    settings, _ = load_nightly_settings(db)
    return settings.rounds_per_day


@router.get("/data/coverage", response_model=CoverageOut)
def data_coverage(store: Any = Depends(candle_store)) -> CoverageOut:
    """Couverture et fraicheur des bougies 1 minute par paire de l'univers."""
    now = datetime.now(UTC)
    return _unavailable(now) if store is None else _coverage(store, now)


# --- generations, classement, fiche agent (lot 10.7) --------------------------------------------


def _loads(raw: str | None) -> Any:
    try:
        return json.loads(raw or "null")
    except ValueError:
        return None


def _iso_ms(ts_ms: Any) -> datetime | None:
    return _dt(int(ts_ms)) if isinstance(ts_ms, int | float) else None


def _span(raw: Any) -> list[datetime | None]:
    return [_iso_ms(x) for x in raw] if isinstance(raw, list) else []


def _latest_done_id(db: Session) -> int | None:
    gen = _latest_done(db)
    return gen.id if gen is not None else None


def _latest_done(db: Session) -> ArenaGeneration | None:
    return db.execute(
        select(ArenaGeneration)
        .where(ArenaGeneration.status == "done")
        .order_by(ArenaGeneration.id.desc())
        .limit(1)
    ).scalar_one_or_none()


class GenerationSummaryOut(BaseModel):
    id: int
    run_date: str | None
    round_no: int  # tour dans la date (ADR-033)
    started_at: datetime
    finished_at: datetime | None
    status: str  # running | done | failed
    population: int  # agents hors temoins
    fine_pass_size: int
    survivors: int  # promote + mutate
    promoted: int  # verdicts promote
    promoted_to_stage2: int  # passes a l'etage 2 par cette generation
    verdicts: dict[str, int]  # promote, mutate, kill (passe fine)
    fast_only: int  # arretes a la passe rapide (comptes comme tues)
    durations_s: dict[str, float]  # compose, load, fast, fine, judge_first, ..., total
    memory_mb: float | None
    params_version: int
    best_score: float | None
    error: str | None


class GenerationsPageOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[GenerationSummaryOut]


class ReasonCountOut(BaseModel):
    code: str
    label: str
    count: int


class GenerationWitnessOut(BaseModel):
    key: str
    label: str
    return_net: float | None  # fenetres de test chainees (fraction)
    vault_return: float | None  # coffre-fort (fraction)


class FoldOut(BaseModel):
    selection: list[datetime | None]
    test: list[datetime | None]


class WindowsOut(BaseModel):
    start: datetime | None
    end: datetime | None
    pairs: list[str]
    folds: list[FoldOut]
    vault: list[datetime | None]


class BestAgentOut(BaseModel):
    genome_id: int
    verdict: str
    score: float
    net_return: float
    max_drawdown: float
    n_trades: int


class GenerationDetailOut(GenerationSummaryOut):
    seed: int
    basis: str | None  # survivors | top_score | none
    previous_generation_id: int | None
    composition: dict[str, int]  # survivor, mutation, crossover, seed, ai_engine, witness
    top_reasons: list[ReasonCountOut]
    witnesses: list[GenerationWitnessOut]
    best: BestAgentOut | None
    pbo: float | None
    windows: WindowsOut | None
    summary: dict[str, Any]


def _summary_out(gen: ArenaGeneration) -> GenerationSummaryOut:
    s = _loads(gen.summary_json)
    s = s if isinstance(s, dict) else {}
    best = s.get("best") if isinstance(s.get("best"), dict) else None
    return GenerationSummaryOut(
        id=gen.id,
        run_date=gen.run_date,
        round_no=gen.round_no or 1,
        started_at=gen.started_at,
        finished_at=gen.finished_at,
        status=gen.status,
        population=gen.population,
        fine_pass_size=gen.fine_pass_size,
        survivors=gen.survivors,
        promoted=gen.promoted,
        promoted_to_stage2=int(s.get("promoted_to_stage2") or 0),
        verdicts={k: int(v) for k, v in (s.get("verdicts") or {}).items()},
        fast_only=int(s.get("fast_only") or 0),
        durations_s={k: float(v) for k, v in (s.get("durations") or {}).items()},
        memory_mb=s.get("memory_mb"),
        params_version=gen.params_version,
        best_score=best.get("score") if best else None,
        error=gen.error,
    )


@router.get("/generations", response_model=GenerationsPageOut)
def generations(
    db: Session = Depends(get_db),
    limit: int = Query(30, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> GenerationsPageOut:
    """Generations de l'etage 1, de la plus recente a la plus ancienne."""
    total = int(db.execute(select(func.count()).select_from(ArenaGeneration)).scalar_one())
    rows = db.execute(
        select(ArenaGeneration).order_by(ArenaGeneration.id.desc()).limit(limit).offset(offset)
    ).scalars()
    return GenerationsPageOut(
        total=total, limit=limit, offset=offset, items=[_summary_out(g) for g in rows]
    )


@router.get("/generations/{generation_id}", response_model=GenerationDetailOut)
def generation_detail(generation_id: int, db: Session = Depends(get_db)) -> GenerationDetailOut:
    gen = db.get(ArenaGeneration, generation_id)
    if gen is None:
        raise HTTPException(404, "generation inconnue")
    base = _summary_out(gen)
    s = _loads(gen.summary_json)
    s = s if isinstance(s, dict) else {}
    reasons = [
        ReasonCountOut(code=code, label=REASON_LABELS.get(code, code), count=int(n))
        for code, n in sorted((s.get("reasons") or {}).items(), key=lambda kv: -int(kv[1]))
        if code not in POSITIVE_CODES
    ]
    rows = db.execute(
        select(ArenaGenome.family, ArenaResult.net_return, ArenaResult.vault_json)
        .join(ArenaResult, ArenaResult.genome_id == ArenaGenome.id)
        .where(ArenaResult.generation_id == gen.id, ArenaGenome.is_witness.is_(True))
    ).all()
    by_family = {str(f): (net, _loads(v) or {}) for f, net, v in rows}
    witnesses = []
    for key, label in WITNESSES:
        net, vault = by_family.get(witness_family(key), (None, {}))
        witnesses.append(
            GenerationWitnessOut(
                key=key, label=label, return_net=net, vault_return=vault.get("net_return")
            )
        )
    w = _loads(gen.windows_json)
    windows = (
        WindowsOut(
            start=_iso_ms(w.get("start")),
            end=_iso_ms(w.get("end")),
            pairs=list(w.get("pairs") or []),
            folds=[
                FoldOut(selection=_span(f.get("selection")), test=_span(f.get("test")))
                for f in w.get("folds") or []
            ],
            vault=_span(w.get("vault")),
        )
        if isinstance(w, dict) and w
        else None
    )
    best = s.get("best") if isinstance(s.get("best"), dict) else None
    return GenerationDetailOut(
        **base.model_dump(),
        seed=gen.seed,
        basis=s.get("basis"),
        previous_generation_id=s.get("previous_generation_id"),
        composition={k: int(v) for k, v in (s.get("composition") or {}).items()},
        top_reasons=reasons[:10],
        witnesses=witnesses,
        best=BestAgentOut.model_validate(best) if best else None,
        pbo=s.get("pbo"),
        windows=windows,
        summary=s,
    )


class RankingItemOut(BaseModel):
    rank: int | None
    genome_id: int
    genome_hash: str
    label: str
    family: str
    origin: str  # seed | mutation | crossover | ai_engine
    stage: int  # etage courant
    status: str  # alive | killed | retired
    verdict: str | None  # promote | mutate | kill
    score: float | None  # vide pour un agent arrete a la passe rapide
    reasons: list[str]  # motifs principaux (3 au plus)
    net_return: float | None  # fraction, frais inclus
    max_drawdown: float | None  # fraction <= 0
    n_trades: int | None
    pairs: list[str]
    sim_pass: str  # fine | fast
    generation_id: int


class RankingOut(BaseModel):
    generation_id: int | None
    total: int
    items: list[RankingItemOut]


def _reasons_of(res: ArenaResult, metrics: dict[str, Any], k: int = 3) -> list[str]:
    items = metrics.get("reasons")
    if isinstance(items, list) and items:
        return [str(r.get("text", "")) for r in items[:k] if isinstance(r, dict)]
    return [x for x in (res.reason or "").split(" ; ") if x][:k]


def _pairs_of(genome: ArenaGenome) -> list[str]:
    data = _loads(genome.genome_json)
    return list(data.get("pairs") or []) if isinstance(data, dict) else []


@router.get("/ranking", response_model=RankingOut)
def ranking(
    db: Session = Depends(get_db),
    stage: int | None = Query(None, ge=1, le=3),
    verdict: str | None = Query(None, pattern="^(promote|mutate|kill)$"),
    generation: int | None = Query(None, ge=1),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> RankingOut:
    """Agents d'une generation (par defaut la derniere terminee), classes par rang."""
    gen_id = generation
    if gen_id is None:
        last = _latest_done(db)
        if last is None:
            return RankingOut(generation_id=None, total=0, items=[])
        gen_id = last.id
    filters = [ArenaResult.generation_id == gen_id, ArenaGenome.is_witness.is_(False)]
    if stage is not None:
        filters.append(ArenaGenome.stage == stage)
    if verdict is not None:
        filters.append(ArenaResult.verdict == verdict)
    base = (
        select(ArenaResult, ArenaGenome)
        .join(ArenaGenome, ArenaGenome.id == ArenaResult.genome_id)
        .where(*filters)
    )
    total = int(db.execute(select(func.count()).select_from(base.subquery())).scalar_one())
    rows = db.execute(
        base.order_by(ArenaResult.rank.is_(None), ArenaResult.rank, ArenaResult.id)
        .limit(limit)
        .offset(offset)
    ).all()
    items = []
    for res, g in rows:
        metrics = _loads(res.metrics_json)
        metrics = metrics if isinstance(metrics, dict) else {}
        items.append(
            RankingItemOut(
                rank=res.rank,
                genome_id=g.id,
                genome_hash=g.genome_hash,
                label=g.label,
                family=g.family,
                origin=g.origin,
                stage=g.stage,
                status=g.status,
                verdict=res.verdict,
                score=res.score,
                reasons=_reasons_of(res, metrics),
                net_return=res.net_return,
                max_drawdown=res.max_drawdown,
                n_trades=res.n_trades,
                pairs=_pairs_of(g),
                sim_pass=res.sim_pass,
                generation_id=res.generation_id,
            )
        )
    return RankingOut(generation_id=gen_id, total=total, items=items)


class AgentResultOut(BaseModel):
    generation_id: int
    run_date: str | None
    sim_pass: str
    verdict: str | None
    score: float | None
    rank: int | None
    net_return: float | None
    max_drawdown: float | None
    n_trades: int | None
    reasons: list[str]  # tous les motifs
    vault: dict[str, Any]  # state, net_return, max_drawdown, n_trades, btc_hold_return


class StageEventOut(BaseModel):
    ts: datetime
    from_stage: int | None
    to_stage: int
    generation_id: int | None
    reason: str


class EquityPointOut(BaseModel):
    ts: datetime
    equity: float  # base 1 au debut de la premiere fenetre de test


class EquityCurveOut(BaseModel):
    generation_id: int
    points: list[EquityPointOut]


class AgentOut(BaseModel):
    id: int
    genome_hash: str
    genome: dict[str, Any]
    summary_fr: str
    label: str
    family: str
    origin: str
    parents: list[int]
    models: list[str]
    is_witness: bool
    status: str
    stage: int
    pairs: list[str]
    created_at: datetime
    birth_generation_id: int | None
    metrics: dict[str, Any] | None  # dernier passage fin, sans la courbe
    results: list[AgentResultOut]  # de la generation la plus recente a la plus ancienne
    stages: list[StageEventOut]
    equity_curve: EquityCurveOut | None


def _equity_out(generation_id: int, raw: Any) -> EquityCurveOut | None:
    if not isinstance(raw, dict):
        return None
    ts, values = raw.get("ts") or [], raw.get("v") or []
    points = [
        EquityPointOut(ts=_dt(int(t)), equity=float(v))  # type: ignore[arg-type]
        for t, v in zip(ts, values, strict=False)
        if v is not None
    ]
    return EquityCurveOut(generation_id=generation_id, points=points)


@router.get("/agents/{genome_id}", response_model=AgentOut)
def agent_detail(genome_id: int, db: Session = Depends(get_db)) -> AgentOut:
    from app.arena.describe import describe_genome
    from app.arena.genome import validate_genome

    g = db.get(ArenaGenome, genome_id)
    if g is None:
        raise HTTPException(404, "agent inconnu")
    data = _loads(g.genome_json)
    data = data if isinstance(data, dict) else {}
    parsed, problems = validate_genome(data)
    summary = describe_genome(parsed) if parsed is not None else "; ".join(problems)
    rows = db.execute(
        select(ArenaResult, ArenaGeneration.run_date)
        .join(ArenaGeneration, ArenaGeneration.id == ArenaResult.generation_id)
        .where(ArenaResult.genome_id == g.id)
        .order_by(ArenaResult.generation_id.desc())
    ).all()
    results: list[AgentResultOut] = []
    metrics: dict[str, Any] | None = None
    curve: EquityCurveOut | None = None
    for res, run_date in rows:
        m = _loads(res.metrics_json)
        m = m if isinstance(m, dict) else {}
        vault = _loads(res.vault_json)
        results.append(
            AgentResultOut(
                generation_id=res.generation_id,
                run_date=run_date,
                sim_pass=res.sim_pass,
                verdict=res.verdict,
                score=res.score,
                rank=res.rank,
                net_return=res.net_return,
                max_drawdown=res.max_drawdown,
                n_trades=res.n_trades,
                reasons=_reasons_of(res, m, k=50),
                vault=vault if isinstance(vault, dict) else {},
            )
        )
        if metrics is None and res.sim_pass == "fine":
            curve = _equity_out(res.generation_id, m.get("equity"))
            metrics = {k: v for k, v in m.items() if k != "equity"}
    events = db.execute(
        select(ArenaStageEvent)
        .where(ArenaStageEvent.genome_id == g.id)
        .order_by(ArenaStageEvent.ts, ArenaStageEvent.id)
    ).scalars()
    parents = _loads(g.parents_json)
    models = _loads(g.models_json)
    return AgentOut(
        id=g.id,
        genome_hash=g.genome_hash,
        genome=data,
        summary_fr=summary,
        label=g.label,
        family=g.family,
        origin=g.origin,
        parents=[int(x) for x in parents] if isinstance(parents, list) else [],
        models=[str(x) for x in models] if isinstance(models, list) else [],
        is_witness=g.is_witness,
        status=g.status,
        stage=g.stage,
        pairs=list(data.get("pairs") or []),
        created_at=g.created_at,
        birth_generation_id=g.birth_generation_id,
        metrics=metrics,
        results=results,
        stages=[
            StageEventOut(
                ts=e.ts,
                from_stage=e.from_stage,
                to_stage=e.to_stage,
                generation_id=e.generation_id,
                reason=e.reason,
            )
            for e in events
        ],
        equity_curve=curve,
    )


class RunStartedOut(BaseModel):
    started: bool
    run_date: str
    round_no: int  # tour lance (ADR-033)


@router.post("/generations/run", response_model=RunStartedOut, status_code=202)
def run_generation(
    db: Session = Depends(get_db), store: Any = Depends(candle_store)
) -> RunStartedOut:
    """Lance le tour suivant du jour en arriere-plan (meme traitement que le job de 02:15 UTC),
    tant que le plafond `rounds_per_day` n'est pas atteint (ADR-033)."""
    try:
        from app.arena import nightly
    except ImportError as exc:
        raise HTTPException(503, "numpy absent : reconstruire l'image du backend") from exc
    today = datetime.now(UTC).date()
    if nightly.is_running():
        raise HTTPException(409, "un run de l'arene est deja en cours")
    done = _rounds_done(db, today.isoformat())
    per_day = _rounds_per_day(db)
    if done >= per_day:
        raise HTTPException(
            409, f"les {per_day} tours du jour sont deja faits (reglage rounds_per_day)"
        )
    if nightly.start_in_background(run_date=today, store=store) is None:
        raise HTTPException(409, "un run de l'arene est deja en cours")
    return RunStartedOut(started=True, run_date=today.isoformat(), round_no=done + 1)


# --- zoo de modeles (lot 10.3) ---------------------------------------------------------


class UpliftOut(BaseModel):
    """Preuve d'apport (lot 10.8) : agents avec le modele contre jumeaux sans lui."""

    generations: int  # generations mesurees
    mean_score_delta: float | None  # moyenne des ecarts de score par generation
    mean_return_delta: float | None  # idem, rendement net (fraction : 0.0125 = +1,25 %)
    last: float | None  # ecart de score de la derniere generation mesuree


class ModelOut(BaseModel):
    key: str
    family: str
    kind: str  # forecast | sentiment
    repo_id: str
    url: str
    version: str
    license: str
    description: str
    training_cutoff: datetime | None
    training_cutoff_source: str
    cutoff_kind: str  # documented | upper_bound | unknown
    max_stage: int  # 2 si la date de fin d'entrainement est inconnue (ADR-031)
    status: str  # candidate | active | retired
    weights_ready: bool
    n_forecasts: int
    n_series: int  # paires (prevision) ou actifs (sentiment) couverts
    first_forecast_ts: datetime | None
    last_forecast_ts: datetime | None
    uplift: UpliftOut | None = None


def _uplift_of(row: Any) -> UpliftOut | None:
    from app.arena.uplift import uplift_view

    if row is None:
        return None
    try:
        data = json.loads(row.contribution_json or "{}")
    except ValueError:
        return None
    view = uplift_view(data if isinstance(data, dict) else None)
    return UpliftOut(**view) if view is not None else None


def _cutoff_of(info: Any, row: Any) -> datetime | None:
    """Fin d'entrainement : celle du registre ; pour un modele entraine en fenetres glissantes
    (LightGBM), celle du dernier entrainement, en base."""
    if info.cutoff.kind == "walk_forward":
        return row.training_cutoff if row is not None else None
    at: datetime | None = info.cutoff.at
    return at


def _cutoff_source_of(info: Any, row: Any) -> str:
    if info.cutoff.kind == "walk_forward" and row is not None and row.training_cutoff_source:
        return str(row.training_cutoff_source)
    return str(info.cutoff.source)


def signal_store() -> Any:
    """Store des previsions ; None si numpy manque (image Docker a reconstruire)."""
    try:
        from app.arena.signals import SignalStore
    except ImportError:
        return None
    return SignalStore()


@router.get("/models", response_model=list[ModelOut])
def list_models(
    db: Session = Depends(get_db), signals: Any = Depends(signal_store)
) -> list[ModelOut]:
    """Zoo de modeles : date de fin d'entrainement sourcee, statut, previsions stockees.
    Lecture seule : la table arena_models est alignee par le job arena_forecasts."""
    from app.arena.models.registry import MODELS, weights_ready
    from app.core.config import get_settings
    from app.models import ArenaModel

    db_rows = {m.key: m for m in db.execute(select(ArenaModel)).scalars()}
    statuses = {k: m.status for k, m in db_rows.items()}
    # racine des signaux = <data_dir>/arena
    data_dir = signals.root.parent if signals is not None else get_settings().data_dir
    out: list[ModelOut] = []
    for info in MODELS:
        rows, first, last, n_series = (
            signals.stats(info.key) if signals is not None else (0, None, None, 0)
        )
        out.append(
            ModelOut(
                key=info.key,
                family=info.family,
                kind=info.kind,
                repo_id=info.repo_id,
                url=info.url,
                version=info.version,
                license=info.license,
                description=info.description,
                training_cutoff=_cutoff_of(info, db_rows.get(info.key)),
                training_cutoff_source=_cutoff_source_of(info, db_rows.get(info.key)),
                cutoff_kind=info.cutoff.kind,
                max_stage=2 if info.cutoff.kind == "unknown" else 3,
                status=statuses.get(info.key, info.default_status),
                weights_ready=weights_ready(info, data_dir),
                n_forecasts=rows,
                n_series=n_series,
                first_forecast_ts=_dt(first),
                last_forecast_ts=_dt(last),
                uplift=_uplift_of(db_rows.get(info.key)),
            )
        )
    return out


# --- etage 2, Fake Engine de l'arene (lot 10.10) ------------------------------------------------


class PaperCriterionOut(BaseModel):
    code: str  # days | trades | degradation | drawdown | net_gain | witnesses
    label: str
    ok: bool
    value: float | None
    target: float | None
    detail: str


class PaperDegradationOut(BaseModel):
    passed: bool
    metric: str  # return | sharpe
    ratio: float | None  # papier / attendu
    expected: float | None
    actual: float | None
    detail: str


class PaperBacktestOut(BaseModel):
    net_return: float | None  # fenetres de test chainees de la generation qui l'a promu
    days: float | None
    sharpe: float | None
    generation_id: int | None


class PaperAgentOut(BaseModel):
    genome_id: int
    label: str
    family: str
    pairs: list[str]
    status: str  # alive | ready_for_live (etage 2) ; retired apres une retrogradation
    stage: int
    promoted_at: datetime | None
    days_at_stage2: float  # depuis la promotion
    book_id: int | None
    book_status: str | None  # running | closed
    opened_at: datetime | None  # debut de la periode papier
    last_tick_at: datetime | None  # cloture de la derniere bougie traitee
    days: float  # periode papier traitee
    initial_usd: float
    equity_usd: float
    net_return: float  # equite marquee au marche, frais inclus
    max_drawdown: float
    n_trades: int  # trades clotures
    required_trades: int  # trades exiges pour cet agent (ADR-036)
    open_positions: int
    sharpe: float | None
    btc_hold_return: float | None
    backtest: PaperBacktestOut
    eligible: bool
    criteria: list[PaperCriterionOut]
    degradation: PaperDegradationOut
    ready_for_live: bool  # criteres de l'etage 3 remplis ; promotion si l'interrupteur est actif
    ready_at: datetime | None


class PaperParamsOut(BaseModel):
    min_days: float
    min_trades: int  # plafond des trades exiges
    min_trades_relative: bool  # trades exiges au rythme de l'agent (ADR-036)
    min_trades_floor: int
    degradation_min: float
    degradation_metric: str
    max_days: float
    initial_usd: float
    max_drawdown: float  # drawdown maximal du juge
    promotion_day: str  # lundi
    promotion_hour_utc: int


class PaperOverviewOut(BaseModel):
    count: int
    ready: int
    agents: list[PaperAgentOut]
    params: PaperParamsOut
    next_review_at: datetime
    stage3_locked: bool  # toujours vrai tant que le proprietaire n'a pas signe


class PaperOrderOut(BaseModel):
    id: int
    ts: datetime
    pair: str
    side: str
    order_type: str
    post_only: bool
    qty: float
    limit_price: float | None
    status: str  # open | filled | cancelled | rejected
    filled_qty: float
    reason: str  # entry, signal, stop, take_profit, max_hold, expired, rejected...
    closed_at: datetime | None
    inputs: dict[str, Any]


class PaperFillOut(BaseModel):
    id: int
    order_id: int
    ts: datetime
    pair: str
    side: str
    qty: float
    price: float
    fee_usd: float
    slippage_usd: float
    liquidity: str
    realized_pnl_usd: float | None


class PaperBookOut(BaseModel):
    id: int
    status: str
    opened_at: datetime
    closed_at: datetime | None
    closed_reason: str | None
    initial_usd: float
    cash_usd: float
    equity_usd: float
    fees_usd: float
    n_trades: int
    holdings: dict[str, Any]  # paire -> qty, prix d'entree, marque, valeur, latent
    metrics: dict[str, Any]  # ordres, non executes, maker / taker, exposition...


class PaperDetailOut(BaseModel):
    agent: PaperAgentOut
    book: PaperBookOut
    books: list[PaperBookOut]  # livres precedents (fenetre maximale, retrogradation)
    equity: list[EquityPointOut]  # base 1 au debut du livre
    orders: list[PaperOrderOut]  # les plus recents d'abord
    fills: list[PaperFillOut]
    stage3_locked: bool


def _paper_agent(db: Session, g: ArenaGenome, book: Any, p: Any, max_dd: float) -> PaperAgentOut:
    from app.arena import pipeline as pl

    bt = pl.backtest_ref(db, g.id)
    ev = pl.promotion_event(db, g.id)
    now = datetime.now(UTC)
    promoted = (
        ev.ts.replace(tzinfo=UTC)
        if ev is not None and ev.ts.tzinfo is None
        else (ev.ts if ev is not None else None)
    )
    m = _loads(book.metrics_json) if book is not None else {}
    m = m if isinstance(m, dict) else {}
    snap = (
        pl.snapshot_of(g, book, bt)
        if book is not None
        else pl.PaperSnapshot(g.id, g.status, 0.0, 0, 0.0, 0.0, None, None, bt)
    )
    el = pl.eligibility(snap, p, max_dd)
    holdings = _loads(book.holdings_json) if book is not None else {}
    ready_at = m.get("ready_at")
    return PaperAgentOut(
        genome_id=g.id,
        label=g.label,
        family=g.family,
        pairs=_pairs_of(g),
        status=g.status,
        stage=g.stage,
        promoted_at=promoted,
        days_at_stage2=(now - promoted).total_seconds() / 86_400 if promoted else 0.0,
        book_id=book.id if book is not None else None,
        book_status=book.status if book is not None else None,
        opened_at=book.opened_at if book is not None else None,
        last_tick_at=book.last_tick_at if book is not None else None,
        days=snap.days,
        initial_usd=float(book.initial_usd) if book is not None else float(p.initial_usd),
        equity_usd=float(book.equity_usd) if book is not None else float(p.initial_usd),
        net_return=snap.net_return,
        max_drawdown=snap.max_drawdown,
        n_trades=snap.n_trades,
        required_trades=pl.required_trades(snap, p),
        open_positions=len(holdings) if isinstance(holdings, dict) else 0,
        sharpe=snap.sharpe,
        btc_hold_return=snap.btc_hold_return,
        backtest=PaperBacktestOut(
            net_return=bt.net_return,
            days=bt.days,
            sharpe=bt.sharpe,
            generation_id=bt.generation_id,
        ),  # fmt: skip
        eligible=el.eligible,
        criteria=[PaperCriterionOut(**vars(c)) for c in el.criteria],
        degradation=PaperDegradationOut(**vars(el.degradation)),
        ready_for_live=g.status == pl.STATUS_READY,
        ready_at=datetime.fromisoformat(ready_at) if isinstance(ready_at, str) else None,
    )


def _paper_params(p: Any, max_dd: float) -> PaperParamsOut:
    from app.arena.pipeline import WEEKDAY_FR

    return PaperParamsOut(
        min_days=p.min_days, min_trades=p.min_trades, min_trades_relative=p.min_trades_relative,
        min_trades_floor=p.min_trades_floor, degradation_min=p.degradation_min,
        degradation_metric=p.degradation_metric, max_days=p.max_days, initial_usd=p.initial_usd,
        max_drawdown=max_dd, promotion_day=WEEKDAY_FR[p.promotion_weekday],
        promotion_hour_utc=p.promotion_hour_utc,
    )  # fmt: skip


@router.get("/paper", response_model=PaperOverviewOut)
def paper_overview(db: Session = Depends(get_db)) -> PaperOverviewOut:
    """Agents de l'etage 2 : livre papier, progression vers l'eligibilite, statut."""
    from app.arena import pipeline as pl

    p = pl.load_stage2_params(db)
    max_dd = pl.judge_max_drawdown(db)
    agents = [
        _paper_agent(db, g, pl.running_book(db, g.id), p, max_dd) for g in pl.stage2_genomes(db)
    ]
    agents.sort(key=lambda a: (not a.ready_for_live, not a.eligible, -a.days, a.genome_id))
    return PaperOverviewOut(
        count=len(agents),
        ready=sum(1 for a in agents if a.ready_for_live),
        agents=agents,
        params=_paper_params(p, max_dd),
        next_review_at=pl.next_promotion_at(datetime.now(UTC), p),
        stage3_locked=not _live_active(db),
    )


def _book_out(book: Any) -> PaperBookOut:
    m = _loads(book.metrics_json)
    m = m if isinstance(m, dict) else {}
    holdings = _loads(book.holdings_json)
    keep = {
        k: m.get(k)
        for k in (
            "n_orders", "n_unfilled", "n_rejected", "maker_fills", "taker_fills", "exposure",
            "adverse_selection", "processed_minutes", "last_new_minutes", "promoted_at_ms",
            "rolled_from",
        )
    }  # fmt: skip
    return PaperBookOut(
        id=book.id,
        status=book.status,
        opened_at=book.opened_at,
        closed_at=book.closed_at,
        closed_reason=m.get("closed_reason"),
        initial_usd=book.initial_usd,
        cash_usd=book.cash_usd,
        equity_usd=book.equity_usd,
        fees_usd=book.fees_usd,
        n_trades=book.n_trades,
        holdings=holdings if isinstance(holdings, dict) else {},
        metrics=keep,
    )


@router.get("/paper/{genome_id}", response_model=PaperDetailOut)
def paper_detail(
    genome_id: int,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> PaperDetailOut:
    """Livre papier d'un agent (le plus recent), ordres et fills recents, courbe d'equite."""
    from app.arena import pipeline as pl
    from app.models import ArenaPaperBook, ArenaPaperFill, ArenaPaperOrder

    g = db.get(ArenaGenome, genome_id)
    if g is None:
        raise HTTPException(404, "agent inconnu")
    books = list(
        db.execute(
            select(ArenaPaperBook)
            .where(ArenaPaperBook.genome_id == genome_id)
            .order_by(ArenaPaperBook.id.desc())
        ).scalars()
    )
    if not books:
        raise HTTPException(404, "pas de livre papier pour cet agent")
    book = books[0]
    p = pl.load_stage2_params(db)
    max_dd = pl.judge_max_drawdown(db)
    m = _loads(book.metrics_json)
    curve = m.get("equity") if isinstance(m, dict) else None
    equity: list[EquityPointOut] = []
    if isinstance(curve, dict):
        for t, v in zip(curve.get("ts") or [], curve.get("v") or [], strict=False):
            if v is not None and book.initial_usd:
                equity.append(EquityPointOut(ts=_dt(int(t)), equity=float(v) / book.initial_usd))  # type: ignore[arg-type]
    orders = db.execute(
        select(ArenaPaperOrder)
        .where(ArenaPaperOrder.book_id == book.id)
        .order_by(ArenaPaperOrder.ts.desc(), ArenaPaperOrder.id.desc())
        .limit(limit)
    ).scalars()
    fills = db.execute(
        select(ArenaPaperFill)
        .where(ArenaPaperFill.book_id == book.id)
        .order_by(ArenaPaperFill.ts.desc(), ArenaPaperFill.id.desc())
        .limit(limit)
    ).scalars()
    return PaperDetailOut(
        agent=_paper_agent(db, g, book, p, max_dd),
        book=_book_out(book),
        books=[_book_out(b) for b in books[1:]],
        equity=equity,
        orders=[
            PaperOrderOut(
                id=o.id,
                ts=o.ts,
                pair=o.pair,
                side=o.side,
                order_type=o.order_type,
                post_only=o.post_only,
                qty=o.qty,
                limit_price=o.limit_price,
                status=o.status,
                filled_qty=o.filled_qty,
                reason=o.reason,
                closed_at=o.closed_at,
                inputs=d if isinstance(d := _loads(o.inputs_json), dict) else {},
            )  # fmt: skip
            for o in orders
        ],
        fills=[
            PaperFillOut(
                id=f.id,
                order_id=f.order_id,
                ts=f.ts,
                pair=f.pair,
                side=f.side,
                qty=f.qty,
                price=f.price,
                fee_usd=f.fee_usd,
                slippage_usd=f.slippage_usd,
                liquidity=f.liquidity,
                realized_pnl_usd=f.realized_pnl_usd,
            )  # fmt: skip
            for f in fills
        ],
        stage3_locked=not _live_active(db),
    )


# --- etage 3, argent reel (ADR-041) ------------------------------------------------------------


def _live_active(db: Session) -> bool:
    """Vrai si l'interrupteur "Live AI Arena" a cree un run reel actif."""
    from app.arena.live import active_run

    return active_run(db) is not None


class LiveRunOut(BaseModel):
    id: int
    created_at: datetime
    status: str
    budget_eur: float
    budget_usd: float
    eur_usd: float
    pause_reason: str | None
    stopped_at: datetime | None
    last_cycle_at: datetime | None
    consecutive_refusals: int
    breakers: list[dict[str, Any]]


class LivePositionOut(BaseModel):
    pair: str
    asset: str
    qty: float
    avg_cost_usd: float
    entry_ts_ms: int
    opened_at: datetime


class LiveOrderOut(BaseModel):
    id: int
    book_id: int
    genome_id: int
    ts: datetime
    action: str
    pair: str
    qty: float
    price_usd: float
    amount_usd: float
    order_type: str
    symbol: str
    rule: str
    status: str
    sent: bool
    applied_qty: float
    filled_price_usd: float | None
    fee_usd: float
    realized_pnl_usd: float | None
    error: str | None


class LiveBookOut(BaseModel):
    id: int
    genome_id: int
    label: str
    status: str
    close_reason: str | None
    opened_at: datetime
    closed_at: datetime | None
    allocation_usd: float
    cash_usd: float
    equity_usd: float
    fees_usd: float
    pnl_usd: float
    positions: list[LivePositionOut]


class LiveGateOut(BaseModel):
    conditions: list[dict[str, Any]]


class LiveStatusOut(BaseModel):
    run: LiveRunOut | None
    books: list[LiveBookOut]
    orders: list[LiveOrderOut]
    ready_agents: int
    limits: dict[str, Any]
    max_budget_eur: float
    gate: LiveGateOut


class LiveStartIn(BaseModel):
    budget_eur: float
    # le proprietaire confirme les prealables d'ADR-031 : signature de l'etage 3, exception a la
    # regle 1 de CLAUDE.md, budget choisi
    acknowledged: bool = False


def _live_run_out(run: Any) -> LiveRunOut:
    return LiveRunOut(
        id=run.id,
        created_at=run.created_at,
        status=run.status,
        budget_eur=run.budget_eur,
        budget_usd=run.budget_usd,
        eur_usd=run.eur_usd,
        pause_reason=run.pause_reason,
        stopped_at=run.stopped_at,
        last_cycle_at=run.last_cycle_at,
        consecutive_refusals=run.consecutive_refusals,
        breakers=json.loads(run.last_breakers_json or "[]"),
    )


@router.get("/live", response_model=LiveStatusOut)
def live_status(db: Session = Depends(get_db)) -> LiveStatusOut:
    """Etage 3 : run reel, poches des agents, derniers ordres. Lecture seule."""
    from app.arena import live
    from app.arena.pipeline import STATUS_READY
    from app.models import ArenaLiveBook, ArenaLiveOrder
    from app.revolutx import service
    from app.risk.arena_live_limits import ARENA_LIVE_MAX_BUDGET_EUR, ArenaLiveLimits

    run = live.active_run(db) or live.latest_run(db)
    books: list[LiveBookOut] = []
    orders: list[LiveOrderOut] = []
    if run is not None:
        for b in db.execute(
            select(ArenaLiveBook).where(ArenaLiveBook.run_id == run.id).order_by(ArenaLiveBook.id)
        ).scalars():
            g = db.get(ArenaGenome, b.genome_id)
            books.append(
                LiveBookOut(
                    id=b.id,
                    genome_id=b.genome_id,
                    label=g.label if g else "",
                    status=b.status,
                    close_reason=b.close_reason,
                    opened_at=b.opened_at,
                    closed_at=b.closed_at,
                    allocation_usd=b.allocation_usd,
                    cash_usd=b.cash_usd,
                    equity_usd=b.equity_usd,
                    fees_usd=b.fees_usd,
                    pnl_usd=b.equity_usd - b.allocation_usd,
                    positions=[
                        LivePositionOut(
                            pair=p.pair,
                            asset=p.asset,
                            qty=p.qty,
                            avg_cost_usd=p.avg_cost_usd,
                            entry_ts_ms=p.entry_ts_ms,
                            opened_at=p.opened_at,
                        )  # fmt: skip
                        for p in live.positions_of(db, b.id)
                    ],
                )
            )
        orders = [
            LiveOrderOut(
                id=o.id,
                book_id=o.book_id,
                genome_id=o.genome_id,
                ts=o.ts,
                action=o.action,
                pair=o.pair,
                qty=o.qty,
                price_usd=o.price_usd,
                amount_usd=o.amount_usd,
                order_type=o.order_type,
                symbol=o.symbol,
                rule=o.rule,
                status=o.status,
                sent=o.sent,
                applied_qty=o.applied_qty,
                filled_price_usd=o.filled_price_usd,
                fee_usd=o.fee_usd,
                realized_pnl_usd=o.realized_pnl_usd,
                error=o.error,
            )  # fmt: skip
            for o in db.execute(
                select(ArenaLiveOrder)
                .where(ArenaLiveOrder.run_id == run.id)
                .order_by(ArenaLiveOrder.id.desc())
                .limit(50)
            ).scalars()
        ]
    ready = db.execute(
        select(func.count(ArenaGenome.id)).where(
            ArenaGenome.stage == 2, ArenaGenome.status == STATUS_READY
        )
    ).scalar()
    return LiveStatusOut(
        run=_live_run_out(run) if run is not None else None,
        books=books,
        orders=orders,
        ready_agents=int(ready or 0),
        limits=ArenaLiveLimits().__dict__,
        max_budget_eur=ARENA_LIVE_MAX_BUDGET_EUR,
        gate=LiveGateOut(
            conditions=[
                {"label": "Revolut X configuré", "ok": service.is_configured()},
                {"label": "Étage 3 signé dans ADR-031 (2026-11-04)", "ok": True},
                {"label": "Exception ajoutée à la règle 1 de CLAUDE.md (2026-11-04)", "ok": True},
                {
                    "label": f"Budget de {ARENA_LIVE_MAX_BUDGET_EUR:.0f} EUR au plus, cash "
                    "disponible hors AutoCryptoBot (vérifié à l'activation)",
                    "ok": None,
                },
            ]
        ),
    )


@router.post("/live", response_model=LiveRunOut)
def live_on(body: LiveStartIn, db: Session = Depends(get_db)) -> LiveRunOut:
    """Interrupteur "Live AI Arena" active par le proprietaire (ADR-041) : ordres reels."""
    from app.arena import live
    from app.revolutx import service

    if not body.acknowledged:
        raise HTTPException(
            400, "confirmer les prealables d'ADR-031 (signature, exception CLAUDE.md, budget)"
        )
    if not service.is_configured():
        raise HTTPException(409, "Revolut X non configure")
    client = service.build_client()
    try:
        run = live.start_live_run(db, client, body.budget_eur)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        client.close()
    db.commit()
    return _live_run_out(run)


@router.post("/live/off")
def live_off(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Interrupteur coupe : ordres annules, run arrete, positions laissees sur le compte."""
    from app.arena import live
    from app.revolutx import service

    run = live.active_run(db)
    if run is None:
        return {"stopped": False}
    client = service.build_client()
    try:
        live.stop_live_run(db, client)
    finally:
        client.close()
    db.commit()
    return {"stopped": True, "run": run.id}


@router.post("/live/pause", response_model=LiveRunOut)
def live_pause(db: Session = Depends(get_db)) -> LiveRunOut:
    from app.arena import live

    try:
        run = live.set_paused(db, True)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    db.commit()
    return _live_run_out(run)


@router.post("/live/resume", response_model=LiveRunOut)
def live_resume(db: Session = Depends(get_db)) -> LiveRunOut:
    from app.arena import live

    try:
        run = live.set_paused(db, False)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    db.commit()
    return _live_run_out(run)
