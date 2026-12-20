# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Runner papier de l'etage 2 de l'arene (ADR-031, lot 10.10), "Fake Engine de l'arene".

Les agents a l'etage 2 tradent en direct, minute par minute, sur les bougies recentes du store
(`data/arena/ohlcv`, job `arena_1m`) et sur les series externes en direct (previsions du zoo,
sentiment CryptoBERT, funding Bybit), dans un livre propre a l'arene (`arena_paper_books`,
`arena_paper_orders`, `arena_paper_fills`), separe du Fake Engine et des autres systemes.

**Meme moteur que l'etage 1.** A chaque passage, le runner rejoue l'agent avec le simulateur fin
(`arena/simulate.py`) sur toute la periode de son livre, de son debut (`anchor_ms`) a la derniere
bougie cloturee, briques echauffees (`warmup_days`) exactement comme la passe fine du run
nocturne (`nightly.SlicedContext`). Le simulateur est causal : une decision a la bougie i ne lit
que les bougies <= i, un ordre est execute a partir de i + 1, un ordre limite post-only n'est
rempli que si une bougie suivante le traverse strictement, et la taille depend de l'equite a la
decision. Allonger la fenetre ne change donc rien au passe : ce qui est deja ecrit reste vrai et
seules les nouvelles minutes produisent de nouveaux evenements. Sur des donnees passees, le
papier reproduit exactement le simulateur (test de coherence sur une fenetre rejouee).

Ce qui differe du simulateur, et seulement a la lecture du resultat :
- la sortie forcee "fin de fenetre" (motif `end`) n'existe pas en direct : c'est une position
  ouverte, marquee au dernier close (equite du livre sans frais de sortie) ;
- un ordre limite d'entree non rempli dont le delai court encore est un ordre ouvert (`open`),
  qui pourra etre rempli ou annule au passage suivant.

**Series externes en direct** : une prevision n'est utilisable qu'a partir de son calcul reel
(`asof`), et seulement si elle a ete calculee en direct (au plus `live_forecast_lag_minutes`
apres son instant de decision) ; les points recalcules apres coup ne servent jamais. Elle est
perimee 30 minutes apres son calcul (deux pas de la grille de 15 minutes). LightGBM n'a pas de
prevision en direct (ADR-031, lot 10.8) : ses predicats restent faux a l'etage 2. Sentiment et
funding : memes regles que le run nocturne (`arena/externals.py`).

**Livre** : 1 000 USD virtuels par agent par defaut (`Stage2Params.initial_usd`). Ordres et
fills sont ecrits de facon idempotente (`client_order_id` deterministe par livre, paire,
instant de decision et sens) avec les inputs vus a la decision (regle 3 de CLAUDE.md : genome,
briques, prix, equite) ; frais maker 0 % et taker 0,09 %, spread et slippage des ordres au
marche (regle 7). Un filigrane (`sync_from_ms`) evite de relire les ordres deja definitifs.

**Reprise** : idempotent ; apres une interruption, le passage suivant retraite toutes les minutes
manquees puisqu'il rejoue la periode du livre. Limites : un livre commence au plus
`max_catchup_hours` (24 h) avant son ouverture, meme si la promotion est plus ancienne ; la
periode rejouee est plafonnee a `max_window_days` (60 jours) : au-dela, le livre est clos et un
nouveau livre commence (l'agent doit a nouveau remplir les criteres).

**Retrogradation immediate** : a chaque passage, un agent dont le drawdown papier depasse le
drawdown maximal du juge redescend a l'etage 1 (`pipeline.apply_decision`). Les autres motifs
(echec net, expiration) et la promotion hebdomadaire sont dans `arena/pipeline.py`.

Aucun ordre reel, aucun appel LLM. Job `arena_paper` toutes les 5 minutes (le rythme des
bougies du store) ; sans numpy, il se met en veille.
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.arena import pipeline as pl
from app.arena.bricks.conditions import snapshot
from app.arena.bricks.external import Externals, ExternalSeries
from app.arena.externals import (
    ForecastSource,
    asset_of,
    exploitable_points,
    funding_external,
    read_funding,
    sentiment_external,
)
from app.arena.genome import RuleGenome, parse_genome, witness_genome
from app.arena.judge import oos_sharpe, window_perf
from app.arena.market import MarketWindow, align_candles
from app.arena.sentiment import read_sentiment
from app.arena.signals import SignalSeries, SignalStore
from app.arena.simulate import BTC_PAIR, SimParams, SimResult, TradeRecord, simulate
from app.arena.store import STEP_MS, Candles, CandleStore
from app.core.logging import get_logger
from app.models import ArenaGenome, ArenaPaperBook, ArenaPaperFill, ArenaPaperOrder

log = get_logger(__name__)

HOUR_MS = 3_600_000
DAY_MS = 86_400_000
FORECAST_STEP_MS = 15 * 60_000
PERIOD_MINUTES = 60  # pas des rendements du Sharpe papier (comme le juge)
EQUITY_POINTS = 500
BOOK_RUNNING, BOOK_CLOSED = "running", "closed"
WINDOW_CAP = "window_cap"

SessionFactory = Callable[[], Session]
FundingReader = Callable[[Sequence[str], int, int], dict[str, Any]]


# --- series externes en direct (pur) -------------------------------------------------------------


def live_forecast_external(
    sig: SignalSeries, source: ForecastSource, max_lag_ms: int
) -> ExternalSeries | None:
    """Prevision en direct : points posterieurs a la fin d'entrainement, calcules au plus
    `max_lag_ms` apres leur instant de decision, utilisables a partir de leur calcul (`asof`)."""
    if source.walk_forward:  # LightGBM : pas de prevision en direct
        return None
    ok = exploitable_points(sig, source)
    if not len(ok):
        return None
    lag = ok.asof - ok.ts
    keep = (lag >= 0) & (lag <= max_lag_ms)
    if not keep.any():
        return None
    live = ok.take(keep)
    return ExternalSeries(
        available_ts=live.asof.astype(np.int64),
        values=live.value.astype(np.float64),
        event_ts=live.ts.astype(np.int64),
        max_age_ms=2 * FORECAST_STEP_MS,
    )


def live_externals(
    signals: SignalStore,
    pairs: Sequence[str],
    start_ms: int,
    end_ms: int,
    forecasts: Sequence[ForecastSource],
    sentiment_cutoff_ms: int | None,
    funding: Mapping[str, tuple[Any, Any]] | None,
    max_lag_ms: int,
) -> Externals:
    """I/O : previsions en direct, sentiment et funding sur [start_ms, end_ms)."""
    fc: dict[tuple[str, str], ExternalSeries] = {}
    for src in forecasts:
        for pair in pairs:
            s = live_forecast_external(
                signals.read(src.key, pair, start_ms, end_ms), src, max_lag_ms
            )
            if s is not None:
                fc[(src.key, pair)] = s
    sent: dict[str, ExternalSeries] = {}
    if sentiment_cutoff_ms is not None:
        for pair in pairs:
            s = sentiment_external(
                read_sentiment(signals, asset_of(pair)), start_ms, end_ms, sentiment_cutoff_ms
            )
            if s is not None:
                sent[pair] = s
    fund: dict[str, ExternalSeries] = {}
    for pair, (ts, rates) in (funding or {}).items():
        s = funding_external(ts, rates)
        if s is not None:
            fund[pair] = s
    return Externals(forecasts=fc, sentiment=sent, funding=fund)


# --- simulation d'un agent (pur) ----------------------------------------------------------------


@dataclass(frozen=True)
class AgentRun:
    """Resultat du rejeu d'un agent sur la periode de son livre."""

    result: SimResult
    window: MarketWindow  # periode du livre (sans echauffement)
    params: SimParams
    contexts: Mapping[str, Any]
    last_close: Mapping[str, float]


def agent_window(
    genome: RuleGenome, candles: Mapping[str, Candles], anchor_ms: int, warmup_ms: int
) -> tuple[MarketWindow, int] | None:
    """Fenetre echauffee des paires de l'agent et indice de la premiere bougie du livre."""
    if any(p not in candles or not len(candles[p]) for p in genome.pairs):
        return None
    full = align_candles({p: candles[p] for p in genome.pairs})
    a = int(np.searchsorted(full.ts, anchor_ms - warmup_ms))
    s = int(np.searchsorted(full.ts, anchor_ms))
    warm = full.slice(a, len(full))
    return warm, s - a


def run_agent(
    genome: RuleGenome,
    candles: Mapping[str, Candles],
    externals: Externals | None,
    anchor_ms: int,
    initial_usd: float,
    warmup_ms: int,
    cache: int = 256,
) -> AgentRun | None:
    """Rejoue l'agent avec le simulateur fin, briques echauffees comme la passe fine du run
    nocturne. None tant que la periode du livre a moins de deux bougies."""
    from app.arena.nightly import SlicedContext

    got = agent_window(genome, candles, anchor_ms, warmup_ms)
    if got is None:
        return None
    warm, offset = got
    test = warm.slice(offset, len(warm))
    if len(test) < 2:
        return None
    ctxs = {p: SlicedContext(p, warm, offset, cache, externals) for p in genome.pairs}
    params = SimParams(
        initial_capital=initial_usd, max_equity_points=len(test) + 1, record_orders=True
    )
    res = simulate(genome, test, params, contexts=ctxs)
    last = {p: float(test.bars[p].close[-1]) for p in genome.pairs}
    return AgentRun(res, test, params, ctxs, last)


def btc_hold_return(candles: Mapping[str, Candles], anchor_ms: int) -> float | None:
    """Temoin "acheter et garder du BTC" sur la periode du livre (frais et slippage inclus)."""
    c = candles.get(BTC_PAIR)
    if c is None or not len(c):
        return None
    w = align_candles({BTC_PAIR: c})
    s = int(np.searchsorted(w.ts, anchor_ms))
    test = w.slice(s, len(w))
    if len(test) < 2:
        return None
    return simulate(witness_genome("btc_hold"), test, SimParams()).net_return


# --- etat du livre (pur) ------------------------------------------------------------------------


def _is_open(t: TradeRecord) -> bool:
    return t.exit_reason == "end"


def _fee_rate(p: SimParams, liquidity: str) -> float:
    return p.maker_fee if liquidity == "maker" else p.taker_fee


@dataclass(frozen=True)
class BookState:
    cash: float
    equity: float  # marquee au marche, sans frais de sortie des positions ouvertes
    fees: float
    n_closed: int
    holdings: dict[str, dict[str, Any]]
    net_return: float
    max_drawdown: float
    equity_curve: dict[str, list[Any]]
    sharpe: float | None
    days: float
    last_bar_ms: int


def book_state(run: AgentRun) -> BookState:
    """Tresorerie, positions ouvertes et equite marquee au marche du livre papier."""
    res, p = run.result, run.params
    cash = res.final_equity
    fees = 0.0
    holdings: dict[str, dict[str, Any]] = {}
    for t in res.trades:
        exit_fee = t.qty * t.exit_price * _fee_rate(p, t.exit_liquidity)
        if _is_open(t):
            # annule la sortie forcee de fin de fenetre : la position reste ouverte
            cash -= t.qty * t.exit_price - exit_fee
            fees += t.fees - exit_fee
            mark = run.last_close[t.pair]
            entry_cost = t.qty * t.entry_price + (t.fees - exit_fee)
            holdings[t.pair] = {
                "qty": t.qty,
                "entry_price": t.entry_price,
                "entry_ts": t.entry_ts,
                "mark": mark,
                "value_usd": t.qty * mark,
                "unrealized_usd": t.qty * mark - entry_cost,
            }
        else:
            fees += t.fees
    equity = cash + sum(h["value_usd"] for h in holdings.values())
    eq = np.asarray(res.equity, dtype=np.float64).copy()
    if eq.shape[0]:
        eq[-1] = equity
    peak = np.maximum.accumulate(eq) if eq.shape[0] else eq
    max_dd = float(np.min(eq / peak - 1.0)) if eq.shape[0] else 0.0
    ets = np.asarray(res.equity_ts, dtype=np.int64)
    n = int(eq.shape[0])
    idx = (
        np.unique(np.linspace(0, n - 1, EQUITY_POINTS).round().astype(np.int64))
        if n > EQUITY_POINTS
        else np.arange(n)
    )
    ts = run.window.ts
    start, end = int(ts[0]), int(ts[-1]) + STEP_MS
    sharpe: float | None = None
    if end - start >= 2 * PERIOD_MINUTES * 60_000:
        wp = window_perf(res, start, end, PERIOD_MINUTES)
        sharpe = oos_sharpe([wp], PERIOD_MINUTES)
    return BookState(
        cash=float(cash),
        equity=float(equity),
        fees=float(fees),
        n_closed=sum(1 for t in res.trades if not _is_open(t)),
        holdings=holdings,
        net_return=float(equity / res.initial_capital - 1.0),
        max_drawdown=min(0.0, max_dd),
        equity_curve={
            "ts": [int(x) for x in ets[idx]],
            "v": [round(float(x), 4) for x in eq[idx]],
        },
        sharpe=sharpe,
        days=(end - start) / DAY_MS,
        last_bar_ms=int(ts[-1]),
    )


# --- ordres et fills (I/O) ----------------------------------------------------------------------


def _dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, UTC)


def _dumps(x: Any) -> str:
    return json.dumps(x, separators=(",", ":"), default=str)


def client_order_id(book_id: int, pair: str, decision_ts: int, side: str) -> str:
    """Identifiant deterministe : un ordre par livre, paire, decision et sens."""
    return f"arena-{book_id}-{pair.replace('/', '')}-{decision_ts}-{side}"


def _cost_parts(
    price: float, qty: float, liquidity: str, side: str, run: AgentRun, pair: str
) -> tuple[float, float]:
    """Frais et cout du spread et du slippage d'un fill (USD)."""
    p = run.params
    fee = qty * price * _fee_rate(p, liquidity)
    if liquidity == "maker":
        return fee, 0.0
    k = p.half_spread(pair) + p.market_slippage
    raw = price / (1 + k) if side == "buy" else price / (1 - k)
    return fee, abs(price - raw) * qty


@dataclass
class SyncReport:
    orders: int = 0
    fills: int = 0
    updated: int = 0
    sync_from_ms: int = 0


@dataclass
class _Existing:
    orders: dict[str, ArenaPaperOrder] = field(default_factory=dict)
    filled: set[int] = field(default_factory=set)  # ordres qui ont deja un fill


def _existing(session: Session, book_id: int, since_ms: int) -> _Existing:
    ex = _Existing()
    since = _dt(since_ms)
    for o in session.execute(
        select(ArenaPaperOrder).where(
            ArenaPaperOrder.book_id == book_id, ArenaPaperOrder.ts >= since
        )
    ).scalars():
        if o.client_order_id:
            ex.orders[o.client_order_id] = o
    if ex.orders:
        ids = [o.id for o in ex.orders.values()]
        ex.filled = set(
            session.execute(
                select(ArenaPaperFill.order_id).where(ArenaPaperFill.order_id.in_(ids))
            ).scalars()
        )
    return ex


def sync_orders(
    session: Session, book: ArenaPaperBook, genome: RuleGenome, run: AgentRun, sync_from_ms: int
) -> SyncReport:
    """Ecrit les ordres et fills nouveaux ou modifies depuis `sync_from_ms` (idempotent).
    Renvoie aussi le nouveau filigrane : instant de la plus ancienne decision non definitive
    (position ouverte, ordre en attente), ou la derniere bougie."""
    rep = SyncReport()
    res = run.result
    ts = run.window.ts
    # l'ordre porte l'instant de decision (cloture de la bougie) : decision_ts + 1 minute
    ex = _existing(session, book.id, sync_from_ms + STEP_MS)
    pending: list[int] = []

    def upsert(coid: str, **values: Any) -> tuple[ArenaPaperOrder, bool]:
        row = ex.orders.get(coid)
        if row is None:
            row = ArenaPaperOrder(book_id=book.id, genome_id=book.genome_id, client_order_id=coid)
            for k, v in values.items():
                setattr(row, k, v)
            session.add(row)
            session.flush()
            ex.orders[coid] = row
            rep.orders += 1
            return row, True
        changed = False
        for k in ("status", "filled_qty", "closed_at", "reason", "qty"):
            if k in values and getattr(row, k) != values[k]:
                setattr(row, k, values[k])
                changed = True
        rep.updated += int(changed)
        return row, False

    def fill(order: ArenaPaperOrder, **values: Any) -> None:
        if order.id in ex.filled:
            return
        session.add(ArenaPaperFill(order_id=order.id, book_id=book.id, **values))
        ex.filled.add(order.id)
        rep.fills += 1

    for t in res.trades:
        if t.decision_ts < sync_from_ms:
            continue
        is_open = _is_open(t)
        if is_open:
            pending.append(t.decision_ts)
        limit = t.inputs.get("limit_price")
        entry_inputs = {k: v for k, v in t.inputs.items() if not k.startswith("exit_")}
        order, _ = upsert(
            client_order_id(book.id, t.pair, t.decision_ts, "buy"),
            ts=_dt(t.decision_ts + STEP_MS),
            pair=t.pair,
            side="buy",
            order_type=genome.order_type,
            post_only=genome.order_type == "limit",
            qty=t.qty,
            limit_price=limit,
            status="filled",
            filled_qty=t.qty,
            expires_at=(
                _dt(t.decision_ts + genome.limit_ttl_minutes * STEP_MS)
                if limit is not None
                else None
            ),
            closed_at=_dt(t.entry_ts),
            reason="entry",
            inputs_json=_dumps(entry_inputs),
        )
        fee, slip = _cost_parts(t.entry_price, t.qty, t.entry_liquidity, "buy", run, t.pair)
        fill(
            order, ts=_dt(t.entry_ts), pair=t.pair, side="buy", qty=t.qty, price=t.entry_price,
            fee_usd=fee, slippage_usd=slip, liquidity=t.entry_liquidity, realized_pnl_usd=None,
        )  # fmt: skip
        if is_open:
            continue
        exit_decision = t.exit_decision_ts if t.exit_decision_ts is not None else t.exit_ts
        maker = t.exit_liquidity == "maker"
        exit_order, _ = upsert(
            client_order_id(book.id, t.pair, t.decision_ts, "sell"),
            ts=_dt(exit_decision + (STEP_MS if t.exit_decision_ts is not None else 0)),
            pair=t.pair,
            side="sell",
            order_type="limit" if maker else "market",
            post_only=maker,
            qty=t.qty,
            limit_price=t.exit_price if maker else None,
            status="filled",
            filled_qty=t.qty,
            closed_at=_dt(t.exit_ts),
            reason=t.exit_reason,
            inputs_json=_dumps({
                "genome_hash": t.inputs.get("genome_hash"), "pair": t.pair,
                "entry_decision_ts": t.decision_ts, "exit_decision_ts": t.exit_decision_ts,
                "exit_reason": t.exit_reason, "exit_bricks": t.inputs.get("exit_bricks", {}),
                "exit_limit_price": t.inputs.get("exit_limit_price"),
            }),
        )  # fmt: skip
        fee, slip = _cost_parts(t.exit_price, t.qty, t.exit_liquidity, "sell", run, t.pair)
        fill(
            exit_order, ts=_dt(t.exit_ts), pair=t.pair, side="sell", qty=t.qty,
            price=t.exit_price, fee_usd=fee, slippage_usd=slip, liquidity=t.exit_liquidity,
            realized_pnl_usd=t.pnl,
        )  # fmt: skip

    status_of = {"rejected": "rejected", "expired": "cancelled", "pending": "open"}
    eq = np.asarray(res.equity, dtype=np.float64)
    for u in res.unfilled_entries:
        if u.decision_ts < sync_from_ms:
            continue
        if u.status == "pending":
            pending.append(u.decision_ts)
        coid = client_order_id(book.id, u.pair, u.decision_ts, "buy")
        status = status_of[u.status]
        if coid in ex.orders:
            upsert(
                coid, status=status, reason=u.status,
                closed_at=None if status == "open" else _dt(min(u.expires_ts, int(ts[-1]))),
            )  # fmt: skip
            continue
        i = int(np.searchsorted(ts, u.decision_ts))
        ctx = run.contexts[u.pair]
        equity = float(eq[i]) if i < eq.shape[0] else res.initial_capital
        qty = genome.position_size * equity / u.limit_price
        upsert(
            coid,
            ts=_dt(u.decision_ts + STEP_MS),
            pair=u.pair,
            side="buy",
            order_type="limit",
            post_only=True,
            qty=qty,
            limit_price=u.limit_price,
            status=status,
            filled_qty=0.0,
            expires_at=_dt(u.expires_ts + STEP_MS),
            closed_at=None if status == "open" else _dt(min(u.expires_ts, int(ts[-1]))),
            reason=u.status,
            inputs_json=_dumps({
                "genome_hash": res.genome_hash, "pair": u.pair, "order_type": "limit",
                "decision_ts": u.decision_ts, "close": float(run.window.bars[u.pair].close[i]),
                "limit_price": u.limit_price, "entry_bricks": snapshot(genome.entry, ctx.series, i),
                "equity_at_decision": equity,
            }),
        )  # fmt: skip
    rep.sync_from_ms = min([*pending, int(ts[-1])])
    return rep


# --- livre (I/O) --------------------------------------------------------------------------------


def _loads(raw: str | None) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


def open_book(
    session: Session,
    genome: ArenaGenome,
    p: pl.Stage2Params,
    now_ms: int,
    anchor_ms: int | None = None,
    notify: bool = True,
    rolled_from: int | None = None,
) -> ArenaPaperBook:
    """Ouvre le livre papier d'un agent : debut a sa promotion, au plus `max_catchup_hours`
    avant maintenant, aligne sur la minute."""
    ev = pl.promotion_event(session, genome.id)
    promoted_ms = _ms(ev.ts) if ev is not None else now_ms
    if anchor_ms is None:
        start = max(promoted_ms, now_ms - int(p.max_catchup_hours * HOUR_MS))
        anchor_ms = -(-start // STEP_MS) * STEP_MS
    book = ArenaPaperBook(
        genome_id=genome.id,
        opened_at=_dt(anchor_ms),
        status=BOOK_RUNNING,
        initial_usd=p.initial_usd,
        cash_usd=p.initial_usd,
        equity_usd=p.initial_usd,
        fees_usd=0.0,
        n_trades=0,
        holdings_json="{}",
        metrics_json=_dumps({
            "anchor_ms": anchor_ms, "sync_from_ms": anchor_ms, "promoted_at_ms": promoted_ms,
            "days": 0.0, "net_return": 0.0, "max_drawdown": 0.0, "processed_minutes": 0,
            "rolled_from": rolled_from,
        }),
    )  # fmt: skip
    session.add(book)
    session.flush()
    if notify and rolled_from is None:
        pl.notify_stage2_entry(genome, book, pl.backtest_ref(session, genome.id))
    log.info("arena_paper_book_opened", genome_id=genome.id, book_id=book.id, anchor_ms=anchor_ms)
    return book


def update_book(
    book: ArenaPaperBook,
    run: AgentRun,
    state: BookState,
    sync: SyncReport,
    btc_hold: float | None,
    now: datetime,
) -> int:
    """Recopie l'etat du rejeu dans le livre ; renvoie le nombre de minutes nouvelles."""
    m = _loads(book.metrics_json)
    prev_last = m.get("last_bar_ms")
    new_minutes = (
        int((state.last_bar_ms - int(prev_last)) // STEP_MS)
        if isinstance(prev_last, int)
        else len(run.window)
    )
    res = run.result
    m.update({
        "last_bar_ms": state.last_bar_ms,
        "sync_from_ms": sync.sync_from_ms,
        "days": state.days,
        "net_return": state.net_return,
        "max_drawdown": state.max_drawdown,
        "sharpe": state.sharpe,
        "btc_hold_return": btc_hold,
        "n_orders": res.n_orders,
        "n_unfilled": res.n_unfilled,
        "n_rejected": res.n_rejected,
        "maker_fills": res.maker_fills,
        "taker_fills": res.taker_fills,
        "exposure": res.exposure,
        "adverse_selection": res.adverse_selection,
        "processed_minutes": len(run.window),
        "last_new_minutes": max(0, new_minutes),
        "equity": state.equity_curve,
        "ticked_at": now.isoformat(),
    })  # fmt: skip
    book.cash_usd = state.cash
    book.equity_usd = state.equity
    book.fees_usd = state.fees
    book.n_trades = state.n_closed
    book.holdings_json = _dumps(state.holdings)
    book.last_tick_at = _dt(state.last_bar_ms + STEP_MS)
    book.metrics_json = _dumps({k: _clean(v) for k, v in m.items()})
    return max(0, new_minutes)


def _clean(x: Any) -> Any:
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


# --- passage du runner (I/O) --------------------------------------------------------------------

_LOCK = threading.Lock()


def is_running() -> bool:
    return _LOCK.locked()


def _default_factory() -> SessionFactory:
    from app.core.db import get_session_factory

    return get_session_factory()


@dataclass
class TickContext:
    candles: dict[str, Candles]
    externals: Externals
    now_ms: int


def load_tick_data(
    session: Session,
    store: CandleStore,
    signals: SignalStore,
    pairs: Sequence[str],
    start_ms: int,
    now_ms: int,
    p: pl.Stage2Params,
    funding: bool = True,
    funding_reader: FundingReader | None = None,
) -> TickContext:
    """I/O : bougies cloturees a `now_ms` (ts + 1 min <= now) et series externes en direct."""
    from app.arena.nightly import zoo_sources

    end = now_ms - STEP_MS + 1  # bougies dont ts <= now - 1 min
    candles = store.read_many(sorted(set(pairs)), start_ms, end)
    forecasts, sentiment_cutoff = zoo_sources(session)
    fund: dict[str, Any] | None = None
    if funding:
        try:
            if funding_reader is not None:
                fund = funding_reader(pairs, start_ms, end)
            else:
                fund = read_funding(session, pairs, start_ms, end)
        except Exception as exc:  # noqa: BLE001
            log.warning("arena_paper_funding_unavailable", error=str(exc)[:200])
    externals = live_externals(
        signals, pairs, start_ms, now_ms, forecasts, sentiment_cutoff, fund,
        p.live_forecast_lag_minutes * 60_000,
    )  # fmt: skip
    return TickContext(candles, externals, now_ms)


def tick_agent(
    session: Session,
    genome_row: ArenaGenome,
    book: ArenaPaperBook,
    data: TickContext,
    p: pl.Stage2Params,
    max_drawdown: float,
    notify: bool = True,
) -> dict[str, Any]:
    """Un passage pour un agent : rejeu, ordres et fills, livre, retrogradation sur drawdown."""
    genome = parse_genome(genome_row.genome_json)
    if not isinstance(genome, RuleGenome):
        return {"genome_id": genome_row.id, "skipped": "temoin"}
    m = _loads(book.metrics_json)
    anchor = int(m.get("anchor_ms") or _ms(book.opened_at))
    now = _dt(data.now_ms)
    run = run_agent(
        genome, data.candles, data.externals, anchor, book.initial_usd,
        int(p.warmup_days * DAY_MS),
    )  # fmt: skip
    if run is None:
        return {"genome_id": genome_row.id, "book_id": book.id, "new_minutes": 0}
    span_days = (int(run.window.ts[-1]) - anchor) / DAY_MS
    if span_days > p.max_window_days:
        new_anchor = int(run.window.ts[-1]) + STEP_MS
        pl.close_book(book, now, WINDOW_CAP)
        nb = open_book(
            session, genome_row, p, data.now_ms, anchor_ms=new_anchor, notify=notify,
            rolled_from=book.id,
        )  # fmt: skip
        log.info("arena_paper_book_rolled", genome_id=genome_row.id, old=book.id, new=nb.id)
        return {"genome_id": genome_row.id, "book_id": nb.id, "rolled_from": book.id}
    sync_from = int(m.get("sync_from_ms") or anchor)
    sync = sync_orders(session, book, genome, run, sync_from)
    state = book_state(run)
    btc = btc_hold_return(data.candles, anchor)
    new_minutes = update_book(book, run, state, sync, btc, now)
    out: dict[str, Any] = {
        "genome_id": genome_row.id,
        "book_id": book.id,
        "new_minutes": new_minutes,
        "orders": sync.orders,
        "fills": sync.fills,
        "equity": round(state.equity, 2),
    }
    snap = pl.snapshot_of(genome_row, book, pl.BacktestRef(None, None, None))
    if -snap.max_drawdown > max_drawdown:
        reason = pl.demotion(snap, p, max_drawdown)
        if reason is not None and reason[0] == pl.DEMOTE_DRAWDOWN:
            decision = pl.Decision(genome_row.id, pl.ACTION_DEMOTE, reason[0], reason[1])
            pl.apply_decision(session, genome_row, decision, now, snap, notify=notify)
            out["demoted"] = reason[0]
            log.warning("arena_paper_demoted", genome_id=genome_row.id, reason=reason[1])
    return out


def run_paper(
    now_ms: int | None = None,
    *,
    session_factory: SessionFactory | None = None,
    store: CandleStore | None = None,
    signals: SignalStore | None = None,
    notify: bool = True,
    funding: bool = True,
    funding_reader: FundingReader | None = None,
) -> dict[str, Any]:
    """Un passage du runner : tous les agents de l'etage 2. Idempotent ; un passage deja en
    cours fait sauter celui-ci."""
    if not _LOCK.acquire(blocking=False):
        return {"status": "skipped", "reason": "passage deja en cours"}
    try:
        return _run(
            now_ms if now_ms is not None else int(time.time() * 1000),
            session_factory or _default_factory(),
            store,
            signals,
            notify,
            funding,
            funding_reader,
        )
    finally:
        _LOCK.release()


def _run(
    now_ms: int,
    factory: SessionFactory,
    store: CandleStore | None,
    signals: SignalStore | None,
    notify: bool,
    funding: bool,
    funding_reader: FundingReader | None,
) -> dict[str, Any]:
    from app.core.config import get_settings

    t0 = time.perf_counter()
    root = get_settings().data_dir / "arena"
    st = store or CandleStore(root)
    sig = signals or SignalStore(root)
    now = _dt(now_ms)
    agents: list[dict[str, Any]] = []
    with factory() as session:
        p = pl.load_stage2_params(session)
        max_dd = pl.judge_max_drawdown(session)
        rows = pl.stage2_genomes(session)
        ids = {r.id for r in rows}
        # livres orphelins : agent sorti de l'etage 2 par un autre chemin
        for book in session.execute(
            select(ArenaPaperBook).where(ArenaPaperBook.status == BOOK_RUNNING)
        ).scalars():
            if book.genome_id not in ids:
                pl.close_book(book, now, "left_stage2")
        books: dict[int, ArenaPaperBook] = {}
        for row in rows:
            current = pl.running_book(session, row.id)
            books[row.id] = current or open_book(session, row, p, now_ms, notify=notify)
        session.commit()
        if not rows:
            return {"status": "done", "agents": 0, "seconds": round(time.perf_counter() - t0, 2)}
        pairs: set[str] = {BTC_PAIR}
        for row in rows:
            g = parse_genome(row.genome_json)
            if isinstance(g, RuleGenome):
                pairs.update(g.pairs)
        start = min(
            int(_loads(b.metrics_json).get("anchor_ms") or _ms(b.opened_at)) for b in books.values()
        ) - int(p.warmup_days * DAY_MS)
        data = load_tick_data(
            session, st, sig, sorted(pairs), start, now_ms, p, funding, funding_reader
        )
        for row in rows:
            try:
                agents.append(tick_agent(session, row, books[row.id], data, p, max_dd, notify))
                session.commit()
            except Exception as exc:  # noqa: BLE001
                session.rollback()
                log.exception("arena_paper_agent_failed", genome_id=row.id, error=str(exc)[:300])
                agents.append({"genome_id": row.id, "error": str(exc)[:200]})
    report = {
        "status": "done",
        "agents": len(agents),
        "new_minutes": max((a.get("new_minutes", 0) for a in agents), default=0),
        "orders": sum(a.get("orders", 0) for a in agents),
        "fills": sum(a.get("fills", 0) for a in agents),
        "demoted": sum(1 for a in agents if a.get("demoted")),
        "errors": sum(1 for a in agents if a.get("error")),
        "seconds": round(time.perf_counter() - t0, 2),
    }
    log.info("arena_paper_tick", **report)
    return report
