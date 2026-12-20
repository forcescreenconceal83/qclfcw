# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Simulateur fin de l'arene (ADR-031, P6) : un agent sur une fenetre de bougies minute. Pur.

Regles d'execution :
- decision a la cloture de la bougie i, execution a partir de la bougie i + 1 ;
- ordre limite post-only au prix limite (achat : close x (1 - decalage), vente : close x
  (1 + decalage)) : rejete s'il traverserait le carnet a l'ouverture de i + 1 (achat au-dessus
  de l'ask, vente sous le bid), rempli seulement si une bougie suivante traverse strictement le
  prix (plus bas < limite a l'achat, plus haut > limite a la vente), sinon annule apres
  `limit_ttl_minutes` et compte comme non execute ;
- frais : maker 0 %, taker 0,09 % (Revolut X) ; les ordres au marche paient en plus le
  demi-spread estime de la paire et un slippage parametrable ;
- stop (declenche des que le plus bas touche le prix, execution au marche, a l'ouverture si
  elle est deja sous le stop), prise de profit (limite maker pour un genome limite, marche pour
  un genome marche), duree maximale (marche a l'ouverture) et fin de fenetre (marche au close)
  sont des sorties forcees ; une sortie sur signal non remplie a l'echeance est forcee au marche ;
- dans une meme bougie : evenements a l'ouverture, puis stop, puis prise de profit et ordres
  limite (hypothese pessimiste), puis decisions a la cloture.

Les instants d'execution ne dependent pas de la taille ; les tailles sont calculees ensuite, dans
l'ordre chronologique, avec l'equity a la cloture de la bougie de decision (taille x equity).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.arena.bricks.compute import PairContext
from app.arena.bricks.conditions import evaluate, snapshot
from app.arena.bricks.exits import (
    first_above,
    first_at_or_above,
    first_at_or_below,
    first_below,
    next_true_index,
    stop_price,
    take_profit_price,
)
from app.arena.bricks.external import Externals
from app.arena.genome import AnyGenome, RuleGenome, WitnessGenome, genome_hash
from app.arena.market import MarketWindow, PairBars
from app.arena.store import STEP_MS, FloatArray, IntArray

# Revolut X (verifie dans app/revolutx/execution.py, TAKER_FEE) : maker 0 % en post-only
REVOLUTX_MAKER_FEE = 0.0
REVOLUTX_TAKER_FEE = 0.0009
BTC_PAIR = "BTC/USDT"

# phases d'une bougie, dans l'ordre
PH_OPEN, PH_STOP, PH_LIMIT, PH_END, PH_CLOSE = 0, 1, 2, 3, 4


@dataclass(frozen=True)
class SimParams:
    initial_capital: float = 1000.0
    maker_fee: float = REVOLUTX_MAKER_FEE
    taker_fee: float = REVOLUTX_TAKER_FEE
    market_slippage: float = 0.0005  # fraction, ordres au marche
    spreads: Mapping[str, float] = field(default_factory=dict)  # spread complet par paire
    default_spread: float = 0.0002
    adverse_horizon: int = 5  # minutes apres un fill limite
    max_equity_points: int = 2000
    # journal des ordres d'entree non executes (etage 2, `arena/paper.py`) ; sans effet sur le
    # resultat, desactive pour les passes de l'etage 1
    record_orders: bool = False

    def half_spread(self, pair: str) -> float:
        return self.spreads.get(pair, self.default_spread) / 2.0


@dataclass(frozen=True)
class TradeRecord:
    pair: str
    decision_ts: int
    entry_ts: int
    entry_price: float
    entry_liquidity: str  # maker | taker
    qty: float
    exit_decision_ts: int | None
    exit_ts: int
    exit_price: float
    exit_liquidity: str
    # signal | signal_timeout | signal_rejected | stop | take_profit | max_hold | end
    exit_reason: str
    fees: float
    pnl: float  # net de frais
    return_pct: float  # pnl / (cout d'entree frais compris)
    inputs: dict[str, Any]


@dataclass(frozen=True)
class UnfilledOrder:
    """Ordre limite d'entree non execute : rejete (post-only), expire apres son delai, ou encore
    en attente a la derniere bougie de la fenetre (il peut etre rempli si la fenetre s'allonge)."""

    pair: str
    decision_ts: int
    limit_price: float
    status: str  # rejected | expired | pending
    expires_ts: int  # ouverture de la derniere bougie ou il peut etre rempli (ms)


@dataclass(frozen=True)
class SimResult:
    genome_hash: str
    initial_capital: float
    final_equity: float
    net_return: float
    max_drawdown: float
    n_trades: int
    n_orders: int  # ordres d'entree et de sortie sur signal envoyes
    n_unfilled: int  # ordres limite jamais executes (annules ou rejetes)
    n_rejected: int  # rejets post-only (inclus dans n_unfilled)
    fees_paid: float
    maker_fills: int
    taker_fills: int
    adverse_selection: float | None  # rendement moyen signe N minutes apres un fill limite
    adverse_samples: int
    exposure: float  # part des bougies avec au moins une position
    equity_ts: list[int]
    equity: list[float]
    trades: list[TradeRecord]
    unfilled_entries: list[UnfilledOrder] = field(default_factory=list)  # si record_orders


@dataclass
class _Leg:
    pair: str
    decision: int
    order_type: str
    ref_price: float  # prix de reference de la taille (limite ou close de decision)
    entry: int
    entry_phase: int
    entry_price: float
    entry_liq: str
    exit: int
    exit_phase: int
    exit_price: float
    exit_liq: str
    exit_reason: str
    exit_decision: int | None
    inputs: dict[str, Any]
    all_in: bool = False
    qty: float = 0.0
    entry_fee: float = 0.0
    exit_fee: float = 0.0
    skipped: bool = False


@dataclass
class _Counts:
    orders: int = 0
    unfilled: int = 0
    rejected: int = 0
    log: list[UnfilledOrder] | None = None  # ordres d'entree non executes (record_orders)


def _pair_path(
    g: RuleGenome,
    pair: str,
    ts: IntArray,
    bars: PairBars,
    ctx: PairContext,
    p: SimParams,
    ghash: str,
    counts: _Counts,
) -> list[_Leg]:
    """Trajectoire d'une paire sans tenir compte de la taille : ordres, fills et sorties."""
    n = int(ts.shape[0])
    o, h, lo, c = bars.open, bars.high, bars.low, bars.close
    entry_mask = evaluate(g.entry, ctx.series)
    exit_mask = evaluate(g.exit, ctx.series) if g.exit is not None else np.zeros(n, dtype=bool)
    next_entry = next_true_index(entry_mask)
    next_exit = next_true_index(exit_mask)
    half = p.half_spread(pair)
    slip = p.market_slippage
    off = g.limit_offset_bps / 10_000.0
    ttl = g.limit_ttl_minutes
    limit_mode = g.order_type == "limit"

    def sell_mkt(price: float) -> float:
        return price * (1.0 - half - slip)

    legs: list[_Leg] = []
    t = 0
    while t < n - 1:
        i = int(next_entry[t])
        if i >= n - 1:
            break
        counts.orders += 1
        limit_price: float | None = None
        if not limit_mode:
            e, e_phase, entry_price, e_liq = (
                i + 1,
                PH_OPEN,
                float(o[i + 1]) * (1 + half + slip),
                "taker",
            )
        else:
            limit_price = float(c[i]) * (1.0 - off)
            if limit_price >= float(o[i + 1]) * (1.0 + half):
                counts.unfilled += 1
                counts.rejected += 1
                if counts.log is not None:
                    counts.log.append(
                        UnfilledOrder(pair, int(ts[i]), limit_price, "rejected", int(ts[i + 1]))
                    )
                t = i + 1
                continue
            last = min(i + ttl, n - 1)
            j = first_below(lo, i + 1, last + 1, limit_price)
            if j is None:
                counts.unfilled += 1
                if counts.log is not None:
                    status = "expired" if i + ttl <= n - 1 else "pending"
                    counts.log.append(
                        UnfilledOrder(
                            pair, int(ts[i]), limit_price, status, int(ts[i]) + ttl * STEP_MS
                        )
                    )
                t = i + ttl
                continue
            e, e_phase, entry_price, e_liq = j, PH_LIMIT, limit_price, "maker"

        hold_end = e + g.max_hold_minutes
        horizon = min(n, hold_end)
        # candidats de sortie : (bougie, phase, priorite, prix, liquidite, motif, decision)
        cands: list[tuple[int, int, int, float, str, str, int | None]] = []
        s_price = stop_price(entry_price, g.stop_loss)
        js = first_at_or_below(lo, e, horizon, s_price)
        if js is not None:
            trigger = s_price if js == e else min(s_price, float(o[js]))
            cands.append((js, PH_STOP, 0, sell_mkt(trigger), "taker", "stop", None))
        tp_price = take_profit_price(entry_price, g.take_profit)
        if limit_mode:
            jt = first_above(h, e + 1, horizon, tp_price)
            if jt is not None:
                cands.append((jt, PH_LIMIT, 1, tp_price, "maker", "take_profit", None))
        else:
            jt = first_at_or_above(h, e + 1, horizon, tp_price)
            if jt is not None:
                trigger = max(tp_price, float(o[jt]))
                cands.append((jt, PH_LIMIT, 1, sell_mkt(trigger), "taker", "take_profit", None))
        if hold_end <= n - 1:
            cands.append(
                (hold_end, PH_OPEN, 0, sell_mkt(float(o[hold_end])), "taker", "max_hold", None)
            )
        signal_cand: tuple[int, int, int, float, str, str, int | None] | None = None
        signal_limit: float | None = None
        signal_rejected = False
        k = int(next_exit[e])
        if k < n - 1:
            if not limit_mode:
                signal_cand = (k + 1, PH_OPEN, 1, sell_mkt(float(o[k + 1])), "taker", "signal", k)
            else:
                signal_limit = float(c[k]) * (1.0 + off)
                if signal_limit <= float(o[k + 1]) * (1.0 - half):
                    signal_rejected = True
                    signal_cand = (
                        k + 1, PH_OPEN, 1, sell_mkt(float(o[k + 1])), "taker", "signal_rejected", k,
                    )  # fmt: skip
                else:
                    last = min(k + ttl, n - 1)
                    jx = first_above(h, k + 1, last + 1, signal_limit)
                    if jx is not None:
                        signal_cand = (jx, PH_LIMIT, 2, signal_limit, "maker", "signal", k)
                    elif k + ttl + 1 <= n - 1:
                        fx = k + ttl + 1
                        signal_cand = (
                            fx, PH_OPEN, 1, sell_mkt(float(o[fx])), "taker", "signal_timeout", k,
                        )  # fmt: skip
            if signal_cand is not None:
                cands.append(signal_cand)
        cands.append((n - 1, PH_END, 0, sell_mkt(float(c[n - 1])), "taker", "end", None))
        win = min(cands, key=lambda x: (x[0], x[1], x[2]))
        x_bar, x_phase, _, x_price, x_liq, x_reason, x_dec = win

        # ordre de sortie sur signal : envoye s'il est place avant l'evenement gagnant
        if k < n - 1 and (win is signal_cand or (x_bar, x_phase) >= (k + 1, PH_STOP)):
            counts.orders += 1
            if limit_mode and not (win is signal_cand and x_liq == "maker"):
                counts.unfilled += 1
                if signal_rejected:
                    counts.rejected += 1

        inputs: dict[str, Any] = {
            "genome_hash": ghash,
            "pair": pair,
            "order_type": g.order_type,
            "decision_ts": int(ts[i]),
            "close": float(c[i]),
            "limit_price": limit_price,
            "entry_bricks": snapshot(g.entry, ctx.series, i),
            "exit_bricks": snapshot(g.exit, ctx.series, x_dec) if x_dec is not None else {},
            "exit_limit_price": signal_limit if x_dec is not None else None,
        }
        legs.append(
            _Leg(
                pair=pair,
                decision=i,
                order_type=g.order_type,
                ref_price=limit_price if limit_price is not None else float(c[i]),
                entry=e,
                entry_phase=e_phase,
                entry_price=entry_price,
                entry_liq=e_liq,
                exit=x_bar,
                exit_phase=x_phase,
                exit_price=x_price,
                exit_liq=x_liq,
                exit_reason=x_reason,
                exit_decision=x_dec,
                inputs=inputs,
            )
        )
        if x_reason == "end":
            break
        t = x_bar
    return legs


def _hold_path(ts: IntArray, bars: PairBars, p: SimParams, ghash: str) -> list[_Leg]:
    n = int(ts.shape[0])
    half = p.half_spread(BTC_PAIR)
    slip = p.market_slippage
    inputs = {
        "genome_hash": ghash,
        "pair": BTC_PAIR,
        "order_type": "market",
        "decision_ts": int(ts[0]),
        "close": float(bars.close[0]),
        "witness": "btc_hold",
    }
    return [
        _Leg(
            pair=BTC_PAIR,
            decision=0,
            order_type="market",
            ref_price=float(bars.close[0]),
            entry=1,
            entry_phase=PH_OPEN,
            entry_price=float(bars.open[1]) * (1 + half + slip),
            entry_liq="taker",
            exit=n - 1,
            exit_phase=PH_END,
            exit_price=float(bars.close[n - 1]) * (1 - half - slip),
            exit_liq="taker",
            exit_reason="end",
            exit_decision=None,
            inputs=inputs,
            all_in=True,
        )
    ]


def _account(
    legs: list[_Leg], market: MarketWindow, size: float, p: SimParams
) -> tuple[FloatArray, dict[str, FloatArray]]:
    """Tailles, frais et tresorerie dans l'ordre chronologique ; renvoie les deltas de cash et de
    quantite par bougie."""
    n = len(market)
    events: list[tuple[int, int, int, int, str]] = []
    for idx, leg in enumerate(legs):
        events.append((leg.decision, PH_CLOSE, idx, 0, "decide"))
        events.append((leg.entry, leg.entry_phase, idx, 1, "entry"))
        # une sortie dans la bougie d'entree se traite apres l'entree (stop apres un fill limite)
        exit_phase = (
            leg.exit_phase if leg.exit != leg.entry else max(leg.exit_phase, leg.entry_phase)
        )
        events.append((leg.exit, exit_phase, idx, 2, "exit"))
    events.sort(key=lambda ev: (ev[0], ev[1], ev[2], ev[3]))
    cash = p.initial_capital
    holdings: dict[str, float] = {}
    cash_delta = np.zeros(n)
    qty_delta = {pair: np.zeros(n) for pair in market.bars}
    for bar, _, idx, _, kind in events:
        leg = legs[idx]
        if kind == "decide":
            equity = cash + sum(
                q * float(market.bars[pr].close[bar]) for pr, q in holdings.items() if q
            )
            leg.inputs["equity_at_decision"] = equity
            leg.qty = 0.0 if leg.all_in else size * equity / leg.ref_price
        elif kind == "entry":
            fee_rate = p.maker_fee if leg.entry_liq == "maker" else p.taker_fee
            unit = leg.entry_price * (1.0 + fee_rate)
            if leg.all_in or leg.qty * unit > cash:
                leg.qty = max(0.0, cash / unit)
            if leg.qty <= 1e-12:
                leg.skipped = True
                continue
            leg.entry_fee = leg.qty * leg.entry_price * fee_rate
            spent = leg.qty * leg.entry_price + leg.entry_fee
            cash -= spent
            cash_delta[bar] -= spent
            holdings[leg.pair] = holdings.get(leg.pair, 0.0) + leg.qty
            qty_delta[leg.pair][bar] += leg.qty
        else:
            if leg.skipped:
                continue
            fee_rate = p.maker_fee if leg.exit_liq == "maker" else p.taker_fee
            proceeds = leg.qty * leg.exit_price
            leg.exit_fee = proceeds * fee_rate
            cash += proceeds - leg.exit_fee
            cash_delta[bar] += proceeds - leg.exit_fee
            holdings[leg.pair] -= leg.qty
            qty_delta[leg.pair][bar] -= leg.qty
    return cash_delta, qty_delta


def simulate(
    genome: AnyGenome,
    market: MarketWindow,
    params: SimParams | None = None,
    externals: Externals | None = None,
    contexts: Mapping[str, PairContext] | None = None,
) -> SimResult:
    """Simule un agent sur la fenetre. `contexts` (facultatif) partage le cache des briques."""
    p = params or SimParams()
    n = len(market)
    if n < 2:
        raise ValueError("fenetre trop courte (au moins 2 bougies)")
    ghash = genome_hash(genome)
    counts = _Counts(log=[] if p.record_orders else None)
    legs: list[_Leg] = []
    size = 0.0
    if isinstance(genome, WitnessGenome):
        if genome.witness == "btc_hold":
            if BTC_PAIR not in market.bars:
                raise ValueError("le temoin btc_hold exige BTC/USDT dans la fenetre")
            legs = _hold_path(market.ts, market.bars[BTC_PAIR], p, ghash)
            counts.orders = 1
    else:
        missing = [pr for pr in genome.pairs if pr not in market.bars]
        if missing:
            raise ValueError(f"paires absentes de la fenetre : {', '.join(missing)}")
        size = genome.position_size
        for pair in genome.pairs:
            ctx = (contexts or {}).get(pair) or PairContext(
                pair, market.ts, market.bars[pair], externals
            )
            legs.extend(
                _pair_path(genome, pair, market.ts, market.bars[pair], ctx, p, ghash, counts)
            )

    cash_delta, qty_delta = _account(legs, market, size, p)
    cash = p.initial_capital + np.cumsum(cash_delta)
    equity = cash.copy()
    exposed = np.zeros(n, dtype=bool)
    for pair, dq in qty_delta.items():
        held = np.cumsum(dq)
        if np.any(dq):
            held[np.abs(held) < 1e-12] = 0.0
            equity += held * market.bars[pair].close
            exposed |= held > 0
    peak = np.maximum.accumulate(equity)
    max_dd = float(np.min(equity / peak - 1.0)) if n else 0.0

    trades: list[TradeRecord] = []
    for leg in legs:
        if leg.skipped:
            continue
        cost = leg.qty * leg.entry_price + leg.entry_fee
        pnl = leg.qty * leg.exit_price - leg.exit_fee - cost
        trades.append(
            TradeRecord(
                pair=leg.pair,
                decision_ts=int(market.ts[leg.decision]),
                entry_ts=int(market.ts[leg.entry]),
                entry_price=leg.entry_price,
                entry_liquidity=leg.entry_liq,
                qty=leg.qty,
                exit_decision_ts=(
                    int(market.ts[leg.exit_decision]) if leg.exit_decision is not None else None
                ),
                exit_ts=int(market.ts[leg.exit]),
                exit_price=leg.exit_price,
                exit_liquidity=leg.exit_liq,
                exit_reason=leg.exit_reason,
                fees=leg.entry_fee + leg.exit_fee,
                pnl=pnl,
                return_pct=pnl / cost if cost > 0 else 0.0,
                inputs=leg.inputs,
            )
        )

    # selection adverse : rendement signe (achat +, vente -) N minutes apres chaque fill limite
    adverse: list[float] = []
    for leg in legs:
        if leg.skipped:
            continue
        close = market.bars[leg.pair].close
        for bar, price, sign, liq in (
            (leg.entry, leg.entry_price, 1, leg.entry_liq),
            (leg.exit, leg.exit_price, -1, leg.exit_liq),
        ):
            hz = bar + p.adverse_horizon
            if liq == "maker" and hz < n:
                adverse.append(sign * (float(close[hz]) / price - 1.0))

    if n > p.max_equity_points:
        idx = np.unique(np.linspace(0, n - 1, p.max_equity_points).round().astype(np.int64))
    else:
        idx = np.arange(n, dtype=np.int64)
    final = float(equity[-1])
    return SimResult(
        genome_hash=ghash,
        initial_capital=p.initial_capital,
        final_equity=final,
        net_return=final / p.initial_capital - 1.0,
        max_drawdown=max_dd,
        n_trades=len(trades),
        n_orders=counts.orders,
        n_unfilled=counts.unfilled,
        n_rejected=counts.rejected,
        fees_paid=float(sum(t.fees for t in trades)),
        maker_fills=sum(
            (t.entry_liquidity == "maker") + (t.exit_liquidity == "maker") for t in trades
        ),
        taker_fills=sum(
            (t.entry_liquidity == "taker") + (t.exit_liquidity == "taker") for t in trades
        ),
        adverse_selection=float(np.mean(adverse)) if adverse else None,
        adverse_samples=len(adverse),
        exposure=float(exposed.mean()),
        equity_ts=[int(x) for x in market.ts[idx]],
        equity=[float(x) for x in equity[idx]],
        trades=trades,
        unfilled_entries=counts.log or [],
    )
