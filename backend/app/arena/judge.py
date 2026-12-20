# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Juge renforce de l'arene (ADR-031, P7) : eliminatoires, score de classement, verdicts.

Module pur : aucune entree-sortie, sauf `load_judge_params` qui lit `strategy_params` (engine
`arena`, cle `judge`) avec une session fournie et n'ecrit jamais.

Entrees (construites par l'appelant a partir du simulateur fin) :
- pour chaque agent hors temoins, ses performances sur les fenetres de test (`WindowPerf` :
  rendement net, drawdown, trades, rendements par periode de `period_minutes`) et son PnL par
  regime de marche (`regime_breakdown`) ;
- le temoin BTC conserve sur les memes fenetres (le temoin "ne rien faire" vaut 0 %) ;
- au second passage seulement : le Sharpe hors echantillon des genomes voisins (`neighbors`) et
  le resultat du coffre-fort (`VaultPerf`), evalues une seule fois par candidat
  (`Judgement.candidates()` du premier passage).

Eliminatoires (un seul echec : `kill`, tous les motifs sont listes) :
- trades cumules sur les fenetres de test < `min_trades` ;
- drawdown maximal (pire des fenetres et courbe chainee) au-dela de `max_drawdown` ;
- pas strictement au-dessus du temoin BTC conserve ;
- en mode absolu seulement (`relative_to_market` faux) : gain net compose apres frais <= 0, donc
  pas au-dessus du temoin ne rien faire. En mode relatif (ADR-035, defaut), un agent qui perd
  moins que BTC conserve reste en lice ;
- probabilite de surapprentissage de l'agent > `max_pbo` quand elle est calculable.

Probabilite de surapprentissage (PBO, CSCV : Bailey, Borwein, Lopez de Prado et Zhu, "The
Probability of Backtest Overfitting", 2017 ; reprise par FinRL-Crypto) : la matrice des
rendements par periode (lignes) de tous les agents de la generation (colonnes) est coupee en S
blocs ; pour chacune des C(S, S/2) combinaisons, la moitie des blocs sert d'echantillon (IS) et
l'autre de hors echantillon (OOS), et l'on classe les agents par Sharpe. Le PBO classique de la
generation est la part des combinaisons ou le meilleur agent IS finit sous la mediane OOS
(logit <= 0). Pour juger un agent, on applique la meme regle a lui seul : parmi les
combinaisons ou il est au-dessus de la mediane IS, la part ou il retombe sous la mediane OOS.
Elle n'est pas calculable si l'agent n'est jamais au-dessus de la mediane IS.

Score de classement (composantes ramenees a [0, 1], ponderees par `weights` puis normalisees) :
- `dsr` : Sharpe deflate (Bailey et Lopez de Prado, "The Deflated Sharpe Ratio", 2014),
  probabilite que le vrai Sharpe depasse le maximum attendu sous l'hypothese nulle apres
  N essais : DSR = Phi((SR - SR0) * sqrt(T - 1) / sqrt(1 - g3 * SR + (g4 - 1) / 4 * SR^2)),
  SR0 = sqrt(V[SR]) * ((1 - e) * Phi^-1(1 - 1/N) + e * Phi^-1(1 - 1/(N * exp(1)))), avec SR par
  periode, T observations, g3 asymetrie, g4 kurtosis (3 pour une loi normale), e la constante
  d'Euler-Mascheroni, N le nombre d'essais et V[SR] la variance des Sharpe des agents juges.
  N est cumule (ADR-032) : genomes distincts evalues en passe fine depuis la premiere
  generation, fourni par le run nocturne ; par defaut, le nombre d'agents juges ;
- `sharpe` : Sharpe annualise hors echantillon (fenetres de test chainees) / `sharpe_target` ;
- `loo` : Sharpe en retirant chaque fenetre de test a tour de role, minimum garde (comme DARWIN),
  / `sharpe_target` ;
- `robustness` : mediane des Sharpe des voisins (`genome.neighbors`) / Sharpe de l'agent ;
  tant que les voisins ne sont pas simules, la composante est retiree de la normalisation
  (score provisoire du premier passage) ;
- `regimes` : part des regimes actifs (au moins `regime_min_trades` trades) ou l'agent gagne ;
- `windows` : part des fenetres de test gagnantes (rendement net > 0).

Regimes (`classify_regimes`, sur les clotures minute du BTC, causal) : moyenne simple sur
`regime_ma_minutes` (24 h) ; derive = variation de cette moyenne sur la meme duree ; bande =
`regime_vol_mult` x ecart-type des rendements log minute sur la meme duree x sqrt(duree), soit
une fraction d'ecart-type sur l'horizon. Haussier si derive > bande, baissier si derive < -bande,
range sinon (et pendant l'echauffement). Multiplicateur de 0,5 (ADR-032) : une marche aleatoire
est classee range environ 48 % du temps (78 % avec 1) ; le BTC des 364 jours precedant le
2026-11-02 passe de 83 % de range a 50 % (haussier 24 %, baissier 26 %). Un trade est attribue
au regime de sa minute de decision.

Verdicts :
- `promote` : eliminatoires passees, score >= `promote_score`, aucune fragilite, coffre-fort
  reussi (au-dessus de BTC conserve, drawdown dans la limite ; gain > 0 en plus si
  `relative_to_market` est faux, ADR-035) ;
- `mutate` : prometteur mais fragile (robustesse ou Sharpe en retirant une fenetre insuffisants,
  positif dans un seul regime, coffre-fort rate de peu, pas encore evalue ou deja consomme par
  la lignee, score entre `mutate_score` et `promote_score`) ;
- `kill` sinon (eliminatoire, coffre-fort nettement rate, score < `mutate_score`).

Anti-surapprentissage de l'evolution (ADR-032) :
- coffre-fort a usage unique par lignee : les agents de `vault_consumed` (lignee deja evaluee
  sur un coffre-fort qui chevauche celui du jour) ont l'etat `consumed` et ne sont jamais
  promus ; ils peuvent muter ;
- plafond par lignee (`apply_lineage_cap`) : au plus `max_promotions_per_lineage` verdicts
  `promote` par lignee (`lineages`, hachage de l'ancetre racine) ; les meilleurs scores sont
  gardes, les suivants passent en `mutate` avec le motif `lineage_cap`.

Fenetres glissantes (`plan_windows`) : selection de 60 jours puis test de 15 jours, decalees de
la duree du test (fenetres de test contigues), sur la periode de developpement ; coffre-fort =
les 30 derniers jours, jamais utilises pour la selection.
"""

from __future__ import annotations

import itertools
import json
import math
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from statistics import NormalDist
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.arena.simulate import SimResult, TradeRecord
from app.arena.store import STEP_MS, FloatArray, IntArray

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

PARAMS_ENGINE = "arena"
PARAMS_KEY = "judge"

VERDICT_PROMOTE = "promote"
VERDICT_MUTATE = "mutate"
VERDICT_KILL = "kill"

VAULT_CONSUMED = "consumed"

REGIME_BEAR, REGIME_RANGE, REGIME_BULL = -1, 0, 1
REGIME_NAMES: dict[int, str] = {REGIME_BULL: "bull", REGIME_BEAR: "bear", REGIME_RANGE: "range"}
REGIME_LABELS: dict[str, str] = {"bull": "haussier", "bear": "baissier", "range": "range"}

DAY_MS = 86_400_000
MINUTES_PER_YEAR = 365 * 24 * 60
EULER_GAMMA = 0.5772156649015329
_NORMAL = NormalDist()
_EPS_STD = 1e-12


# --- parametres ---------------------------------------------------------------------------------


class ScoreWeights(BaseModel):
    """Poids des composantes du score (normalises par leur somme)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    dsr: float = Field(0.30, ge=0.0, description="Sharpe deflate (nombre d'essais)")
    sharpe: float = Field(0.15, ge=0.0, description="Sharpe hors echantillon / cible")
    loo: float = Field(0.20, ge=0.0, description="Sharpe en retirant une fenetre / cible")
    robustness: float = Field(0.15, ge=0.0, description="mediane des voisins / agent")
    regimes: float = Field(0.10, ge=0.0, description="part des regimes actifs gagnants")
    windows: float = Field(0.10, ge=0.0, description="part des fenetres de test gagnantes")


class JudgeParams(BaseModel):
    """Seuils et poids du juge, versionnes dans strategy_params (engine arena, cle judge)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    # eliminatoires
    min_trades: int = Field(50, ge=0, description="trades cumules minimum sur les tests")
    max_drawdown: float = Field(0.15, gt=0.0, description="drawdown maximal admis (fraction)")
    max_pbo: float = Field(0.10, ge=0.0, le=1.0, description="probabilite de surapprentissage")
    pbo_blocks: int = Field(16, ge=2, description="blocs S de la CSCV (pair)")
    # mesures
    period_minutes: int = Field(60, ge=1, description="pas des rendements (Sharpe, PBO)")
    sharpe_target: float = Field(2.0, gt=0.0, description="Sharpe annualise qui vaut 1 au score")
    loo_sharpe_min: float = Field(0.5, description="Sharpe en retirant une fenetre minimum")
    robustness_min: float = Field(0.5, description="mediane des voisins / agent minimum")
    neighbors_k: int = Field(6, ge=1, description="voisins simules par candidat")
    regime_min_trades: int = Field(5, ge=1, description="trades pour qu'un regime soit actif")
    require_multi_regime: bool = Field(True, description="refuser un agent positif dans 1 regime")
    regime_ma_minutes: int = Field(1440, ge=2, description="moyenne longue des regimes (BTC)")
    regime_vol_mult: float = Field(0.5, gt=0.0, description="bande de volatilite des regimes")
    # verdicts
    promote_score: float = Field(0.5, ge=0.0, le=1.0, description="score minimum pour promouvoir")
    mutate_score: float = Field(0.3, ge=0.0, le=1.0, description="score minimum pour muter")
    vault_near_miss: float = Field(0.01, ge=0.0, description="ecart tolere au coffre-fort")
    relative_to_market: bool = Field(
        True,
        description="gain juge par rapport a BTC conserve et non en absolu (ADR-035)",
    )
    max_promotions_per_lineage: int = Field(
        2, ge=1, description="promotions par lignee et par generation (ADR-032)"
    )
    # fenetres glissantes
    selection_days: int = Field(60, ge=1, description="fenetre de selection (jours)")
    test_days: int = Field(15, ge=1, description="fenetre de test (jours)")
    vault_days: int = Field(30, ge=0, description="coffre-fort final (jours)")
    vault_cooldown_days: int = Field(
        15, ge=0, description="attente d'une lignee avant un nouveau coffre-fort (ADR-034)"
    )
    weights: ScoreWeights = Field(default_factory=ScoreWeights)

    @field_validator("pbo_blocks")
    @classmethod
    def _even(cls, v: int) -> int:
        if v % 2:
            raise ValueError("pbo_blocks doit etre pair")
        return v


def default_params_json() -> dict[str, Any]:
    """Contenu de strategy_params (engine arena) pour une premiere version."""
    return {PARAMS_KEY: JudgeParams().model_dump(mode="json")}


def load_judge_params(session: Session) -> tuple[JudgeParams, int]:
    """Version active des parametres du juge (lecture seule). Sans ligne en base : valeurs par
    defaut et version 0 ; les cles absentes prennent leur valeur par defaut."""
    from sqlalchemy import select

    from app.models import StrategyParams

    row = session.execute(
        select(StrategyParams)
        .where(StrategyParams.engine == PARAMS_ENGINE, StrategyParams.active.is_(True))
        .order_by(StrategyParams.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        return JudgeParams(), 0
    data = json.loads(row.params_json or "{}")
    judge = data.get(PARAMS_KEY, {}) if isinstance(data, dict) else {}
    return JudgeParams.model_validate(judge if isinstance(judge, dict) else {}), int(row.version)


# --- fenetres glissantes ------------------------------------------------------------------------


@dataclass(frozen=True)
class Span:
    """Intervalle [start_ms, end_ms)."""

    start_ms: int
    end_ms: int

    @property
    def days(self) -> float:
        return (self.end_ms - self.start_ms) / DAY_MS


@dataclass(frozen=True)
class Fold:
    index: int
    selection: Span
    test: Span


@dataclass(frozen=True)
class WindowPlan:
    development: Span  # tout ce qui precede le coffre-fort
    folds: tuple[Fold, ...]
    vault: Span | None


def plan_windows(
    start_ms: int,
    end_ms: int,
    selection_days: int = 60,
    test_days: int = 15,
    vault_days: int = 30,
    step_days: int | None = None,
) -> WindowPlan:
    """Decoupe [start_ms, end_ms) : coffre-fort final, puis fenetres selection -> test decalees de
    `step_days` (par defaut la duree du test, d'ou des fenetres de test contigues)."""
    if end_ms <= start_ms:
        raise ValueError("bornes de temps invalides")
    dev_end = end_ms
    vault: Span | None = None
    if vault_days > 0:
        v0 = end_ms - vault_days * DAY_MS
        if v0 <= start_ms:
            raise ValueError("periode plus courte que le coffre-fort")
        vault = Span(v0, end_ms)
        dev_end = v0
    step = (step_days or test_days) * DAY_MS
    folds: list[Fold] = []
    k = 0
    while True:
        s0 = start_ms + k * step
        s1 = s0 + selection_days * DAY_MS
        t1 = s1 + test_days * DAY_MS
        if t1 > dev_end:
            break
        folds.append(Fold(k, Span(s0, s1), Span(s1, t1)))
        k += 1
    return WindowPlan(Span(start_ms, dev_end), tuple(folds), vault)


def plan_from_params(start_ms: int, end_ms: int, params: JudgeParams) -> WindowPlan:
    return plan_windows(
        start_ms, end_ms, params.selection_days, params.test_days, params.vault_days
    )


# --- regimes ------------------------------------------------------------------------------------


def classify_regimes(
    close: FloatArray, ma_minutes: int = 1440, vol_mult: float = 0.5
) -> NDArray[np.int8]:
    """Regime de chaque minute (1 haussier, -1 baissier, 0 range), causal. Voir l'en-tete."""
    c = np.asarray(close, dtype=np.float64)
    n = int(c.shape[0])
    m = int(ma_minutes)
    out = np.zeros(n, dtype=np.int8)
    if n < 2 * m or m < 2:
        return out
    cs = np.concatenate(([0.0], np.cumsum(c)))
    ma = (cs[m:] - cs[:-m]) / m  # ma[j] = moyenne de c[j : j + m], soit la minute j + m - 1
    drift = ma[m:] / ma[:-m] - 1.0  # minute i = j + 2m - 1
    lr = np.zeros(n)
    lr[1:] = np.diff(np.log(c))
    c1 = np.concatenate(([0.0], np.cumsum(lr)))
    c2 = np.concatenate(([0.0], np.cumsum(lr * lr)))
    idx = np.arange(2 * m - 1, n)
    s1 = c1[idx + 1] - c1[idx + 1 - m]
    s2 = c2[idx + 1] - c2[idx + 1 - m]
    var = np.maximum((s2 - s1 * s1 / m) / (m - 1), 0.0)
    band = vol_mult * np.sqrt(var) * math.sqrt(m)
    labels = np.where(drift > band, REGIME_BULL, np.where(drift < -band, REGIME_BEAR, REGIME_RANGE))
    out[2 * m - 1 :] = labels.astype(np.int8)
    return out


def regime_breakdown(
    trades: Sequence[TradeRecord],
    regime_ts: IntArray,
    labels: NDArray[np.int8],
    initial_capital: float,
) -> tuple[dict[str, float], dict[str, int]]:
    """PnL net (fraction du capital initial) et nombre de trades par regime de la minute de
    decision. Seuls les regimes avec au moins un trade apparaissent."""
    pnl: dict[str, float] = {}
    counts: dict[str, int] = {}
    if not trades or regime_ts.shape[0] == 0:
        return pnl, counts
    dts = np.array([t.decision_ts for t in trades], dtype=np.int64)
    pos = np.clip(np.searchsorted(regime_ts, dts, side="right") - 1, 0, None)
    for t, i in zip(trades, pos, strict=True):
        name = REGIME_NAMES[int(labels[int(i)])]
        pnl[name] = pnl.get(name, 0.0) + t.pnl / initial_capital
        counts[name] = counts.get(name, 0) + 1
    return pnl, counts


# --- performances par fenetre -------------------------------------------------------------------


def _max_dd(equity: FloatArray) -> float:
    if equity.shape[0] == 0:
        return 0.0
    peak = np.maximum.accumulate(equity)
    return float(min(0.0, float(np.min(equity / peak - 1.0))))


@dataclass(frozen=True)
class WindowPerf:
    """Performance d'un agent sur une fenetre de test. `returns` : rendements par periode."""

    net_return: float
    max_drawdown: float  # <= 0
    n_trades: int
    returns: tuple[float, ...]
    start_ms: int = 0
    end_ms: int = 0

    @classmethod
    def from_returns(
        cls, returns: Sequence[float], n_trades: int, start_ms: int = 0, end_ms: int = 0
    ) -> WindowPerf:
        r = np.asarray(returns, dtype=np.float64)
        eq = np.concatenate(([1.0], np.cumprod(1.0 + r)))
        return cls(
            float(eq[-1] - 1.0), _max_dd(eq), n_trades, tuple(float(x) for x in r),
            start_ms, end_ms,
        )  # fmt: skip


def window_perf(
    result: SimResult, start_ms: int, end_ms: int, period_minutes: int = 60
) -> WindowPerf:
    """Performance d'une passe fine sur [start_ms, end_ms) : rendements sur une grille de temps
    fixe (equity de la derniere bougie close a chaque pas), drawdown et trades du simulateur."""
    pms = period_minutes * STEP_MS
    k = max(1, (end_ms - start_ms) // pms)
    ets = np.asarray(result.equity_ts, dtype=np.int64)
    eq = np.asarray(result.equity, dtype=np.float64)
    grid = start_ms + pms * np.arange(1, k + 1, dtype=np.int64)
    idx = np.searchsorted(ets, grid - STEP_MS, side="right") - 1
    at = np.where(idx >= 0, eq[np.clip(idx, 0, None)], result.initial_capital)
    values = np.concatenate(([result.initial_capital], at))
    values[-1] = result.final_equity
    rets = values[1:] / values[:-1] - 1.0
    return WindowPerf(
        net_return=result.net_return,
        max_drawdown=result.max_drawdown,
        n_trades=result.n_trades,
        returns=tuple(float(x) for x in rets),
        start_ms=start_ms,
        end_ms=end_ms,
    )


@dataclass(frozen=True)
class AgentRecord:
    genome_hash: str
    windows: tuple[WindowPerf, ...]
    regime_pnl: Mapping[str, float] = field(default_factory=dict)
    regime_trades: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class VaultPerf:
    net_return: float
    max_drawdown: float
    n_trades: int
    btc_hold_return: float


# --- statistiques -------------------------------------------------------------------------------


def _sharpe(r: FloatArray) -> float:
    """Sharpe par periode (ecart-type corrige), 0 si moins de 2 points ou variance nulle."""
    if r.shape[0] < 2:
        return 0.0
    sd = float(np.std(r, ddof=1))
    return float(np.mean(r)) / sd if sd > _EPS_STD else 0.0


def _concat(windows: Sequence[WindowPerf]) -> FloatArray:
    if not windows:
        return np.empty(0)
    return np.concatenate([np.asarray(w.returns, dtype=np.float64) for w in windows])


def oos_sharpe(windows: Sequence[WindowPerf], period_minutes: int = 60) -> float:
    """Sharpe annualise des fenetres de test chainees."""
    return _sharpe(_concat(windows)) * math.sqrt(MINUTES_PER_YEAR / period_minutes)


def leave_one_out_sharpe(windows: Sequence[WindowPerf], period_minutes: int = 60) -> float | None:
    """Minimum des Sharpe annualises obtenus en retirant chaque fenetre de test a tour de role."""
    if len(windows) < 2:
        return None
    vals = [
        oos_sharpe([w for i, w in enumerate(windows) if i != k], period_minutes)
        for k in range(len(windows))
    ]
    return min(vals)


def _moments(r: FloatArray) -> tuple[float, float]:
    """Asymetrie et kurtosis (non centree : 3 pour une loi normale)."""
    sd = float(np.std(r))
    if r.shape[0] < 2 or sd <= _EPS_STD:
        return 0.0, 3.0
    z = (r - float(np.mean(r))) / sd
    return float(np.mean(z**3)), float(np.mean(z**4))


def expected_max_sharpe(n_trials: int, sr_variance: float) -> float:
    """Sharpe maximum attendu sous l'hypothese nulle apres n_trials essais (SR0 du DSR)."""
    if n_trials <= 1 or sr_variance <= 0.0:
        return 0.0
    n = float(n_trials)
    a = _NORMAL.inv_cdf(1.0 - 1.0 / n)
    b = _NORMAL.inv_cdf(1.0 - 1.0 / (n * math.e))
    return math.sqrt(sr_variance) * ((1.0 - EULER_GAMMA) * a + EULER_GAMMA * b)


def deflated_sharpe(
    sr: float, n_obs: int, skew: float, kurtosis: float, n_trials: int, sr_variance: float
) -> float:
    """Deflated Sharpe Ratio (Bailey et Lopez de Prado, 2014). `sr` est par periode."""
    if n_obs < 2:
        return 0.0
    sr0 = expected_max_sharpe(n_trials, sr_variance)
    denom = max(1.0 - skew * sr + (kurtosis - 1.0) / 4.0 * sr * sr, 1e-12)
    return _NORMAL.cdf((sr - sr0) * math.sqrt(n_obs - 1) / math.sqrt(denom))


@dataclass(frozen=True)
class PboResult:
    pbo: float  # PBO classique de la generation
    n_combinations: int
    agent_overfit: FloatArray  # par colonne, NaN si jamais au-dessus de la mediane IS


def _sharpe_sums(s1: FloatArray, s2: FloatArray, n: FloatArray) -> FloatArray:
    mean = s1 / n
    var = np.maximum((s2 - s1 * mean) / np.maximum(n - 1.0, 1.0), 0.0)
    sd = np.sqrt(var)
    return np.where(sd > _EPS_STD, mean / np.where(sd > _EPS_STD, sd, 1.0), 0.0)


def _relative_rank(x: FloatArray) -> FloatArray:
    """Rang moyen (ex aequo moyennes) par ligne, divise par N + 1."""
    import pandas as pd

    ranks = pd.DataFrame(x).rank(axis=1, method="average").to_numpy(dtype=np.float64)
    out: FloatArray = ranks / (x.shape[1] + 1.0)
    return out


def pbo_cscv(matrix: FloatArray, n_blocks: int = 16, chunk: int = 2048) -> PboResult | None:
    """PBO par CSCV sur une matrice (periodes x agents). None si non calculable (moins de 2
    agents, nombre de blocs impair ou trop peu d'observations)."""
    m = np.asarray(matrix, dtype=np.float64)
    if m.ndim != 2:
        raise ValueError("matrice periodes x agents attendue")
    t, n = m.shape
    if n < 2 or n_blocks < 2 or n_blocks % 2 or t < 2 * n_blocks:
        return None
    blocks = np.array_split(np.arange(t), n_blocks)
    s1 = np.stack([m[b].sum(axis=0) for b in blocks])
    s2 = np.stack([(m[b] ** 2).sum(axis=0) for b in blocks])
    cnt = np.array([float(len(b)) for b in blocks])
    combos = np.array(list(itertools.combinations(range(n_blocks), n_blocks // 2)))
    n_comb = int(combos.shape[0])
    mask = np.zeros((n_comb, n_blocks))
    mask[np.arange(n_comb)[:, None], combos] = 1.0
    tot1, tot2, totn = s1.sum(axis=0), s2.sum(axis=0), float(cnt.sum())
    overfit = np.zeros(n)
    top = np.zeros(n)
    below = 0
    for start in range(0, n_comb, chunk):
        mk = mask[start : start + chunk]
        is1, is2, isn = mk @ s1, mk @ s2, (mk @ cnt)[:, None]
        sr_is = _sharpe_sums(is1, is2, isn)
        sr_oos = _sharpe_sums(tot1 - is1, tot2 - is2, totn - isn)
        w_is = _relative_rank(sr_is)
        w_oos = _relative_rank(sr_oos)
        best = np.argmax(sr_is, axis=1)
        below += int(np.sum(w_oos[np.arange(mk.shape[0]), best] <= 0.5))  # logit <= 0
        is_top = w_is > 0.5
        top += is_top.sum(axis=0)
        overfit += (is_top & (w_oos <= 0.5)).sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        agent = np.where(top > 0, overfit / np.where(top > 0, top, 1.0), np.nan)
    return PboResult(below / n_comb, n_comb, agent)


# --- verdicts -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Reason:
    code: str
    text: str


@dataclass(frozen=True)
class AgentMetrics:
    n_windows: int
    n_trades: int
    net_return: float  # rendement compose des fenetres de test, frais inclus
    max_drawdown: float
    btc_hold_return: float
    sharpe: float  # annualise
    sharpe_period: float
    dsr: float
    loo_sharpe: float | None
    pbo: float | None
    robustness: float | None
    neighbors: int
    regimes_active: int
    regimes_positive: int
    winning_windows: int
    window_returns: tuple[float, ...]
    regime_pnl: tuple[tuple[str, float], ...]
    components: tuple[tuple[str, float], ...]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Verdict:
    genome_hash: str
    verdict: str  # promote | mutate | kill
    score: float
    eliminated_by: str | None  # premier eliminatoire echoue (arena_results.eliminated_by)
    reasons: tuple[Reason, ...]
    metrics: AgentMetrics
    vault: VaultPerf | None
    vault_state: str  # pass | near_miss | fail | missing | consumed | skipped

    @property
    def reason_text(self) -> str:
        return " ; ".join(r.text for r in self.reasons)


@dataclass(frozen=True)
class Judgement:
    verdicts: tuple[Verdict, ...]
    pbo: float | None  # PBO classique de la generation
    pbo_combinations: int
    n_trials: int
    sr_variance: float
    btc_hold_return: float

    def by_hash(self) -> dict[str, Verdict]:
        return {v.genome_hash: v for v in self.verdicts}

    def candidates(self) -> list[str]:
        """Agents a completer (voisins, coffre-fort) : tous ceux qui ne sont pas tues."""
        return [v.genome_hash for v in self.verdicts if v.verdict != VERDICT_KILL]

    def counts(self) -> dict[str, int]:
        out = {VERDICT_PROMOTE: 0, VERDICT_MUTATE: 0, VERDICT_KILL: 0}
        for v in self.verdicts:
            out[v.verdict] += 1
        return out


def _num(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def _pct(x: float) -> str:
    return f"{x * 100:+.1f} %".replace(".", ",")


def _compound(rets: Sequence[float]) -> float:
    return float(np.prod(1.0 + np.asarray(rets, dtype=np.float64))) - 1.0


def _clip01(x: float) -> float:
    return min(1.0, max(0.0, x))


def _vault_state(
    vault: VaultPerf | None, p: JudgeParams, consumed: bool = False
) -> tuple[str, Reason | None]:
    if consumed:
        return VAULT_CONSUMED, Reason(
            "vault_consumed",
            "coffre-fort deja consomme par la lignee : promotion impossible avant un coffre-fort "
            "plus recent",
        )
    if vault is None:
        return "missing", Reason("vault_missing", "coffre-fort non evalue")
    # ADR-035 : battre BTC conserve suffit (marche en baisse : perdre moins que lui) ; en
    # absolu, il faut aussi un gain positif
    target = vault.btc_hold_return if p.relative_to_market else max(0.0, vault.btc_hold_return)
    dd_ok = vault.max_drawdown >= -p.max_drawdown
    btc = f"BTC conserve {_pct(vault.btc_hold_return)}"
    if vault.net_return > target and dd_ok:
        return "pass", Reason(
            "vault_pass", f"coffre-fort reussi : {_pct(vault.net_return)} contre {btc}"
        )
    if dd_ok and target - vault.net_return <= p.vault_near_miss:
        return "near_miss", Reason(
            "vault_near_miss",
            f"coffre-fort rate de peu : {_pct(vault.net_return)} contre {btc} "
            f"(ecart tolere {_num(p.vault_near_miss * 100, 1)} %)",
        )
    return "fail", Reason(
        "vault_failed",
        f"coffre-fort rate : {_pct(vault.net_return)}, drawdown {_pct(vault.max_drawdown)}, {btc}",
    )


def _check_inputs(agents: Sequence[AgentRecord], btc_hold: Sequence[WindowPerf]) -> None:
    n_win = len(btc_hold)
    if n_win == 0:
        raise ValueError("aucune fenetre de test")
    ref = [len(w.returns) for w in agents[0].windows]
    for a in agents:
        if len(a.windows) != n_win:
            raise ValueError(f"{a.genome_hash[:10]} : {len(a.windows)} fenetres, {n_win} attendues")
        if [len(w.returns) for w in a.windows] != ref:
            raise ValueError(f"{a.genome_hash[:10]} : grilles de rendements differentes")


def judge_generation(
    agents: Sequence[AgentRecord],
    btc_hold: Sequence[WindowPerf],
    params: JudgeParams | None = None,
    n_trials: int | None = None,
    neighbors: Mapping[str, Sequence[float]] | None = None,
    vault: Mapping[str, VaultPerf] | None = None,
    vault_consumed: Collection[str] = (),
    lineages: Mapping[str, str] | None = None,
) -> Judgement:
    """Verdicts d'une generation (agents hors temoins), dans l'ordre recu. Pur et idempotent.

    `n_trials` : nombre d'essais du DSR (cumule par le run nocturne, par defaut len(agents)).
    `neighbors` : Sharpe annualises des voisins de chaque agent (`oos_sharpe`).
    `vault` : resultat du coffre-fort de chaque candidat.
    `vault_consumed` : agents dont la lignee a deja consomme ce coffre-fort (jamais promus).
    `lineages` : lignee de chaque agent, pour le plafond de promotions (sinon, pas de plafond).
    """
    p = params or JudgeParams()
    btc_ret = _compound([w.net_return for w in btc_hold])
    trials = max(1, n_trials if n_trials is not None else len(agents))
    if not agents:
        return Judgement((), None, 0, trials, 0.0, btc_ret)
    _check_inputs(agents, btc_hold)
    ppy = MINUTES_PER_YEAR / p.period_minutes
    matrix = np.column_stack([_concat(a.windows) for a in agents])
    n_obs = int(matrix.shape[0])
    sr_period = np.array([_sharpe(matrix[:, j]) for j in range(matrix.shape[1])])
    sr_var = float(np.var(np.sort(sr_period), ddof=1)) if len(agents) > 1 else 0.0
    pbo = pbo_cscv(matrix, p.pbo_blocks)
    neigh = neighbors or {}
    vaults = vault or {}
    consumed = set(vault_consumed)
    w = p.weights

    verdicts: list[Verdict] = []
    for j, a in enumerate(agents):
        rets = matrix[:, j]
        n_trades = int(sum(x.n_trades for x in a.windows))
        win_rets = tuple(x.net_return for x in a.windows)
        net = _compound(win_rets)
        chained = np.concatenate(([1.0], np.cumprod(1.0 + rets)))
        dd = min(min(x.max_drawdown for x in a.windows), _max_dd(chained))
        sr = float(sr_period[j])
        sharpe = sr * math.sqrt(ppy)
        skew, kurt = _moments(rets)
        dsr = deflated_sharpe(sr, n_obs, skew, kurt, trials, sr_var)
        loo = leave_one_out_sharpe(a.windows, p.period_minutes)
        pbo_j: float | None = None
        if pbo is not None and not math.isnan(float(pbo.agent_overfit[j])):
            pbo_j = float(pbo.agent_overfit[j])
        nb = list(neigh.get(a.genome_hash, ()))
        robustness: float | None = None
        if nb:
            robustness = float(np.median(nb)) / sharpe if sharpe > 0 else 0.0
        wins = sum(1 for x in win_rets if x > 0)
        active = sorted(k for k, c in a.regime_trades.items() if c >= p.regime_min_trades)
        positive = [k for k in active if a.regime_pnl.get(k, 0.0) > 0]

        comps: dict[str, float] = {
            "dsr": _clip01(dsr),
            "sharpe": _clip01(sharpe / p.sharpe_target),
            "loo": _clip01(loo / p.sharpe_target) if loo is not None else 0.0,
            "regimes": len(positive) / len(active) if active else 0.0,
            "windows": wins / len(a.windows),
        }
        weights = {
            "dsr": w.dsr, "sharpe": w.sharpe, "loo": w.loo, "regimes": w.regimes,
            "windows": w.windows,
        }  # fmt: skip
        if robustness is not None:  # sinon : score provisoire, sans la robustesse
            comps["robustness"] = _clip01(robustness)
            weights["robustness"] = w.robustness
        total_w = sum(weights.values())
        score = sum(weights[k] * comps[k] for k in comps) / total_w if total_w > 0 else 0.0

        metrics = AgentMetrics(
            n_windows=len(a.windows),
            n_trades=n_trades,
            net_return=net,
            max_drawdown=dd,
            btc_hold_return=btc_ret,
            sharpe=sharpe,
            sharpe_period=sr,
            dsr=dsr,
            loo_sharpe=loo,
            pbo=pbo_j,
            robustness=robustness,
            neighbors=len(nb),
            regimes_active=len(active),
            regimes_positive=len(positive),
            winning_windows=wins,
            window_returns=win_rets,
            regime_pnl=tuple(sorted((k, float(v)) for k, v in a.regime_pnl.items())),
            components=tuple(sorted(comps.items())),
        )

        # eliminatoires
        elims: list[Reason] = []
        if n_trades < p.min_trades:
            elims.append(Reason(
                "min_trades",
                f"trop peu de trades : {n_trades} sur les fenetres de test "
                f"(minimum {p.min_trades})",
            ))  # fmt: skip
        if dd < -p.max_drawdown:
            elims.append(Reason(
                "max_drawdown",
                f"drawdown maximal {_pct(dd)} au-dela de la limite de {_pct(-p.max_drawdown)}",
            ))  # fmt: skip
        # ADR-035 : juge par rapport au marche, un agent qui perd moins que BTC conserve reste
        # en lice (son Sharpe negatif pese sur le score) ; en absolu, il faut un gain net
        if not p.relative_to_market and net <= 0:
            elims.append(Reason("net_loss", f"gain net apres frais nul ou negatif : {_pct(net)}"))
        if not p.relative_to_market and net <= 0:
            elims.append(Reason(
                "below_cash",
                f"pas au-dessus du temoin ne rien faire : {_pct(net)} contre {_pct(0.0)}",
            ))  # fmt: skip
        if net <= btc_ret:
            elims.append(Reason(
                "below_btc_hold",
                f"pas au-dessus du temoin BTC conserve : {_pct(net)} contre {_pct(btc_ret)}",
            ))  # fmt: skip
        if pbo_j is not None and pbo_j > p.max_pbo:
            elims.append(Reason(
                "overfit",
                f"probabilite de surapprentissage {_num(pbo_j * 100, 0)} % "
                f"(CSCV, maximum {_num(p.max_pbo * 100, 0)} %)",
            ))  # fmt: skip
        if elims:
            verdicts.append(
                Verdict(a.genome_hash, VERDICT_KILL, score, elims[0].code, tuple(elims),
                        metrics, vaults.get(a.genome_hash), "skipped")
            )  # fmt: skip
            continue

        # fragilites
        fragile: list[Reason] = []
        if robustness is None:
            fragile.append(Reason("robustness_unknown", "robustesse non mesuree : voisins "
                                  "non simules"))  # fmt: skip
        elif robustness < p.robustness_min:
            fragile.append(Reason(
                "fragile_robustness",
                f"robustesse insuffisante : la mediane des {len(nb)} voisins vaut "
                f"{_num(robustness * 100, 0)} % du Sharpe de l'agent "
                f"(minimum {_num(p.robustness_min * 100, 0)} %)",
            ))  # fmt: skip
        if loo is None:
            fragile.append(Reason("fragile_loo", "Sharpe en retirant une fenetre non calculable "
                                  "(une seule fenetre de test)"))  # fmt: skip
        elif loo < p.loo_sharpe_min:
            fragile.append(Reason(
                "fragile_loo",
                f"Sharpe en retirant une fenetre insuffisant : {_num(loo)} "
                f"(minimum {_num(p.loo_sharpe_min)}, Sharpe complet {_num(sharpe)})",
            ))  # fmt: skip
        if p.require_multi_regime and len(positive) < 2:
            names = ", ".join(REGIME_LABELS.get(k, k) for k in positive) or "aucun"
            fragile.append(Reason(
                "fragile_regime",
                f"tenue par regime insuffisante : positif dans {len(positive)} regime(s) "
                f"({names}) sur {len(active)} actif(s)",
            ))  # fmt: skip
        state, vault_reason = _vault_state(vaults.get(a.genome_hash), p, a.genome_hash in consumed)
        summary = Reason(
            "eliminatories_passed",
            f"eliminatoires passees : {n_trades} trades, drawdown {_pct(dd)}, {_pct(net)} net "
            f"contre {_pct(btc_ret)} pour BTC conserve",
        )
        score_txt = f"score {_num(score)}"
        if score >= p.promote_score and not fragile and state == "pass":
            reasons = [
                summary,
                Reason("score_ok", f"{score_txt} au-dessus du seuil {_num(p.promote_score)}"),
            ]
            if vault_reason is not None:
                reasons.append(vault_reason)
            verdict = VERDICT_PROMOTE
        elif state == "fail":
            reasons = [vault_reason] if vault_reason is not None else []
            reasons.extend(fragile)
            verdict = VERDICT_KILL
        elif score >= p.mutate_score:
            reasons = list(fragile)
            if score < p.promote_score:
                reasons.append(Reason(
                    "score_below_promote",
                    f"{score_txt} sous le seuil de promotion {_num(p.promote_score)}",
                ))  # fmt: skip
            if vault_reason is not None and state != "pass":
                reasons.append(vault_reason)
            verdict = VERDICT_MUTATE
        else:
            reasons = [Reason(
                "score_low", f"{score_txt} sous le seuil de mutation {_num(p.mutate_score)}"
            ), *fragile]  # fmt: skip
            verdict = VERDICT_KILL
        verdicts.append(
            Verdict(a.genome_hash, verdict, score, None, tuple(reasons), metrics,
                    vaults.get(a.genome_hash), state)
        )  # fmt: skip

    final = (
        apply_lineage_cap(verdicts, lineages, p.max_promotions_per_lineage)
        if lineages is not None
        else tuple(verdicts)
    )
    return Judgement(
        verdicts=final,
        pbo=pbo.pbo if pbo is not None else None,
        pbo_combinations=pbo.n_combinations if pbo is not None else 0,
        n_trials=trials,
        sr_variance=sr_var,
        btc_hold_return=btc_ret,
    )


def apply_lineage_cap(
    verdicts: Sequence[Verdict], lineages: Mapping[str, str], max_per_lineage: int
) -> tuple[Verdict, ...]:
    """Plafond de promotions par lignee (ADR-032), ordre conserve. Par score decroissant, les
    `max_per_lineage` premiers `promote` de chaque lignee le restent ; les suivants passent en
    `mutate` avec le motif `lineage_cap`. Un agent absent de `lineages` est sa propre lignee."""
    out = list(verdicts)
    kept: Counter[str] = Counter()
    order = sorted(range(len(out)), key=lambda i: (-out[i].score, out[i].genome_hash))
    for i in order:
        v = out[i]
        if v.verdict != VERDICT_PROMOTE:
            continue
        lineage = lineages.get(v.genome_hash, v.genome_hash)
        if kept[lineage] < max_per_lineage:
            kept[lineage] += 1
            continue
        cap = Reason(
            "lineage_cap",
            f"plafond de la lignee {lineage[:10]} atteint : {max_per_lineage} promotions par "
            f"generation, gardees pour ses meilleurs scores",
        )
        out[i] = replace(v, verdict=VERDICT_MUTATE, reasons=(cap, *v.reasons))
    return tuple(out)
