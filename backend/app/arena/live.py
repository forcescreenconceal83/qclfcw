# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Etage 3 de l'arene, argent reel (ADR-041) : runner, poches, ordres Revolut X, promotion et
arret. Code livre interrupteur eteint : rien ne se passe sans un run cree par l'interrupteur
"Live AI Arena" de Configuration (`start_live_run`), que l'assistant n'active jamais.

**Ce que fait un agent en reel.** A chaque passage (job `arena_live`, toutes les 5 minutes),
chaque agent de l'etage 3 est rejoue par le simulateur sur la periode de son livre reel, comme a
l'etage 2 (`arena/paper.py`). La regle pure `arena/live_plan.py` compare les paires tenues par
le rejeu aux positions reelles et produit les ordres : sorties au marche, entrees fraiches
(10 minutes au plus) en limite post-only ou au marche selon le genome. Les ordres passent par
`revolutx.execution.plan_order` (paire, pas, minimum, cash du compte, kill switch) et portent
leurs inputs (regle 3). Le livre n'enregistre que ce que Revolut X a reellement execute :
reservation du cash a l'envoi, executions relues au passage suivant, ordre limite annule apres
15 minutes (meme logique qu'`engines/autobot_live.py`).

**Coupe-circuits** (`risk/arena_live_limits.py`) : kill switch (plus d'achat), anti-emballement
sur les ordres envoyes, refus d'affilee, livre ou cash absents du compte (pause : plus aucun
ordre), bougies perimees (passage saute). En pause sans coupe-circuit actif, seules les ventes
partent. Une prevision perimee sur un modele ecoute bloque les achats de l'agent.

**Retrogradation immediate** : perte de 10 % de l'allocation ou drawdown du rejeu au-dela du
juge : liquidation au marche, agent a l'etage 1 (`retired`). **Promotion** : lundi, a la revue
hebdomadaire, le meilleur agent pret pour le reel, s'il reste une place (3 au plus) et si aucune
promotion vers l'etage 3 n'a eu lieu depuis 7 jours.

Poche isolee : `pocket_holdings` sert au conseiller Revolut X et a AutoCryptoBot pour retirer la
poche de l'arene ; l'arene deduit de meme la poche d'AutoCryptoBot. Aucun appel LLM.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.arena import pipeline as pl
from app.arena.live_plan import LivePosition, LiveSignal, PlanInput, liquidation, plan_actions
from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.models import (
    ArenaGenome,
    ArenaLiveBook,
    ArenaLiveOrder,
    ArenaLivePosition,
    ArenaLiveRun,
    ArenaStageEvent,
    Order,
)
from app.revolutx.execution import (
    NAMESPACE,
    QUOTE_PREFERENCE,
    ExecutionGate,
    ExecutionLimits,
    MarketQuote,
    _pair_rules,
    plan_order,
)
from app.risk.arena_live_limits import (
    ArenaLiveLimits,
    Breaker,
    LiveBreakerInput,
    agent_allocation,
    can_promote,
    check_breakers,
    demotion_reason,
    validate_budget,
)

log = get_logger(__name__)

RUN_ACTIVE = ("running", "paused")
BOOK_OPEN = ("open", "closing")
FINAL_STATES = frozenset({"filled", "cancelled", "canceled", "rejected", "expired", "replaced"})
LOOP_BREAKERS = frozenset({"refusals", "runaway_day", "runaway_pair", "ledger", "cash"})
QTY_TOLERANCE = 1.001
CASH_TOLERANCE_USD = 1.0
VIRTUAL_USD = 1000.0  # capital du rejeu : seules ses entrees et sorties comptent
MAX_SELL_ATTEMPTS = 3
DUST_USD = 1.0  # reste de position en dessous : retire du livre, laisse sur le compte

SessionFactory = Callable[[], Session]


class LiveClient(Protocol):
    def balances(self) -> list[dict[str, Any]]: ...

    def pairs(self) -> dict[str, dict[str, Any]]: ...

    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]: ...

    def place_order(self, body: dict[str, Any]) -> dict[str, Any]: ...

    def order(self, venue_order_id: str) -> dict[str, Any]: ...

    def cancel_order(self, venue_order_id: str) -> None: ...


def _f(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _loads(raw: str | None) -> dict[str, Any]:
    try:
        out = json.loads(raw or "{}")
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def _ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


def live_order_id(book_id: int, pair: str, decision_ts: int, action: str, attempt: int = 0) -> str:
    """Identifiant deterministe : une entree ou une sortie du rejeu = un ordre (plus les
    nouvelles tentatives d'une vente refusee)."""
    return str(uuid.uuid5(NAMESPACE, f"arena:{book_id}:{pair}:{decision_ts}:{action}:{attempt}"))


# --- lecture ---------------------------------------------------------------------------------


def active_run(session: Session) -> ArenaLiveRun | None:
    return session.execute(
        select(ArenaLiveRun)
        .where(ArenaLiveRun.status.in_(RUN_ACTIVE))
        .order_by(ArenaLiveRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def latest_run(session: Session) -> ArenaLiveRun | None:
    return session.execute(
        select(ArenaLiveRun).order_by(ArenaLiveRun.id.desc()).limit(1)
    ).scalar_one_or_none()


def open_books(session: Session, run: ArenaLiveRun) -> list[ArenaLiveBook]:
    return list(
        session.execute(
            select(ArenaLiveBook)
            .where(ArenaLiveBook.run_id == run.id, ArenaLiveBook.status.in_(BOOK_OPEN))
            .order_by(ArenaLiveBook.id)
        ).scalars()
    )


def open_orders(session: Session, run: ArenaLiveRun, book_id: int | None = None) -> list[Any]:
    q = select(ArenaLiveOrder).where(
        ArenaLiveOrder.run_id == run.id, ArenaLiveOrder.closed.is_(False)
    )
    if book_id is not None:
        q = q.where(ArenaLiveOrder.book_id == book_id)
    return list(session.execute(q).scalars())


def positions_of(session: Session, book_id: int) -> list[ArenaLivePosition]:
    return list(
        session.execute(
            select(ArenaLivePosition).where(ArenaLivePosition.book_id == book_id)
        ).scalars()
    )


def _position(session: Session, book_id: int, pair: str) -> ArenaLivePosition | None:
    return session.execute(
        select(ArenaLivePosition).where(
            ArenaLivePosition.book_id == book_id, ArenaLivePosition.pair == pair
        )
    ).scalar_one_or_none()


def pocket_holdings(session: Session) -> tuple[dict[str, float], float]:
    """Quantites et cash de la poche reelle de l'arene (livres ouverts du run actif, ordres en
    cours compris), a retirer du wallet du conseiller et des controles d'AutoCryptoBot."""
    run = active_run(session)
    if run is None:
        return {}, 0.0
    qty: dict[str, float] = {}
    cash = 0.0
    for book in open_books(session, run):
        cash += book.cash_usd
        for p in positions_of(session, book.id):
            qty[p.asset] = qty.get(p.asset, 0.0) + p.qty
    for o in open_orders(session, run):
        if o.action == "sell":
            qty[o.asset] = qty.get(o.asset, 0.0) + (o.qty - o.applied_qty)
        else:
            cash += max(o.reserved_usd - o.applied_qty * (o.filled_price_usd or 0.0), 0.0)
    return qty, cash


def last_stage3_promotion(session: Session) -> datetime | None:
    ts = session.execute(
        select(func.max(ArenaStageEvent.ts)).where(ArenaStageEvent.to_stage == 3)
    ).scalar()
    if ts is None:
        return None
    out: datetime = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return out


def stage3_genomes(session: Session) -> list[ArenaGenome]:
    return list(
        session.execute(
            select(ArenaGenome).where(ArenaGenome.stage == 3).order_by(ArenaGenome.id)
        ).scalars()
    )


# --- compte Revolut X ------------------------------------------------------------------------


def market_context(client: LiveClient) -> dict[str, Any]:
    from app.engines.autobot_live import market_context as ctx_of

    return ctx_of(client)  # type: ignore[arg-type]


def price_usd(ctx: dict[str, Any], asset: str) -> float | None:
    """Prix milieu USD d'un actif sur Revolut X, devise de cotation preferee d'abord."""
    for q in QUOTE_PREFERENCE:
        t = ctx["tickers"].get(f"{asset}/{q}")
        rate = ctx["rates"].get(q)
        if t and t.get("mid") and rate:
            return float(t["mid"]) * float(rate)
    return None


def other_pocket(session: Session) -> tuple[dict[str, float], float]:
    """Poche reelle d'AutoCryptoBot, deduite du compte vu par l'arene."""
    from app.engines.autobot_live import live_pocket_holdings

    return live_pocket_holdings(session)


def account_checks(
    session: Session,
    run: ArenaLiveRun,
    ctx: dict[str, Any],
    other_qty: dict[str, float],
    other_cash: float,
) -> tuple[bool, bool]:
    """(ecart de livre, cash absent) : la poche ne peut exceder ce que le compte detient, une
    fois la poche d'AutoCryptoBot deduite."""
    qty, _ = pocket_holdings(session)
    mismatch = any(
        q + other_qty.get(a, 0.0) > ctx["totals"].get(a, 0.0) * QTY_TOLERANCE + 1e-9
        for a, q in qty.items()
    )
    cash = sum(b.cash_usd for b in open_books(session, run))
    available = ctx["cash_available_usd"] - other_cash
    return mismatch, available + CASH_TOLERANCE_USD < cash


# --- executions ------------------------------------------------------------------------------


def _apply_fill(
    session: Session,
    book: ArenaLiveBook,
    o: ArenaLiveOrder,
    detail: dict[str, Any],
    rates: dict[str, float],
    now: datetime,
) -> None:
    quote = (o.symbol.split("/") + ["USD"])[1] if o.symbol else "USD"
    rate = rates.get(quote, 1.0)
    filled = _f(detail.get("filled_quantity"))
    avg = _f(detail.get("average_fill_price")) or (
        _f(detail.get("filled_amount")) / filled if filled else 0.0
    )
    px_usd = avg * rate if avg else o.price_usd
    delta = filled - o.applied_qty
    inputs = _loads(o.inputs_json)
    if delta > 1e-12:
        if o.action == "buy":
            pos = _position(session, book.id, o.pair)
            if pos is None:
                session.add(
                    ArenaLivePosition(
                        book_id=book.id,
                        pair=o.pair,
                        asset=o.asset,
                        qty=delta,
                        avg_cost_usd=px_usd,
                        entry_ts_ms=o.decision_ts_ms,
                        opened_at=now,
                    )
                )
                session.flush()
            else:
                cost = pos.qty * pos.avg_cost_usd + delta * px_usd
                pos.qty += delta
                pos.avg_cost_usd = cost / pos.qty
        else:
            book.cash_usd += delta * px_usd
            cost = float(inputs.get("position_avg_cost_usd") or px_usd)
            o.realized_pnl_usd = (o.realized_pnl_usd or 0.0) + delta * (px_usd - cost)
        o.applied_qty = filled
        o.filled_price_usd = px_usd
    state = str(detail.get("status") or detail.get("state") or "").lower()
    if state not in FINAL_STATES:
        o.status = state or o.status
        return
    fee_cur = str(detail.get("fee_currency") or quote).upper()
    fee_usd = _f(detail.get("total_fee")) * rates.get(fee_cur, rate)
    book.cash_usd -= fee_usd
    book.fees_usd += fee_usd
    o.fee_usd = fee_usd
    if o.action == "buy":
        spent = o.applied_qty * (o.filled_price_usd or px_usd)
        book.cash_usd += max(o.reserved_usd - spent, 0.0)  # part non executee remboursee
    else:
        if o.realized_pnl_usd is not None:
            o.realized_pnl_usd -= fee_usd
        unfilled = o.qty - o.applied_qty
        if unfilled > 1e-12:  # quantite reservee non vendue : rendue a la position
            pos = _position(session, book.id, o.pair)
            if pos is None:
                session.add(
                    ArenaLivePosition(
                        book_id=book.id,
                        pair=o.pair,
                        asset=o.asset,
                        qty=unfilled,
                        avg_cost_usd=float(inputs.get("position_avg_cost_usd") or o.price_usd),
                        entry_ts_ms=o.decision_ts_ms,
                        opened_at=now,
                    )
                )
            else:
                pos.qty += unfilled
    o.status = state
    o.closed = True


def sync_orders(
    session: Session,
    client: LiveClient,
    run: ArenaLiveRun,
    now: datetime,
    rates: dict[str, float],
    limits: ArenaLiveLimits,
) -> dict[str, int]:
    """Relit les ordres ouverts, applique les executions, annule les limites perimees."""
    from app.revolutx.client import RevolutXError

    report = {"checked": 0, "closed": 0, "cancelled": 0}
    ttl = timedelta(minutes=limits.limit_ttl_min)
    for o in open_orders(session, run):
        book = session.get(ArenaLiveBook, o.book_id)
        if book is None or not o.venue_order_id:
            continue
        try:
            detail = client.order(o.venue_order_id)
            state = str(detail.get("status") or "").lower()
            ts = o.ts if o.ts.tzinfo else o.ts.replace(tzinfo=UTC)
            if state not in FINAL_STATES and o.order_type == "limit" and now - ts > ttl:
                client.cancel_order(o.venue_order_id)
                detail = client.order(o.venue_order_id)
                if str(detail.get("status") or "").lower() not in FINAL_STATES:
                    detail = {**detail, "status": "cancelled"}
                report["cancelled"] += 1
        except RevolutXError as exc:
            log.warning("arena_live_sync_failed", order=o.id, error=str(exc)[:200])
            continue
        report["checked"] += 1
        _apply_fill(session, book, o, detail, rates, now)
        if o.closed:
            report["closed"] += 1
    session.flush()
    return report


def cancel_all(session: Session, client: LiveClient, run: ArenaLiveRun, now: datetime) -> None:
    from app.revolutx.client import RevolutXError

    ctx = market_context(client)
    for o in open_orders(session, run):
        if o.venue_order_id:
            try:
                client.cancel_order(o.venue_order_id)
            except RevolutXError as exc:
                log.warning("arena_live_cancel_failed", order=o.id, error=str(exc)[:200])
    for o in open_orders(session, run):
        book = session.get(ArenaLiveBook, o.book_id)
        if book is None:
            continue
        detail: dict[str, Any] = {}
        if o.venue_order_id:
            try:
                detail = client.order(o.venue_order_id)
            except RevolutXError:
                detail = {}
        if str(detail.get("status") or "").lower() not in FINAL_STATES:
            detail = {**detail, "status": "cancelled"}
        _apply_fill(session, book, o, detail, ctx["rates"], now)
    session.flush()


# --- envoi des ordres --------------------------------------------------------------------------


def _attempt(session: Session, book_id: int, s: LiveSignal) -> int | None:
    """Rang de la tentative pour ce signal ; None si deja traite (idempotence). Seule une vente
    refusee par Revolut X est retentee, `MAX_SELL_ATTEMPTS` fois au plus."""
    rows = list(
        session.execute(
            select(ArenaLiveOrder.status).where(
                ArenaLiveOrder.book_id == book_id,
                ArenaLiveOrder.pair == s.pair,
                ArenaLiveOrder.decision_ts_ms == s.decision_ts,
                ArenaLiveOrder.action == s.action,
            )
        ).scalars()
    )
    if not rows:
        return 0
    if s.action == "sell" and all(r == "rejected" for r in rows) and len(rows) < MAX_SELL_ATTEMPTS:
        return len(rows)
    return None


def place_signals(
    session: Session,
    client: LiveClient,
    run: ArenaLiveRun,
    book: ArenaLiveBook,
    signals: Sequence[LiveSignal],
    ctx: dict[str, Any],
    now: datetime,
    entries_allowed: bool,
    extra_inputs: dict[str, Any],
) -> list[ArenaLiveOrder]:
    """Envoie les ordres reels du livre (ventes d'abord). Reserve le cash ou la quantite a
    l'envoi. Une vente sous le minimum de la paire retire le reste du livre (poussiere) au lieu
    d'etre retentee a chaque passage."""
    from app.revolutx.client import RevolutXError
    from app.risk.events import emit

    pairs = _pair_rules(client.pairs())
    quotes = {
        s: MarketQuote(bid=t["bid"], ask=t["ask"], mid=t["mid"]) for s, t in ctx["tickers"].items()
    }
    placed: list[ArenaLiveOrder] = []
    for s in sorted(signals, key=lambda x: x.action != "sell"):
        attempt = _attempt(session, book.id, s)
        if attempt is None:
            continue
        cid = live_order_id(book.id, s.pair, s.decision_ts, s.action, attempt)
        pos = _position(session, book.id, s.pair)
        rec = {
            "action": s.action,
            "asset": s.asset,
            "amount_usd": s.amount_usd,
            "qty": s.qty,
            "price_usd": s.price_usd,
            "fraction_of_holding": None,
        }
        plan = plan_order(
            rec,
            order_type=s.order_type,
            confirm_amount_usd=None,
            gate=ExecutionGate(enabled=True, entries_allowed=entries_allowed),
            limits=ExecutionLimits(
                max_order_usd=book.allocation_usd * 1.05,
                daily_max_usd=run.budget_usd * 1000,
                max_snapshot_age_s=1e12,
                max_price_drift=0.02,
            ),
            snapshot_id=run.id,
            snapshot_age_s=0.0,
            executed_today_usd=0.0,
            available=ctx["available"],
            pairs=pairs,
            tickers=quotes,
            rates=ctx["rates"],
            order_id=cid,
        )
        inputs = {
            "reasons": s.reasons,
            **extra_inputs,
            "signal": asdict(s),
            "plan": {k: v for k, v in plan.to_dict().items() if k != "body"},
            "position_avg_cost_usd": pos.avg_cost_usd if pos else None,
            "book_equity_usd": book.equity_usd,
            "book_cash_usd": book.cash_usd,
        }
        row = ArenaLiveOrder(
            run_id=run.id,
            book_id=book.id,
            genome_id=book.genome_id,
            ts=now,
            action=s.action,
            pair=s.pair,
            asset=s.asset,
            qty=float(plan.base_size) if plan.base_size else s.qty,
            price_usd=s.price_usd,
            amount_usd=round(plan.est_amount_usd or s.amount_usd, 2),
            order_type=s.order_type,
            symbol=plan.symbol or "",
            rule=s.rule,
            decision_ts_ms=s.decision_ts,
            client_order_id=cid,
            inputs_json=json.dumps(inputs, default=str),
            closed=True,
        )
        session.add(row)
        if not plan.allowed or plan.body is None:
            row.status = "blocked"
            row.error = " ; ".join(plan.blockers)[:1000]
            if s.action == "sell" and pos is not None and _below_minimum(plan.blockers):
                row.rule = "dust"
                session.delete(pos)  # reste invendable : sorti du livre, laisse sur le compte
            session.flush()
            continue
        row.sent = True
        try:
            result = client.place_order(plan.body)
        except RevolutXError as exc:
            row.status = "rejected"
            row.error = str(exc)[:1000]
            run.consecutive_refusals += 1
            session.flush()
            emit(
                session,
                "arena_live_order_failed",
                "warning",
                {"pair": s.pair, "action": s.action, "error": row.error, "book": book.id},
                engine="arena",
            )
            continue
        run.consecutive_refusals = 0
        if s.action == "buy" and plan.symbol and plan.quote_size:
            quote = plan.symbol.split("/")[1]
            ctx["available"][quote] = ctx["available"].get(quote, 0.0) - float(plan.quote_size)
        row.venue_order_id = str(result.get("venue_order_id") or "")
        row.status = str(result.get("state") or "new").lower()
        row.closed = False
        if s.action == "buy":
            row.reserved_usd = row.amount_usd
            book.cash_usd -= row.reserved_usd
        elif pos is not None:
            pos.qty -= row.qty
            # reste sous le pas de la paire (quantite arrondie a l'envoi) : invendable, retire
            if pos.qty <= 1e-12 or pos.qty * s.price_usd < DUST_USD:
                session.delete(pos)
        session.add(
            Order(
                engine="arena",
                pair=plan.symbol or s.pair,
                side=s.action,
                order_type=s.order_type,
                qty=row.qty,
                price=s.price_usd,
                fill_price=None,
                fees=0.0,
                status=row.status,
                details_json=json.dumps(
                    {
                        "venue_order_id": row.venue_order_id,
                        "client_order_id": cid,
                        "run": run.id,
                        "book": book.id,
                        "genome_id": book.genome_id,
                        "rule": s.rule,
                        "inputs": inputs,
                    },
                    default=str,
                ),
            )
        )
        session.flush()
        emit(
            session,
            "arena_live_order_sent",
            "warning",
            {
                "pair": s.pair,
                "action": s.action,
                "amount_usd": row.amount_usd,
                "order_type": s.order_type,
                "rule": s.rule,
                "state": row.status,
                "book": book.id,
                "genome_id": book.genome_id,
            },
            engine="arena",
        )
        placed.append(row)
    session.flush()
    return placed


def _below_minimum(blockers: Sequence[str]) -> bool:
    return any("minimum" in b.lower() for b in blockers)


# --- rejeu de l'agent ------------------------------------------------------------------------


def _forecasts_fresh(
    genome: ArenaGenome, pairs: Sequence[str], signals: Any, now_ms: int, limits: ArenaLiveLimits
) -> tuple[bool, str]:
    """Une prevision en direct recente pour chaque modele de prevision ecoute et chaque paire."""
    from app.arena.models.registry import model_info

    try:
        keys = [str(k) for k in json.loads(genome.models_json or "[]")]
    except ValueError:
        keys = []
    max_age = int(limits.max_forecast_age_min * 60_000)
    for key in keys:
        try:
            info = model_info(key)
        except KeyError:
            continue
        if info.kind != "forecast":
            continue
        for pair in pairs:
            s = signals.read(key, pair, now_ms - 3 * 3_600_000, now_ms + 1)
            if not len(s) or now_ms - int(s.asof[-1]) > max_age:
                return False, f"prevision {key} perimee sur {pair}"
    return True, ""


def _equity(
    session: Session, run: ArenaLiveRun, book: ArenaLiveBook, prices: dict[str, float]
) -> float:
    eq = book.cash_usd
    for p in positions_of(session, book.id):
        eq += p.qty * prices.get(p.pair, p.avg_cost_usd)
    for o in open_orders(session, run, book.id):
        if o.action == "buy":
            eq += max(o.reserved_usd - o.applied_qty * (o.filled_price_usd or 0.0), 0.0)
            eq += o.applied_qty * prices.get(o.pair, o.price_usd)
        else:
            eq += (o.qty - o.applied_qty) * prices.get(o.pair, o.price_usd)
    return eq


def _demote(
    session: Session,
    genome: ArenaGenome,
    book: ArenaLiveBook,
    code: str,
    reason: str,
    now: datetime,
) -> None:
    book.status = "closing"
    book.close_reason = code
    if genome.stage == 3:
        genome.stage = 1
        genome.status = pl.STATUS_DEMOTED
        session.add(
            ArenaStageEvent(
                ts=now,
                genome_id=genome.id,
                from_stage=3,
                to_stage=1,
                generation_id=None,
                reason=f"retrograde de l'etage 3 : {reason}",
                metrics_json=json.dumps(
                    {"code": code, "book_id": book.id, "equity_usd": book.equity_usd,
                     "allocation_usd": book.allocation_usd},
                    separators=(",", ":"),
                ),
            )
        )  # fmt: skip
        publish(
            Notification(
                category="arena",
                severity="critical",
                title=f"REEL : agent #{genome.id} retrograde de l'etage 3",
                body=f"{reason}. Positions vendues au marche.",
                url=page_url("/arena"),
            )
        )


def _maybe_close(session: Session, run: ArenaLiveRun, book: ArenaLiveBook, now: datetime) -> None:
    if book.status != "closing":
        return
    if positions_of(session, book.id) or open_orders(session, run, book.id):
        return
    book.status = "closed"
    book.closed_at = now


# --- passage ---------------------------------------------------------------------------------


def run_cycle(
    session: Session,
    client: LiveClient,
    now: datetime,
    *,
    store: Any = None,
    signals: Any = None,
    limits: ArenaLiveLimits | None = None,
) -> dict[str, Any]:
    """Un passage de l'etage 3 (session de l'appelant, sans commit)."""
    from app.arena import paper
    from app.arena.genome import RuleGenome, parse_genome
    from app.arena.simulate import BTC_PAIR
    from app.arena.store import STEP_MS, CandleStore
    from app.core.config import get_settings
    from app.risk.killswitch import entries_allowed

    limits = limits or ArenaLiveLimits()
    run = active_run(session)
    if run is None:
        return {"skipped": "no_run"}
    now_ms = _ms(now)
    ctx = market_context(client)
    sync = sync_orders(session, client, run, now, ctx["rates"], limits)
    root = get_settings().data_dir / "arena"
    st = store or CandleStore(root)
    if signals is None:
        from app.arena.signals import SignalStore

        signals = SignalStore(root)

    books = open_books(session, run)
    genomes = {g.id: g for g in stage3_genomes(session)}
    parsed: dict[int, RuleGenome] = {}
    for b in books:
        g = genomes.get(b.genome_id) or session.get(ArenaGenome, b.genome_id)
        if g is not None:
            genomes[g.id] = g
            parsed_genome = parse_genome(g.genome_json)
            if isinstance(parsed_genome, RuleGenome):
                parsed[b.id] = parsed_genome

    pairs = sorted({BTC_PAIR} | {p for rg in parsed.values() for p in rg.pairs})
    last = [st.last_ts(p) for p in pairs]
    ages = [(now_ms - int(t) - STEP_MS) / 60_000 for t in last if t is not None]
    candle_age = max(ages) if ages and len(ages) == len(last) else None

    start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    sent_today = session.execute(
        select(func.count(ArenaLiveOrder.id)).where(
            ArenaLiveOrder.run_id == run.id,
            ArenaLiveOrder.sent.is_(True),
            ArenaLiveOrder.ts >= start,
        )
    ).scalar()
    recent = session.execute(
        select(ArenaLiveOrder.pair, func.count(ArenaLiveOrder.id))
        .where(
            ArenaLiveOrder.run_id == run.id,
            ArenaLiveOrder.sent.is_(True),
            ArenaLiveOrder.ts >= now - timedelta(minutes=10),
        )
        .group_by(ArenaLiveOrder.pair)
    ).all()
    other_qty, other_cash = other_pocket(session)
    mismatch, cash_missing = account_checks(session, run, ctx, other_qty, other_cash)
    kill = not entries_allowed(session)
    breakers = check_breakers(
        LiveBreakerInput(
            sent_orders_today=int(sent_today or 0),
            max_sent_same_pair_10min=max((int(n) for _p, n in recent), default=0),
            consecutive_refusals=run.consecutive_refusals,
            kill_switch=kill,
            ledger_mismatch=mismatch,
            cash_missing=cash_missing,
            candle_age_min=candle_age,
        ),
        limits,
    )
    run.last_breakers_json = json.dumps([asdict(b) for b in breakers], ensure_ascii=False)
    _pause_on(run, breakers)
    actions = {b.action for b in breakers}
    report: dict[str, Any] = {
        "run": run.id,
        "status": run.status,
        "books": len(books),
        "breakers": [b.kind for b in breakers],
        "sync": sync,
        "orders": 0,
        "demoted": 0,
    }
    if "skip_cycle" in actions:
        run.last_cycle_at = now
        report["skipped"] = "stale_data"
        return report
    orders_allowed = "pause" not in actions
    buys_allowed = orders_allowed and run.status == "running" and "no_buy" not in actions

    p2 = pl.load_stage2_params(session)
    max_dd = pl.judge_max_drawdown(session)
    warmup = int(p2.warmup_days * 86_400_000)
    data: paper.TickContext | None = None
    if parsed:
        anchor_min = min(b.anchor_ms for b in books if b.id in parsed)
        data = paper.load_tick_data(
            session, st, signals, pairs, anchor_min - warmup, now_ms, p2, funding=True
        )
    prices_all = {p: price_usd(ctx, p.split("/")[0]) for p in pairs}
    prices = {p: v for p, v in prices_all.items() if v}
    for book in books:
        genome = genomes.get(book.genome_id)
        rg = parsed.get(book.id)
        book.equity_usd = _equity(session, run, book, prices)
        positions = {
            p.pair: LivePosition(p.pair, p.qty, p.avg_cost_usd, p.entry_ts_ms)
            for p in positions_of(session, book.id)
        }
        busy = frozenset(o.pair for o in open_orders(session, run, book.id))
        signals_out: list[LiveSignal] = []
        extra: dict[str, Any] = {"genome_id": book.genome_id, "book_id": book.id}
        if book.status == "closing" or genome is None or rg is None or data is None:
            signals_out = [s for s in liquidation(positions, prices, "demotion")
                           if s.pair not in busy]  # fmt: skip
        else:
            agent = paper.run_agent(
                rg, data.candles, data.externals, book.anchor_ms, VIRTUAL_USD, warmup
            )
            state = paper.book_state(agent) if agent is not None else None
            replay_dd = state.max_drawdown if state is not None else 0.0
            dem = demotion_reason(book.equity_usd, book.allocation_usd, replay_dd, max_dd, limits)
            if dem is not None:
                _demote(session, genome, book, dem[0], dem[1], now)
                report["demoted"] += 1
                signals_out = [s for s in liquidation(positions, prices, "demotion")
                               if s.pair not in busy]  # fmt: skip
            else:
                entries = (
                    {pair: int(h["entry_ts"]) for pair, h in state.holdings.items()}
                    if state is not None
                    else {}
                )
                fresh, why = _forecasts_fresh(genome, rg.pairs, signals, now_ms, limits)
                extra |= {
                    "replay": {
                        "entries": entries,
                        "equity": state.equity if state else None,
                        "max_drawdown": replay_dd,
                        "last_bar_ms": state.last_bar_ms if state else None,
                    },
                    "forecasts": why or "ok",
                }
                signals_out = plan_actions(
                    PlanInput(
                        replay_entries=entries,
                        positions=positions,
                        busy=busy,
                        prices=prices,
                        equity_usd=book.equity_usd,
                        cash_usd=book.cash_usd,
                        position_size=rg.position_size,
                        order_type=rg.order_type,
                        now_ms=now_ms,
                        entries_allowed=buys_allowed and fresh,
                        entry_max_delay_ms=int(limits.entry_max_delay_min * 60_000),
                        min_amount_usd=limits.min_order_usd,
                    )
                )
        if orders_allowed and signals_out:
            placed = place_signals(
                session, client, run, book, signals_out, ctx, now, buys_allowed, extra
            )
            report["orders"] += len(placed)
        book.equity_usd = _equity(session, run, book, prices)
        m = _loads(book.metrics_json)
        m["peak_equity_usd"] = max(float(m.get("peak_equity_usd") or 0.0), book.equity_usd)
        m["last_cycle_at"] = now.isoformat()
        book.metrics_json = json.dumps(m, separators=(",", ":"))
        _maybe_close(session, run, book, now)
    run.last_cycle_at = now
    session.flush()
    log.info("arena_live_cycle", **{k: v for k, v in report.items() if k != "sync"})
    return report


def _pause_on(run: ArenaLiveRun, breakers: Sequence[Breaker]) -> None:
    for b in breakers:
        if b.action == "pause" and run.status == "running":
            run.status = "paused"
            run.pause_reason = b.reason
            publish(
                Notification(
                    category="arena",
                    severity="critical",
                    title="REEL : etage 3 de l'arene en pause",
                    body=f"{b.reason}. Reprise par le proprietaire.",
                    url=page_url("/arena"),
                )
            )


# --- interrupteur, pause, promotion ------------------------------------------------------------


def start_live_run(
    session: Session, client: LiveClient, budget_eur: float, now: datetime | None = None
) -> ArenaLiveRun:
    """Interrupteur "Live AI Arena" active par le proprietaire (ADR-041) : budget <= 200 EUR et
    <= cash disponible hors poche AutoCryptoBot. Aucun agent n'est promu ici : la promotion
    reste hebdomadaire."""
    validate_budget(budget_eur)
    now = now or datetime.now(UTC)
    if active_run(session) is not None:
        raise ValueError("un run reel de l'arene est deja actif")
    ctx = market_context(client)
    eur_usd = float(ctx["rates"].get("EUR") or 0.0)
    if eur_usd <= 0:
        raise ValueError("taux EUR/USD indisponible sur Revolut X")
    budget_usd = round(budget_eur * eur_usd, 2)
    _, other_cash = other_pocket(session)
    free = ctx["cash_available_usd"] - other_cash
    if free < budget_usd:
        raise ValueError(
            f"cash disponible hors AutoCryptoBot {free:.2f} $ inferieur au budget "
            f"{budget_usd:.2f} $ : deposer ou reduire le budget"
        )
    run = ArenaLiveRun(
        created_at=now,
        status="running",
        budget_eur=budget_eur,
        budget_usd=budget_usd,
        eur_usd=eur_usd,
    )
    session.add(run)
    session.flush()
    publish(
        Notification(
            category="arena",
            severity="critical",
            title=f"REEL : etage 3 de l'arene active ({budget_eur:.2f} EUR)",
            body="Ordres reels autonomes des agents de l'etage 3 sur Revolut X, budget plafonne. "
            "Premiere promotion a la prochaine revue hebdomadaire.",
            url=page_url("/arena"),
        )
    )
    return run


def stop_live_run(
    session: Session, client: LiveClient, now: datetime | None = None
) -> ArenaLiveRun | None:
    """Interrupteur coupe : ordres ouverts annules, run arrete, livres clos, positions laissees
    sur le compte, agents de l'etage 3 renvoyes a l'etage 2."""
    now = now or datetime.now(UTC)
    run = active_run(session)
    if run is None:
        return None
    cancel_all(session, client, run, now)
    for book in open_books(session, run):
        book.status = "closed"
        book.closed_at = now
        book.close_reason = book.close_reason or "switch_off"
    for g in stage3_genomes(session):
        g.stage = 2
        g.status = pl.STATUS_ALIVE
        session.add(
            ArenaStageEvent(
                ts=now, genome_id=g.id, from_stage=3, to_stage=2, generation_id=None,
                reason="interrupteur Live AI Arena coupe : retour en papier",
                metrics_json="{}",
            )
        )  # fmt: skip
    run.status = "stopped"
    run.stopped_at = now
    run.pause_reason = "interrupteur Live AI Arena coupe par le proprietaire"
    session.flush()
    publish(
        Notification(
            category="arena",
            severity="critical",
            title="REEL : etage 3 de l'arene arrete",
            body="Ordres ouverts annules ; positions laissees sur le compte Revolut X ; agents "
            "renvoyes en papier.",
            url=page_url("/arena"),
        )
    )
    return run


def set_paused(session: Session, paused: bool) -> ArenaLiveRun:
    run = active_run(session)
    if run is None:
        raise ValueError("aucun run reel de l'arene actif")
    if paused:
        run.status = "paused"
        run.pause_reason = "pause par le proprietaire"
    else:
        run.status = "running"
        run.pause_reason = None
        run.consecutive_refusals = 0
    session.flush()
    return run


def promote_ready(
    session: Session,
    now: datetime,
    client: LiveClient | None = None,
    limits: ArenaLiveLimits | None = None,
) -> ArenaGenome | None:
    """Promotion hebdomadaire vers l'etage 3 (session de l'appelant, sans commit) : le meilleur
    agent pret pour le reel, s'il reste une place et si la derniere promotion date de 7 jours."""
    limits = limits or ArenaLiveLimits()
    run = active_run(session)
    if run is None or run.status != "running":
        return None
    ok, why = can_promote(len(stage3_genomes(session)), last_stage3_promotion(session), now, limits)
    if not ok:
        log.info("arena_live_no_promotion", reason=why)
        return None
    ready = list(
        session.execute(
            select(ArenaGenome).where(
                ArenaGenome.stage == 2,
                ArenaGenome.status == pl.STATUS_READY,
                ArenaGenome.is_witness.is_(False),
            )
        ).scalars()
    )
    if not ready:
        return None

    def paper_return(g: ArenaGenome) -> float:
        book = pl.running_book(session, g.id)
        return float(_loads(book.metrics_json).get("net_return") or 0.0) if book else 0.0

    best = max(ready, key=paper_return)
    allocation = agent_allocation(run.budget_usd, limits)
    committed = sum(b.cash_usd for b in open_books(session, run))
    if client is not None:
        ctx = market_context(client)
        _, other_cash = other_pocket(session)
        if ctx["cash_available_usd"] - other_cash - committed < allocation:
            log.warning("arena_live_promotion_no_cash", genome_id=best.id)
            return None
    paper_book = pl.running_book(session, best.id)
    if paper_book is not None:
        pl.close_book(paper_book, now, "promoted_stage3")
    best.stage = 3
    best.status = pl.STATUS_ALIVE
    book = ArenaLiveBook(
        run_id=run.id,
        genome_id=best.id,
        opened_at=now,
        status="open",
        anchor_ms=_ms(now),
        allocation_usd=allocation,
        cash_usd=allocation,
        equity_usd=allocation,
    )
    session.add(book)
    session.flush()
    session.add(
        ArenaStageEvent(
            ts=now, genome_id=best.id, from_stage=2, to_stage=3, generation_id=None,
            reason=f"promu a l'etage 3 : {paper_return(best) * 100:+.2f} % en papier, "
                   f"allocation {allocation:.2f} $",
            metrics_json=json.dumps({"book_id": book.id, "allocation_usd": allocation}),
        )
    )  # fmt: skip
    publish(
        Notification(
            category="arena",
            severity="critical",
            title=f"REEL : agent #{best.id} promu a l'etage 3",
            body=f"Allocation {allocation:.2f} $ sur Revolut X.",
            url=page_url("/arena"),
        )
    )
    return best


def promote_weekly(session: Session, now: datetime) -> ArenaGenome | None:
    """Appelee par la revue hebdomadaire de l'etage 2 : sans run reel actif, ne fait rien et
    n'appelle pas Revolut X. Le cash du compte est verifie avant d'ouvrir le livre."""
    run = active_run(session)
    if run is None or run.status != "running":
        return None
    from app.revolutx import service

    if not service.is_configured():
        return None
    client = service.build_client()
    try:
        return promote_ready(session, now, client=client)
    finally:
        client.close()


# --- job ------------------------------------------------------------------------------------

_LOCK = threading.Lock()


def run_live(
    now: datetime | None = None,
    *,
    session_factory: SessionFactory | None = None,
    client_factory: Callable[[], Any] | None = None,
    store: Any = None,
    signals: Any = None,
) -> dict[str, Any]:
    """Job `arena_live` : un passage si un run reel est actif. Sans run, aucun appel a Revolut X."""
    if not _LOCK.acquire(blocking=False):
        return {"status": "skipped", "reason": "passage deja en cours"}
    try:
        from app.core.db import get_session_factory

        factory = session_factory or get_session_factory()
        t0 = time.perf_counter()
        with factory() as session:
            if active_run(session) is None:
                return {"status": "idle"}
            if client_factory is None:
                from app.revolutx import service

                if not service.is_configured():
                    return {"status": "skipped", "reason": "Revolut X non configure"}
                client_factory = service.build_client
            client = client_factory()
            try:
                report = run_cycle(
                    session, client, now or datetime.now(UTC), store=store, signals=signals
                )
                session.commit()
            finally:
                close = getattr(client, "close", None)
                if callable(close):
                    close()
        report["seconds"] = round(time.perf_counter() - t0, 2)
        return report
    finally:
        _LOCK.release()
