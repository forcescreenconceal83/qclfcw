# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Pipeline entre etages de l'arene (ADR-031, lot 10.10) : regles de l'etage 2 vers l'etage 3 et
retrogradations. "On monte lentement, on redescend instantanement."

Regles (fonctions pures, testees avant le code) :
- **eligibilite a l'etage 3** (decision du proprietaire) : au moins `min_days` (5) jours de
  papier et assez de trades clotures (`required_trades`, ADR-036 : 80 % du rythme de l'agent
  dans son backtest sur sa periode papier, au moins 10, au plus `min_trades` (100)), test de
  degradation reussi, et criteres du juge
  toujours tenus sur la periode papier : drawdown au plus `max_drawdown` du juge (15 %), gain net
  strictement positif apres frais, au-dessus des deux temoins (ne rien faire : 0 % ; acheter et
  garder du BTC sur la meme periode). Les criteres statistiques du juge (Sharpe deflate,
  probabilite de surapprentissage, fenetres, voisins, regimes) ne sont pas mesurables sur cinq
  jours : ils ont ete tenus a l'etage 1 ;
- **test de degradation** : l'agent garde au moins `degradation_min` (la moitie) de sa
  performance backtest. Mesure par defaut : le rendement net. Le backtest est le rendement net
  des fenetres de test chainees de la generation qui l'a promu (`arena_results`), sur leur duree
  totale ; il est ramene a la duree du papier par capitalisation, (1 + R)^(jours papier / jours
  backtest) - 1, et l'agent passe si son rendement papier vaut au moins la moitie de ce rendement
  attendu. Variante (`degradation_metric = "sharpe"`) : Sharpe annualise du papier (rendements
  horaires) au moins egal a la moitie du Sharpe annualise du backtest, deja normalise en duree.
  Un backtest sans gain (ou sans Sharpe positif) fait echouer le test ;
- **decision hebdomadaire** : la promotion n'est decidee que le jour prevu (`promotion_weekday`,
  lundi). Un agent eligible passe au statut `ready_for_live` ("pret pour le reel"), reste a
  l'etage 2 et continue en papier. Un agent `ready_for_live` qui n'est plus eligible a la revue
  suivante redevient `alive`. L'etage 3 (argent reel, `arena/live.py`, ADR-041) ne prend un agent
  pret que si le proprietaire a active l'interrupteur "Live AI Arena" ; sans run reel, aucun
  ordre reel n'est envoye ;
- **retrogradation immediate**, tous les jours (et a chaque passage du runner pour le drawdown) :
  drawdown du livre papier au-dela du `max_drawdown` du juge, echec net (echantillon complet,
  5 jours et 100 trades, et perte nette apres frais), ou etage 2 expire (`max_days` jours sans
  devenir eligible). L'agent revient a l'etage 1 (statut `retired`) avec une ligne `arena_stage`
  qui porte le motif ; il ne remonte plus a l'etage 2 (seuls ses descendants le peuvent).

Les I/O (lecture des livres et des resultats, ecritures, notifications) sont dans la seconde
partie du module et dans `arena/paper.py`.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models import (
    ArenaGeneration,
    ArenaGenome,
    ArenaPaperBook,
    ArenaResult,
    ArenaStageEvent,
)

STATUS_ALIVE = "alive"
STATUS_READY = "ready_for_live"
STATUS_DEMOTED = "retired"

ACTION_DEMOTE = "demote"
ACTION_READY = "ready"
ACTION_UNREADY = "unready"

DEMOTE_DRAWDOWN = "drawdown"
DEMOTE_FAILURE = "clear_failure"
DEMOTE_EXPIRED = "expired"

log = get_logger(__name__)

PARAMS_KEY = "stage2"  # cle dans strategy_params (engine arena), a cote de "judge"
WEEKDAY_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


class Stage2Params(BaseModel):
    """Seuils de l'etage 2 (decisions du proprietaire et choix du lot 10.10)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    min_days: float = Field(5.0, gt=0.0, description="jours de papier minimum (proprietaire)")
    min_trades: int = Field(100, ge=1, description="trades clotures minimum (plafond si relatif)")
    min_trades_relative: bool = Field(
        True,
        description="trades exiges au rythme de l'agent dans son backtest (ADR-036)",
    )
    min_trades_floor: int = Field(10, ge=1, description="plancher des trades exiges (ADR-036)")
    min_trades_ratio: float = Field(
        0.8, gt=0.0, le=1.0, description="part du rythme backtest exigee (bruit de comptage)"
    )
    degradation_min: float = Field(
        0.5, gt=0.0, le=1.0, description="part de la performance backtest a garder"
    )
    degradation_metric: Literal["return", "sharpe"] = Field(
        "return", description="mesure du test de degradation"
    )
    promotion_weekday: int = Field(0, ge=0, le=6, description="jour de la decision (0 = lundi)")
    promotion_hour_utc: int = Field(3, ge=0, le=23, description="heure de la decision (UTC)")
    max_days: float = Field(
        45.0, gt=0.0, description="jours sans eligibilite avant retour (45 depuis ADR-036)"
    )
    initial_usd: float = Field(1000.0, gt=0.0, description="capital virtuel par agent")
    warmup_days: float = Field(2.0, ge=0.0, description="echauffement des briques")
    max_catchup_hours: float = Field(
        24.0, ge=0.0, description="debut du livre au plus tot avant son ouverture"
    )
    max_window_days: float = Field(60.0, gt=0.0, description="fenetre rejouee au plus")
    live_forecast_lag_minutes: int = Field(
        15, ge=1, description="retard maximal d'une prevision calculee en direct"
    )
    failure_relative_to_market: bool = Field(
        True,
        description="echec net seulement si l'agent perd plus que BTC conserve (ADR-035)",
    )


# --- etat d'un agent a l'etage 2 ----------------------------------------------------------------


@dataclass(frozen=True)
class BacktestRef:
    """Performance backtest qui a valu la promotion a l'etage 2."""

    net_return: float | None  # fenetres de test chainees, frais inclus
    days: float | None  # duree totale des fenetres de test
    sharpe: float | None  # annualise
    generation_id: int | None = None
    n_trades: int | None = None  # trades sur les fenetres de test (rythme de l'agent)


@dataclass(frozen=True)
class PaperSnapshot:
    """Etat du livre papier d'un agent (derniere bougie traitee)."""

    genome_id: int
    status: str  # alive | ready_for_live
    days: float  # duree couverte par les bougies traitees
    n_trades: int  # trades clotures
    net_return: float  # equite marquee au marche / capital initial - 1
    max_drawdown: float  # <= 0
    sharpe: float | None  # annualise, rendements horaires
    btc_hold_return: float | None  # temoin sur la meme periode
    backtest: BacktestRef


@dataclass(frozen=True)
class Degradation:
    passed: bool
    metric: str  # return | sharpe
    ratio: float | None  # papier / attendu
    expected: float | None  # rendement attendu sur la duree papier, ou Sharpe backtest
    actual: float | None
    detail: str


@dataclass(frozen=True)
class Criterion:
    code: str  # days | trades | degradation | drawdown | net_gain | witnesses
    label: str
    ok: bool
    value: float | None
    target: float | None
    detail: str


@dataclass(frozen=True)
class Eligibility:
    eligible: bool
    criteria: tuple[Criterion, ...]
    degradation: Degradation

    def as_dict(self) -> dict[str, Any]:
        return {
            "eligible": self.eligible,
            "criteria": [asdict(c) for c in self.criteria],
            "degradation": asdict(self.degradation),
        }


@dataclass(frozen=True)
class Decision:
    genome_id: int
    action: str  # demote | ready | unready
    code: str  # motif (drawdown, clear_failure, expired, eligible, not_eligible)
    reason: str  # texte francais


# --- formats ------------------------------------------------------------------------------------


def pct(x: float | None, digits: int = 2) -> str:
    if x is None or not math.isfinite(x):
        return "n.d."
    return f"{x * 100:+.{digits}f} %".replace(".", ",")


def num(x: float | None, digits: int = 2) -> str:
    if x is None or not math.isfinite(x):
        return "n.d."
    return f"{x:.{digits}f}".replace(".", ",")


def _days(x: float) -> str:
    return num(x, 1)


# --- regles (pures) -----------------------------------------------------------------------------


def scaled_return(total: float, days_from: float, days_to: float) -> float:
    """Rendement `total` obtenu en `days_from` jours, ramene a `days_to` jours (capitalisation)."""
    if days_from <= 0 or total <= -1.0:
        return float("nan")
    return float((1.0 + total) ** (days_to / days_from) - 1.0)


def degradation_test(s: PaperSnapshot, p: Stage2Params) -> Degradation:
    """L'agent garde-t-il au moins `degradation_min` de sa performance backtest ?"""
    bt = s.backtest
    if p.degradation_metric == "sharpe":
        if bt.sharpe is None or not math.isfinite(bt.sharpe):
            return Degradation(False, "sharpe", None, None, s.sharpe, "Sharpe du backtest inconnu")
        if bt.sharpe <= 0:
            return Degradation(
                False, "sharpe", None, bt.sharpe, s.sharpe,
                f"Sharpe du backtest non positif ({num(bt.sharpe)})",
            )  # fmt: skip
        actual = s.sharpe if s.sharpe is not None else 0.0
        ratio = actual / bt.sharpe
        ok = ratio >= p.degradation_min
        return Degradation(
            ok, "sharpe", ratio, bt.sharpe, actual,
            f"Sharpe papier {num(actual)} contre {num(bt.sharpe)} en backtest : "
            f"{num(ratio * 100, 0)} % gardé (minimum {num(p.degradation_min * 100, 0)} %)",
        )  # fmt: skip
    if bt.net_return is None or bt.days is None or bt.days <= 0:
        return Degradation(
            False, "return", None, None, s.net_return, "rendement du backtest inconnu"
        )
    if bt.net_return <= 0:
        return Degradation(
            False, "return", None, None, s.net_return,
            f"backtest sans gain ({pct(bt.net_return)} sur {_days(bt.days)} jours)",
        )  # fmt: skip
    if s.days <= 0:
        return Degradation(False, "return", None, None, s.net_return, "pas encore de papier")
    expected = scaled_return(bt.net_return, bt.days, s.days)
    ratio = s.net_return / expected if expected > 0 else float("nan")
    ok = math.isfinite(ratio) and ratio >= p.degradation_min
    return Degradation(
        ok, "return", ratio if math.isfinite(ratio) else None, expected, s.net_return,
        f"{pct(s.net_return)} en {_days(s.days)} jours contre {pct(expected)} attendus "
        f"({pct(bt.net_return)} en {_days(bt.days)} jours de backtest) : "
        f"{num(ratio * 100, 0) if math.isfinite(ratio) else 'n.d.'} % gardé "
        f"(minimum {num(p.degradation_min * 100, 0)} %)",
    )  # fmt: skip


def required_trades(s: PaperSnapshot, p: Stage2Params) -> int:
    """Trades clotures exiges a l'etage 2 (ADR-036). Relatif : `min_trades_ratio` x le nombre de
    trades que l'agent ferait, a son rythme backtest, sur sa periode papier (au moins `min_days`),
    au moins `min_trades_floor` et jamais plus que `min_trades`. Sans backtest connu, ou en mode
    fixe : `min_trades`."""
    bt = s.backtest
    if not p.min_trades_relative or bt.n_trades is None or bt.days is None or bt.days <= 0:
        return p.min_trades
    expected = bt.n_trades / bt.days * max(s.days, p.min_days) * p.min_trades_ratio
    return min(p.min_trades, max(p.min_trades_floor, math.ceil(expected - 1e-9)))


def eligibility(s: PaperSnapshot, p: Stage2Params, max_drawdown: float) -> Eligibility:
    """Criteres de l'etage 2 vers l'etage 3, chacun avec son detail."""
    deg = degradation_test(s, p)
    need = required_trades(s, p)
    btc = s.btc_hold_return
    beats_btc = btc is None or s.net_return >= btc
    criteria = (
        Criterion(
            "days", "Jours à l'étage 2", s.days >= p.min_days, s.days, p.min_days,
            f"{_days(s.days)} jours sur {_days(p.min_days)}",
        ),
        Criterion(
            "trades", "Trades clôturés", s.n_trades >= need, float(s.n_trades),
            float(need), f"{s.n_trades} trades sur {need}",
        ),
        Criterion(
            "degradation", "Test de dégradation", deg.passed, deg.ratio, p.degradation_min,
            deg.detail,
        ),
        Criterion(
            "drawdown", "Drawdown du juge", -s.max_drawdown <= max_drawdown, s.max_drawdown,
            -max_drawdown, f"{pct(s.max_drawdown)} (limite -{num(max_drawdown * 100, 0)} %)",
        ),
        Criterion(
            "net_gain", "Gain net après frais", s.net_return > 0, s.net_return, 0.0,
            f"{pct(s.net_return)} net",
        ),
        Criterion(
            "witnesses", "Au-dessus des témoins", s.net_return > 0 and beats_btc, s.net_return,
            btc, f"{pct(s.net_return)} contre 0 % (ne rien faire) et {pct(btc)} (BTC conservé)",
        ),
    )  # fmt: skip
    return Eligibility(all(c.ok for c in criteria), criteria, deg)


def demotion(s: PaperSnapshot, p: Stage2Params, max_drawdown: float) -> tuple[str, str] | None:
    """Motif de retrogradation immediate (code, texte), None si l'agent reste a l'etage 2."""
    if -s.max_drawdown > max_drawdown:
        return DEMOTE_DRAWDOWN, (
            f"drawdown papier {pct(s.max_drawdown)} au-delà de la limite du juge "
            f"(-{num(max_drawdown * 100, 0)} %)"
        )
    # ADR-035 : une perte plus faible que celle de BTC conserve sur la meme periode n'est pas un
    # echec (l'agent bat le marche) ; sans temoin connu, la perte seule compte
    btc = s.btc_hold_return
    beaten = p.failure_relative_to_market and btc is not None and s.net_return >= btc
    complete = s.days >= p.min_days and s.n_trades >= required_trades(s, p)
    if complete and s.net_return < 0 and not beaten:
        versus = f", BTC conservé {pct(btc)}" if btc is not None else ""
        return DEMOTE_FAILURE, (
            f"échec net : {pct(s.net_return)} après frais en {_days(s.days)} jours et "
            f"{s.n_trades} trades{versus}"
        )
    if s.days >= p.max_days and s.status != STATUS_READY:
        return DEMOTE_EXPIRED, (
            f"pas éligible après {_days(s.days)} jours à l'étage 2 (au plus {_days(p.max_days)})"
        )
    return None


def is_promotion_day(now: datetime, p: Stage2Params) -> bool:
    return now.astimezone(UTC).weekday() == p.promotion_weekday


def next_promotion_at(now: datetime, p: Stage2Params) -> datetime:
    """Prochaine decision hebdomadaire (jour et heure UTC), strictement apres `now`."""
    now = now.astimezone(UTC)
    day = now.replace(hour=p.promotion_hour_utc, minute=0, second=0, microsecond=0)
    day += timedelta(days=(p.promotion_weekday - now.weekday()) % 7)
    return day if day > now else day + timedelta(days=7)


def daily_decisions(
    snaps: Sequence[PaperSnapshot], p: Stage2Params, max_drawdown: float
) -> list[Decision]:
    """Retrogradations du jour (drawdown, echec net, expiration)."""
    out: list[Decision] = []
    for s in snaps:
        d = demotion(s, p, max_drawdown)
        if d is not None:
            out.append(Decision(s.genome_id, ACTION_DEMOTE, d[0], d[1]))
    return out


def weekly_decisions(
    now: datetime,
    snaps: Sequence[PaperSnapshot],
    p: Stage2Params,
    max_drawdown: float,
    force: bool = False,
) -> list[Decision]:
    """Retrogradations, puis, le jour prevu seulement (ou `force`), passage au statut "pret
    pour le reel" des agents eligibles et retrait de ce statut a ceux qui ne le sont plus."""
    out = daily_decisions(snaps, p, max_drawdown)
    if not (force or is_promotion_day(now, p)):
        return out
    demoted = {d.genome_id for d in out}
    for s in snaps:
        if s.genome_id in demoted:
            continue
        el = eligibility(s, p, max_drawdown)
        if el.eligible and s.status != STATUS_READY:
            out.append(Decision(
                s.genome_id, ACTION_READY, "eligible",
                f"prêt pour le réel : {_days(s.days)} jours, {s.n_trades} trades, "
                f"{pct(s.net_return)} net, {el.degradation.detail} ; étage 3 : promotion "
                "du lundi si l'interrupteur Live AI Arena est actif",
            ))  # fmt: skip
        elif not el.eligible and s.status == STATUS_READY:
            failed = ", ".join(c.label.lower() for c in el.criteria if not c.ok)
            out.append(Decision(
                s.genome_id, ACTION_UNREADY, "not_eligible",
                f"n'est plus prêt pour le réel : {failed}",
            ))  # fmt: skip
    return out


# --- I/O : lecture des livres et des resultats ---------------------------------------------------
# (separees des regles ci-dessus ; utilisees par le runner papier, les jobs et l'API)

DAY_MS = 86_400_000


def load_stage2_params(session: Session) -> Stage2Params:
    """Seuils de l'etage 2 de la version active de strategy_params (engine arena, cle
    `stage2`) ; sans ligne ou sans cle : valeurs par defaut."""
    from app.arena.judge import PARAMS_ENGINE
    from app.models import StrategyParams

    row = session.execute(
        select(StrategyParams)
        .where(StrategyParams.engine == PARAMS_ENGINE, StrategyParams.active.is_(True))
        .order_by(StrategyParams.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    data = json.loads(row.params_json or "{}") if row is not None else {}
    raw = data.get(PARAMS_KEY, {}) if isinstance(data, dict) else {}
    return Stage2Params.model_validate(raw if isinstance(raw, dict) else {})


def judge_max_drawdown(session: Session) -> float:
    from app.arena.judge import load_judge_params

    params, _ = load_judge_params(session)
    return float(params.max_drawdown)


def promotion_event(session: Session, genome_id: int) -> ArenaStageEvent | None:
    """Derniere entree de l'agent a l'etage 2 (promotion par le run nocturne)."""
    return session.execute(
        select(ArenaStageEvent)
        .where(ArenaStageEvent.genome_id == genome_id, ArenaStageEvent.to_stage == 2)
        .order_by(ArenaStageEvent.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def backtest_ref(session: Session, genome_id: int) -> BacktestRef:
    """Performance backtest de la generation qui a promu l'agent : rendement net et Sharpe des
    fenetres de test chainees, duree totale de ces fenetres."""
    ev = promotion_event(session, genome_id)
    if ev is None or ev.generation_id is None:
        return BacktestRef(None, None, None)
    res = session.execute(
        select(ArenaResult).where(
            ArenaResult.generation_id == ev.generation_id,
            ArenaResult.genome_id == genome_id,
            ArenaResult.sim_pass == "fine",
        )
    ).scalar_one_or_none()
    if res is None:
        return BacktestRef(None, None, None, ev.generation_id)
    metrics = _loads(res.metrics_json)
    sharpe = metrics.get("sharpe")
    gen = session.get(ArenaGeneration, ev.generation_id)
    windows = _loads(gen.windows_json) if gen is not None else {}
    test_ms = 0
    for fold in windows.get("folds", []) if isinstance(windows, dict) else []:
        span = fold.get("test") if isinstance(fold, dict) else None
        if isinstance(span, list) and len(span) == 2:
            test_ms += int(span[1]) - int(span[0])
    days = test_ms / DAY_MS if test_ms > 0 else None
    return BacktestRef(
        res.net_return,
        days,
        float(sharpe) if isinstance(sharpe, int | float) else None,
        ev.generation_id,
        res.n_trades,
    )


def _loads(raw: str | None) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _opt_float(x: Any) -> float | None:
    return float(x) if isinstance(x, int | float) and math.isfinite(x) else None


def snapshot_of(genome: ArenaGenome, book: ArenaPaperBook, bt: BacktestRef) -> PaperSnapshot:
    """Etat du livre (metriques ecrites par le runner) pour les regles."""
    m = _loads(book.metrics_json)
    return PaperSnapshot(
        genome_id=genome.id,
        status=genome.status,
        days=float(m.get("days") or 0.0),
        n_trades=int(book.n_trades or 0),
        net_return=float(m.get("net_return") or 0.0),
        max_drawdown=float(m.get("max_drawdown") or 0.0),
        sharpe=_opt_float(m.get("sharpe")),
        btc_hold_return=_opt_float(m.get("btc_hold_return")),
        backtest=bt,
    )


def stage2_genomes(session: Session) -> list[ArenaGenome]:
    from app.models.arena import ALIVE_STATUSES

    return list(
        session.execute(
            select(ArenaGenome)
            .where(
                ArenaGenome.stage == 2,
                ArenaGenome.status.in_(ALIVE_STATUSES),
                ArenaGenome.is_witness.is_(False),
            )
            .order_by(ArenaGenome.id)
        ).scalars()
    )


def running_book(session: Session, genome_id: int) -> ArenaPaperBook | None:
    return session.execute(
        select(ArenaPaperBook)
        .where(ArenaPaperBook.genome_id == genome_id, ArenaPaperBook.status == "running")
        .order_by(ArenaPaperBook.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def latest_book(session: Session, genome_id: int) -> ArenaPaperBook | None:
    return session.execute(
        select(ArenaPaperBook)
        .where(ArenaPaperBook.genome_id == genome_id)
        .order_by(ArenaPaperBook.id.desc())
        .limit(1)
    ).scalar_one_or_none()


# --- I/O : ecritures et notifications -----------------------------------------------------------


def close_book(book: ArenaPaperBook, now: datetime, reason: str) -> None:
    book.status = "closed"
    book.closed_at = now
    m = _loads(book.metrics_json)
    m["closed_reason"] = reason
    book.metrics_json = json.dumps(m, separators=(",", ":"))


def apply_decision(
    session: Session,
    genome: ArenaGenome,
    decision: Decision,
    now: datetime,
    snap: PaperSnapshot | None = None,
    notify: bool = True,
) -> bool:
    """Applique une decision (session de l'appelant, sans commit). Renvoie False si elle est
    deja appliquee (idempotence : un agent deja parti ou deja pret n'est pas retouche)."""
    book = running_book(session, genome.id)
    if decision.action == ACTION_DEMOTE:
        if genome.stage != 2:
            return False
        genome.stage = 1
        genome.status = STATUS_DEMOTED
        metrics: dict[str, Any] = {"code": decision.code}
        if snap is not None:
            metrics |= {
                "days": snap.days, "n_trades": snap.n_trades, "net_return": snap.net_return,
                "max_drawdown": snap.max_drawdown, "book_id": book.id if book else None,
            }  # fmt: skip
        session.add(
            ArenaStageEvent(
                ts=now,
                genome_id=genome.id,
                from_stage=2,
                to_stage=1,
                generation_id=None,
                reason=f"retrograde : {decision.reason}",
                metrics_json=json.dumps(metrics, separators=(",", ":")),
            )
        )
        if book is not None:
            close_book(book, now, decision.code)
        if notify:
            notify_demotion(genome, decision, book)
        return True
    if decision.action == ACTION_READY:
        if genome.stage != 2 or genome.status == STATUS_READY:
            return False
        genome.status = STATUS_READY
        if book is not None:
            m = _loads(book.metrics_json)
            m["ready_at"] = now.isoformat()
            book.metrics_json = json.dumps(m, separators=(",", ":"))
        if notify:
            notify_ready(genome, decision, book)
        return True
    if decision.action == ACTION_UNREADY:
        if genome.status != STATUS_READY:
            return False
        genome.status = STATUS_ALIVE
        if book is not None:
            m = _loads(book.metrics_json)
            m.pop("ready_at", None)
            m["unready_reason"] = decision.reason
            book.metrics_json = json.dumps(m, separators=(",", ":"))
        return True
    raise ValueError(f"action inconnue : {decision.action}")


def _agent_name(genome: ArenaGenome) -> str:
    return f"agent #{genome.id}" + (f" ({genome.label})" if genome.label else "")


def notify_stage2_entry(genome: ArenaGenome, book: ArenaPaperBook, bt: BacktestRef) -> None:
    """Entree a l'etage 2 (premier livre papier ouvert). Sortie seulement."""
    from app.core.notify import Notification, page_url, publish

    gen = f"generation {bt.generation_id}" if bt.generation_id is not None else "run nocturne"
    publish(
        Notification(
            category="arena",
            severity="info",
            title=f"Arène : {_agent_name(genome)} promu à l'étage 2",
            body=(
                f"Promu par la {gen}. Il trade désormais en papier, minute par minute, avec "
                f"{num(book.initial_usd, 0)} USD virtuels. Passage à l'étage 3 : au moins 5 jours, "
                "100 trades et un test de dégradation réussi (décision le lundi)."
            ),
            fields={
                "Backtest": (
                    f"{pct(bt.net_return)} net sur {num(bt.days, 0)} jours, Sharpe {num(bt.sharpe)}"
                ),
            },
            url=page_url(f"/arena/agents/{genome.id}"),
            dedup_key=f"arena:stage2:{genome.id}:{book.id}",
        )
    )


def notify_demotion(genome: ArenaGenome, decision: Decision, book: ArenaPaperBook | None) -> None:
    from app.core.notify import Notification, page_url, publish

    publish(
        Notification(
            category="arena",
            severity="warning",
            title=f"Arène : {_agent_name(genome)} redescend à l'étage 1",
            body=decision.reason,
            url=page_url(f"/arena/agents/{genome.id}"),
            dedup_key=f"arena:demote:{genome.id}:{book.id if book else 0}",
        )
    )


def notify_ready(genome: ArenaGenome, decision: Decision, book: ArenaPaperBook | None) -> None:
    from app.core.notify import Notification, page_url, publish

    publish(
        Notification(
            category="arena",
            severity="info",
            title=f"Arène : {_agent_name(genome)} prêt pour le réel",
            body=(
                f"{decision.reason}. L'agent ne monte à l'étage 3 que si l'interrupteur "
                "Live AI Arena est actif (ADR-041) ; sinon il reste en papier."
            ),
            url=page_url(f"/arena/agents/{genome.id}"),
            dedup_key=f"arena:ready:{genome.id}:{book.id if book else 0}",
        )
    )


# --- I/O : revues quotidienne et hebdomadaire ----------------------------------------------------

SessionFactory = Callable[[], Session]


def _default_factory() -> SessionFactory:
    from app.core.db import get_session_factory

    return get_session_factory()


def run_review(
    now: datetime | None = None,
    *,
    weekly: bool,
    force: bool = False,
    session_factory: SessionFactory | None = None,
    notify: bool = True,
) -> dict[str, Any]:
    """Revue des agents de l'etage 2 : retrogradations (tous les jours), et le jour prevu (ou
    `force`) passage au statut "pret pour le reel". Idempotente : une decision deja appliquee
    n'est pas rejouee. Les notifications partent apres l'ecriture."""
    now = now or datetime.now(UTC)
    factory = session_factory or _default_factory()
    applied: list[tuple[ArenaGenome, Decision, ArenaPaperBook | None]] = []
    with factory() as session:
        p = load_stage2_params(session)
        max_dd = judge_max_drawdown(session)
        items: list[tuple[ArenaGenome, ArenaPaperBook, PaperSnapshot]] = []
        for g in stage2_genomes(session):
            book = running_book(session, g.id)
            if book is not None:  # sans livre : le runner ne l'a pas encore vu
                items.append((g, book, snapshot_of(g, book, backtest_ref(session, g.id))))
        snaps = [s for _, _, s in items]
        decisions = (
            weekly_decisions(now, snaps, p, max_dd, force)
            if weekly
            else daily_decisions(snaps, p, max_dd)
        )
        by_id = {g.id: (g, book, s) for g, book, s in items}
        for d in decisions:
            g, book, s = by_id[d.genome_id]
            if apply_decision(session, g, d, now, s, notify=False):
                applied.append((g, d, book))
        session.commit()
        # etage 3 (ADR-041) : promotion hebdomadaire, seulement si l'interrupteur "Live AI Arena"
        # a cree un run reel ; sans run, rien ne change
        live_promoted: int | None = None
        if weekly and (force or is_promotion_day(now, p)):
            from app.arena.live import promote_weekly

            promoted = promote_weekly(session, now)
            live_promoted = promoted.id if promoted is not None else None
            session.commit()
    if notify:
        for g, d, book in applied:
            if d.action == ACTION_DEMOTE:
                notify_demotion(g, d, book)
            elif d.action == ACTION_READY:
                notify_ready(g, d, book)
    report: dict[str, Any] = {
        "kind": "weekly" if weekly else "daily",
        "promotion_day": weekly and (force or is_promotion_day(now, p)),
        "agents": len(items),
        "demoted": sum(1 for _, d, _ in applied if d.action == ACTION_DEMOTE),
        "ready": sum(1 for _, d, _ in applied if d.action == ACTION_READY),
        "unready": sum(1 for _, d, _ in applied if d.action == ACTION_UNREADY),
        "decisions": [
            {"genome_id": d.genome_id, "action": d.action, "code": d.code} for _, d, _ in applied
        ],
        "live_promoted": live_promoted,
    }
    log.info("arena_stage2_review", **report)
    return report
