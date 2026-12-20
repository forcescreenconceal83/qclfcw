# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AutoCryptoBot en reel (ADR-030) : envoi des ordres du livre "ia", suivi des executions,
reservations du livre, annulation des ordres limite perimes, controles du compte.

Aucun appel LLM ici. Chaque ordre passe par `plan_order` (paire, pas, minimum, cash, kill switch)
et porte ses inputs (regle 4). Le livre n'enregistre que ce que Revolut X a reellement execute.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models import AutobotBook, AutobotOrder, AutobotPosition, AutobotRun, Order
from app.revolutx.execution import (
    NAMESPACE,
    ExecutionGate,
    ExecutionLimits,
    MarketQuote,
    _pair_rules,
    plan_order,
)
from app.strategies.autobot import AutobotParams, BotSignal, Pocket, Position

log = get_logger(__name__)

LIMIT_RULES = frozenset({"entry", "rebalance", "take_profit"})
FINAL_STATES = frozenset({"filled", "cancelled", "canceled", "rejected", "expired", "replaced"})
LIMIT_TTL = timedelta(minutes=55)
QTY_TOLERANCE = 1.001
CASH_TOLERANCE_USD = 1.0
DUST_USD = 1.0  # reste de position en dessous : retire du livre, laisse sur le compte (ADR-043)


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


def live_order_id(run_id: int, decision_id: int | None, asset: str, action: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"autobot:{run_id}:{decision_id}:{asset}:{action}"))


def market_context(client: LiveClient) -> dict[str, Any]:
    from app.revolutx import service

    tickers = service.ticker_map(client.tickers())
    rates = service.usd_rates(tickers)
    balances = client.balances()
    available = {str(b.get("currency", "")).upper(): _f(b.get("available")) for b in balances}
    totals = {
        str(b.get("currency", "")).upper(): _f(b.get("total")) + _f(b.get("staked"))
        for b in balances
    }
    cash_available_usd = sum(
        qty * rates[c] for c, qty in available.items() if c in service.CASH and c in rates
    )
    return {
        "tickers": tickers,
        "rates": rates,
        "available": available,
        "totals": totals,
        "cash_available_usd": cash_available_usd,
    }


def open_orders(session: Session, run: AutobotRun) -> list[AutobotOrder]:
    return list(
        session.execute(
            select(AutobotOrder).where(
                AutobotOrder.run_id == run.id,
                AutobotOrder.book == "ia",
                AutobotOrder.mode == "live",
                AutobotOrder.closed.is_(False),
            )
        ).scalars()
    )


def _position(session: Session, run: AutobotRun, asset: str) -> AutobotPosition | None:
    return session.get(AutobotPosition, (run.id, "ia", asset))


def _apply_fill(
    session: Session,
    run: AutobotRun,
    book: AutobotBook,
    o: AutobotOrder,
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
    inputs = json.loads(o.inputs_json or "{}")
    if delta > 1e-12:
        if o.action == "buy":
            pos = _position(session, run, o.asset)
            if pos is None:
                session.add(
                    AutobotPosition(
                        run_id=run.id,
                        book="ia",
                        asset=o.asset,
                        qty=delta,
                        avg_cost_usd=px_usd,
                        tp_done=0,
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
            pos = _position(session, run, o.asset)
            if pos is None:
                session.add(
                    AutobotPosition(
                        run_id=run.id,
                        book="ia",
                        asset=o.asset,
                        qty=unfilled,
                        avg_cost_usd=float(inputs.get("position_avg_cost_usd") or o.price_usd),
                        tp_done=int(inputs.get("position_tp_done") or 0),
                        opened_at=now,
                    )
                )
            else:
                pos.qty += unfilled
        elif o.rule == "take_profit":
            pos = _position(session, run, o.asset)
            if pos is not None:
                pos.tp_done += 1
    o.status = state
    o.closed = True


def sync_live_orders(
    session: Session, client: LiveClient, run: AutobotRun, now: datetime, rates: dict[str, float]
) -> dict[str, int]:
    """Relit les ordres ouverts, applique les executions, annule les limites perimees."""
    from app.revolutx.client import RevolutXError

    book = session.get(AutobotBook, (run.id, "ia"))
    assert book is not None
    report = {"checked": 0, "closed": 0, "cancelled": 0}
    for o in open_orders(session, run):
        if not o.venue_order_id:
            continue
        try:
            detail = client.order(o.venue_order_id)
            state = str(detail.get("status") or "").lower()
            if state not in FINAL_STATES and o.order_type == "limit" and now - o.ts > LIMIT_TTL:
                client.cancel_order(o.venue_order_id)
                detail = client.order(o.venue_order_id)
                if str(detail.get("status") or "").lower() not in FINAL_STATES:
                    detail = {**detail, "status": "cancelled"}
                report["cancelled"] += 1
        except RevolutXError as exc:
            log.warning("autobot_sync_failed", order=o.id, error=str(exc)[:200])
            continue
        report["checked"] += 1
        _apply_fill(session, run, book, o, detail, rates, now)
        if o.closed:
            report["closed"] += 1
    session.flush()
    return report


def cancel_all(session: Session, client: LiveClient, run: AutobotRun, now: datetime) -> None:
    from app.revolutx.client import RevolutXError

    ctx = market_context(client)
    for o in open_orders(session, run):
        if o.venue_order_id:
            try:
                client.cancel_order(o.venue_order_id)
            except RevolutXError as exc:
                log.warning("autobot_cancel_failed", order=o.id, error=str(exc)[:200])
    book = session.get(AutobotBook, (run.id, "ia"))
    assert book is not None
    for o in open_orders(session, run):
        if not o.venue_order_id:
            continue
        try:
            detail = client.order(o.venue_order_id)
        except RevolutXError:
            detail = {}
        if str(detail.get("status") or "").lower() not in FINAL_STATES:
            detail = {**detail, "status": "cancelled"}
        _apply_fill(session, run, book, o, detail, ctx["rates"], now)
    session.flush()


def place_live_signals(
    session: Session,
    client: LiveClient,
    run: AutobotRun,
    decision_id: int | None,
    signals: list[BotSignal],
    params: AutobotParams,
    ctx: dict[str, Any],
    now: datetime,
    entries_allowed: bool,
) -> list[AutobotOrder]:
    """Envoie les ordres reels (ventes d'abord). Reserve le cash ou la quantite a l'envoi."""
    from app.revolutx.client import RevolutXError
    from app.risk.events import emit

    book = session.get(AutobotBook, (run.id, "ia"))
    assert book is not None
    busy = {o.asset for o in open_orders(session, run)}
    pairs = _pair_rules(client.pairs())
    quotes = {
        s: MarketQuote(bid=t["bid"], ask=t["ask"], mid=t["mid"]) for s, t in ctx["tickers"].items()
    }
    placed: list[AutobotOrder] = []
    for s in sorted(signals, key=lambda x: x.action != "sell"):
        if s.asset in busy:
            continue  # un ordre deja ouvert sur cet actif : on attend son execution
        market = s.rule not in LIMIT_RULES or not params.use_limit_orders
        order_type = "market" if market else "limit"
        cid = live_order_id(run.id, decision_id, s.asset, s.action)
        if session.execute(
            select(AutobotOrder.id).where(AutobotOrder.client_order_id == cid)
        ).first():
            continue  # idempotence : ce signal a deja ete envoye
        pos = _position(session, run, s.asset)
        rec = {
            "action": s.action,
            "asset": s.asset,
            "amount_usd": s.amount_usd,
            "qty": s.qty,
            "price_usd": s.price_usd,
            "fraction_of_holding": None,  # jamais plus que la quantite du livre
        }
        plan = plan_order(
            rec,
            order_type=order_type,
            confirm_amount_usd=None,
            gate=ExecutionGate(enabled=True, entries_allowed=entries_allowed),
            limits=ExecutionLimits(
                max_order_usd=run.budget_usd * 1.05,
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
            **s.inputs,
            "plan": {k: v for k, v in plan.to_dict().items() if k != "body"},
            "position_avg_cost_usd": pos.avg_cost_usd if pos else None,
            "position_tp_done": pos.tp_done if pos else 0,
        }
        row = AutobotOrder(
            run_id=run.id,
            book="ia",
            decision_id=decision_id,
            ts=now,
            mode="live",
            action=s.action,
            asset=s.asset,
            qty=float(plan.base_size) if plan.base_size else s.qty,
            price_usd=s.price_usd,
            amount_usd=round(plan.est_amount_usd or s.amount_usd, 2),
            rule=s.rule,
            order_type=order_type,
            symbol=plan.symbol or "",
            client_order_id=cid,
            inputs_json=json.dumps(inputs, default=str),
            closed=True,
        )
        session.add(row)
        if not plan.allowed or plan.body is None:
            row.status = "blocked"
            row.error = " ; ".join(plan.blockers)[:1000]
            if s.action == "sell" and pos is not None and _below_minimum(plan.blockers):
                # reste invendable : sorti du livre, laisse sur le compte (ADR-043)
                row.rule = "dust"
                session.delete(pos)
            session.flush()
            continue
        try:
            result = client.place_order(plan.body)
        except RevolutXError as exc:
            row.status = "rejected"
            row.error = str(exc)[:1000]
            run.consecutive_refusals += 1
            session.flush()
            emit(
                session,
                "autobot_order_failed",
                "warning",
                {"asset": s.asset, "action": s.action, "error": row.error, "run": run.id},
                engine="autobot",
            )
            continue
        run.consecutive_refusals = 0
        if s.action == "buy" and plan.symbol and plan.quote_size:
            # cash du compte consomme par cet ordre : les achats suivants choisissent une autre
            # devise de cotation ou sont bloques, au lieu d'etre refuses par Revolut X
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
                engine="autobot",
                pair=plan.symbol or s.asset,
                side=s.action,
                order_type=order_type,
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
            "autobot_order_sent",
            "warning",
            {
                "asset": s.asset,
                "action": s.action,
                "amount_usd": row.amount_usd,
                "order_type": order_type,
                "rule": s.rule,
                "state": row.status,
                "run": run.id,
            },
            engine="autobot",
        )
        placed.append(row)
    session.flush()
    return placed


def _below_minimum(blockers: list[str]) -> bool:
    return any("minimum" in b.lower() for b in blockers)


def account_checks(session: Session, run: AutobotRun, ctx: dict[str, Any]) -> tuple[bool, bool]:
    """(ecart de livre, cash absent) : le livre ne peut exceder ce que le compte detient, une
    fois retiree la poche reelle de l'arene (ADR-041 ; vide sans run reel de l'arene)."""
    from app.arena.live import pocket_holdings as arena_pocket_holdings

    arena_qty, arena_cash = arena_pocket_holdings(session)
    book = session.get(AutobotBook, (run.id, "ia"))
    assert book is not None
    mismatch = False
    reserved_sell: dict[str, float] = {}
    reserved_buy = 0.0
    for o in open_orders(session, run):
        if o.action == "sell":
            reserved_sell[o.asset] = reserved_sell.get(o.asset, 0.0) + (o.qty - o.applied_qty)
        else:
            reserved_buy += o.reserved_usd
    for p in session.execute(
        select(AutobotPosition).where(
            AutobotPosition.run_id == run.id, AutobotPosition.book == "ia"
        )
    ).scalars():
        held = p.qty + reserved_sell.get(p.asset, 0.0) + arena_qty.get(p.asset, 0.0)
        if held > ctx["totals"].get(p.asset, 0.0) * QTY_TOLERANCE + 1e-9:
            mismatch = True
    cash_missing = ctx["cash_available_usd"] - arena_cash + CASH_TOLERANCE_USD < book.cash_usd
    return mismatch, cash_missing


def decision_pocket(
    session: Session, run: AutobotRun, pocket: Pocket, prices: dict[str, float]
) -> Pocket:
    """Poche vue par la decision : les ordres ouverts comptent comme deja executes.

    Sans cela, le cash reserve et les quantites en cours de vente disparaissent de l'equity : les
    cibles retrecissent et la regle revend ce qui vient d'etre achete (bug du 2026-09-15).
    """
    positions = dict(pocket.positions)
    for o in open_orders(session, run):
        if o.action == "buy":
            remaining = max(o.reserved_usd - o.applied_qty * (o.filled_price_usd or 0.0), 0.0)
            price = prices.get(o.asset) or o.price_usd
            add = remaining / price if price > 0 else 0.0
        else:
            add = o.qty - o.applied_qty
        if add <= 0:
            continue
        pos = positions.get(o.asset)
        if pos is None:
            price = prices.get(o.asset) or o.price_usd
            positions[o.asset] = Position(o.asset, add, price)
        else:
            positions[o.asset] = replace(pos, qty=pos.qty + add)
    return Pocket(cash_usd=pocket.cash_usd, positions=positions)


def pocket_reservations(session: Session, run: AutobotRun, prices: dict[str, float]) -> float:
    """Valeur des ordres ouverts (cash reserve et quantites en cours de vente) pour l'equity."""
    total = 0.0
    for o in open_orders(session, run):
        if o.action == "buy":
            total += max(o.reserved_usd - o.applied_qty * (o.filled_price_usd or 0.0), 0.0)
            total += o.applied_qty * prices.get(o.asset, o.price_usd)
        else:
            total += (o.qty - o.applied_qty) * prices.get(o.asset, o.price_usd)
    return total


def live_pocket_holdings(session: Session) -> tuple[dict[str, float], float]:
    """Quantites et cash de la poche reelle active, a retirer du wallet du conseiller."""
    run = session.execute(
        select(AutobotRun).where(
            AutobotRun.mode == "live", AutobotRun.status.in_(("running", "paused"))
        )
    ).scalar_one_or_none()
    if run is None:
        return {}, 0.0
    qty: dict[str, float] = {}
    for p in session.execute(
        select(AutobotPosition).where(
            AutobotPosition.run_id == run.id, AutobotPosition.book == "ia"
        )
    ).scalars():
        qty[p.asset] = qty.get(p.asset, 0.0) + p.qty
    cash = 0.0
    book = session.get(AutobotBook, (run.id, "ia"))
    if book is not None:
        cash = book.cash_usd
    for o in open_orders(session, run):
        if o.action == "sell":
            qty[o.asset] = qty.get(o.asset, 0.0) + (o.qty - o.applied_qty)
        else:
            cash += max(o.reserved_usd - o.applied_qty * (o.filled_price_usd or 0.0), 0.0)
    return qty, cash


def now_utc() -> datetime:
    return datetime.now(UTC)
