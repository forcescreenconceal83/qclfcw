# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Passe rapide de l'arene (ADR-031, P6) : toute la population avec vectorbt, frais pessimistes.

Hypotheses simplificatrices (volontairement pessimistes) par rapport au simulateur fin :
- tous les ordres au marche : taker 0,09 % plus un slippage pessimiste (spread compris) ;
- decision a la cloture de i, execution a l'ouverture de i + 1 (signaux decales d'une bougie) ;
- stop et prise de profit sur le prix d'execution, verifies a partir de la bougie suivant
  l'entree ; duree maximale et sortie sur signal a l'ouverture ; liquidation au close de la
  derniere bougie ;
- capital d'un agent reparti a parts egales entre ses paires (une colonne vectorbt par paire,
  sans tresorerie partagee), taille cible = taille du genome x nombre de paires de la colonne.

Classement par score rapide (rendement net + 0,5 x drawdown max, provisoire avant le juge du lot
10.6), puis selection du top N vers le simulateur fin ; les temoins passent toujours.

Calcul pur : pas d'entree-sortie. vectorbt et numba sont importes a la premiere utilisation.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.arena.bricks.compute import PairContext
from app.arena.bricks.conditions import BoolArray, evaluate
from app.arena.bricks.external import Externals
from app.arena.genome import AnyGenome, RuleGenome, WitnessGenome, genome_hash
from app.arena.market import MarketWindow
from app.arena.simulate import BTC_PAIR, REVOLUTX_TAKER_FEE
from app.arena.store import FloatArray

DEFAULT_TOP_N = 500
DRAWDOWN_WEIGHT = 0.5


@dataclass(frozen=True)
class SweepParams:
    initial_capital: float = 1000.0
    fee: float = REVOLUTX_TAKER_FEE
    slippage: float = 0.001  # pessimiste : demi-spread et slippage confondus
    agents_per_chunk: int = 4  # petits lots : plus rapide et moins de memoire (mesure du lot 10.5)
    max_cached_series: int = 512


@dataclass(frozen=True)
class FastResult:
    index: int  # position dans la liste d'entree
    genome_hash: str
    net_return: float
    max_drawdown: float
    n_trades: int
    score: float
    is_witness: bool = False


def fast_score(net_return: float, max_drawdown: float) -> float:
    """Score provisoire de la passe rapide : rendement net penalise par le drawdown."""
    return net_return + DRAWDOWN_WEIGHT * max_drawdown


_signal_func: Any = None


def _signal_func_nb() -> Any:
    """Fonction de signaux numba (compilee une fois par processus) : entree a plat, sortie sur
    signal, duree maximale ou derniere bougie."""
    global _signal_func
    if _signal_func is None:
        from numba import njit

        @njit  # type: ignore[misc]
        def signal_func_nb(
            c: Any, entries: Any, exits: Any, max_hold: Any, entry_bar: Any, last_i: int
        ) -> tuple[bool, bool, bool, bool]:
            i = c.i
            col = c.col
            if c.position_now > 0:
                if exits[i, col] or i - entry_bar[col] >= max_hold[col] or i == last_i:
                    return False, True, False, False
                return False, False, False, False
            if entries[i, col] and i < last_i:
                entry_bar[col] = i
                return True, False, False, False
            return False, False, False, False

        _signal_func = signal_func_nb
    return _signal_func


def _shift(mask: BoolArray) -> BoolArray:
    """Signal decide a la cloture de i -> execute a l'ouverture de i + 1."""
    out = np.zeros_like(mask)
    out[1:] = mask[:-1]
    return out


def _witness_result(
    index: int, g: WitnessGenome, market: MarketWindow, p: SweepParams
) -> FastResult:
    h = genome_hash(g)
    if g.witness == "cash" or BTC_PAIR not in market.bars:
        return FastResult(index, h, 0.0, 0.0, 0, 0.0, True)
    b = market.bars[BTC_PAIR]
    buy = float(b.open[1]) * (1 + p.slippage) * (1 + p.fee)
    qty = p.initial_capital / buy
    value = qty * b.close
    value[0] = p.initial_capital
    final = qty * float(b.close[-1]) * (1 - p.slippage) * (1 - p.fee)
    value[-1] = final
    peak = np.maximum.accumulate(value)
    dd = float(np.min(value / peak - 1.0))
    ret = final / p.initial_capital - 1.0
    return FastResult(index, h, ret, dd, 1, fast_score(ret, dd), True)


def _run_chunk(
    items: Sequence[tuple[int, RuleGenome]],
    market: MarketWindow,
    contexts: Mapping[str, PairContext],
    p: SweepParams,
) -> list[FastResult]:
    import vectorbt as vbt

    # le cache global de vectorbt garde chaque portefeuille en memoire : desactive pour l'arene
    vbt.settings.caching["enabled"] = False
    n = len(market)
    cols: list[tuple[int, str]] = []  # (rang de l'agent dans le lot, paire)
    for k, (_, g) in enumerate(items):
        cols.extend((k, pair) for pair in g.pairs)
    c_count = len(cols)
    entries = np.zeros((n, c_count), dtype=np.bool_)
    exits = np.zeros((n, c_count), dtype=np.bool_)
    o = np.empty((n, c_count))
    h = np.empty((n, c_count))
    lo = np.empty((n, c_count))
    cl = np.empty((n, c_count))
    sl = np.empty((1, c_count))
    tp = np.empty((1, c_count))
    size = np.empty((1, c_count))
    max_hold = np.empty(c_count, dtype=np.int64)
    init_cash = np.empty(c_count)
    group = np.empty(c_count, dtype=np.int64)
    masks: dict[tuple[str, str], BoolArray] = {}

    def mask_of(cond: Any, ctx: PairContext, key: str) -> BoolArray:
        m = masks.get((ctx.pair, key))
        if m is None:
            m = _shift(evaluate(cond, ctx.series))
            masks[(ctx.pair, key)] = m
        return m

    for j, (k, pair) in enumerate(cols):
        g = items[k][1]
        ctx = contexts[pair]
        bars = market.bars[pair]
        entries[:, j] = mask_of(g.entry, ctx, g.entry.model_dump_json())
        if g.exit is not None:
            exits[:, j] = mask_of(g.exit, ctx, g.exit.model_dump_json())
        o[:, j] = bars.open
        h[:, j] = bars.high
        lo[:, j] = bars.low
        cl[:, j] = bars.close
        sl[0, j] = g.stop_loss
        tp[0, j] = g.take_profit
        size[0, j] = min(1.0, g.position_size * len(g.pairs))
        max_hold[j] = g.max_hold_minutes
        init_cash[j] = p.initial_capital / len(g.pairs)
        group[j] = k
    price = o.copy()
    price[-1, :] = cl[-1, :]  # liquidation finale au close

    pf = vbt.Portfolio.from_signals(
        cl,
        signal_func_nb=_signal_func_nb(),
        signal_args=(entries, exits, max_hold, np.full(c_count, -1, dtype=np.int64), n - 1),
        size=size,
        size_type="percent",
        direction="longonly",
        price=price,
        open=o,
        high=h,
        low=lo,
        fees=p.fee,
        slippage=p.slippage,
        sl_stop=sl,
        tp_stop=tp,
        stop_entry_price="fillprice",
        init_cash=init_cash,
        cash_sharing=False,
        group_by=group,
        freq="1min",
    )
    # valeur par agent (T x agents) : drawdown calcule ici, plus rapide que les accesseurs
    value = np.asarray(pf.value(), dtype=np.float64).reshape(n, -1)
    final = value[-1]
    peak = np.maximum.accumulate(value, axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        dd = np.nanmin(value / peak - 1.0, axis=0)
    trades = np.asarray(pf.trades.count(), dtype=np.int64).reshape(-1)
    out: list[FastResult] = []
    for k, (index, g) in enumerate(items):
        ret = float(final[k]) / p.initial_capital - 1.0
        mdd = float(dd[k]) if math.isfinite(float(dd[k])) else 0.0
        out.append(
            FastResult(index, genome_hash(g), ret, mdd, int(trades[k]), fast_score(ret, mdd))
        )
    return out


def fast_pass(
    genomes: Sequence[AnyGenome],
    market: MarketWindow,
    params: SweepParams | None = None,
    externals: Externals | None = None,
    contexts: Mapping[str, PairContext] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> list[FastResult]:
    """Resultats de la passe rapide, dans l'ordre des genomes recus."""
    p = params or SweepParams()
    if len(market) < 2:
        raise ValueError("fenetre trop courte (au moins 2 bougies)")
    ctxs: dict[str, PairContext] = dict(contexts or {})
    results: list[FastResult] = []
    rules: list[tuple[int, RuleGenome]] = []
    for index, g in enumerate(genomes):
        if isinstance(g, WitnessGenome):
            results.append(_witness_result(index, g, market, p))
            continue
        missing = [pr for pr in g.pairs if pr not in market.bars]
        if missing:
            raise ValueError(f"paires absentes de la fenetre : {', '.join(missing)}")
        rules.append((index, g))
        for pr in g.pairs:
            if pr not in ctxs:
                ctxs[pr] = PairContext(
                    pr, market.ts, market.bars[pr], externals, p.max_cached_series
                )
    # regrouper les agents qui partagent leurs paires limite les calculs de briques
    rules.sort(key=lambda x: (tuple(x[1].pairs), x[0]))
    step = max(1, p.agents_per_chunk)
    for start in range(0, len(rules), step):
        results.extend(_run_chunk(rules[start : start + step], market, ctxs, p))
        if progress is not None:
            progress(min(start + step, len(rules)), len(rules))
    results.sort(key=lambda r: r.index)
    return results


def rank(results: Sequence[FastResult]) -> list[FastResult]:
    """Classement decroissant par score, puis par rendement net, puis par position."""
    return sorted(results, key=lambda r: (-r.score, -r.net_return, r.index))


def select_top(results: Sequence[FastResult], n: int = DEFAULT_TOP_N) -> list[int]:
    """Indices des n meilleurs agents vers la passe fine, plus les temoins (toujours inclus)."""
    ranked = [r for r in rank(results) if not r.is_witness]
    chosen = [r.index for r in ranked[: max(0, n)]]
    chosen.extend(r.index for r in results if r.is_witness)
    return sorted(set(chosen), key=lambda i: chosen.index(i))


def returns_of(results: Sequence[FastResult]) -> FloatArray:
    return np.array([r.net_return for r in results], dtype=np.float64)
