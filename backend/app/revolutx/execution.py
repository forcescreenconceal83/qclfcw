# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Execution d'une recommandation sur Revolut X a la demande de l'humain (ADR-021).

`plan_order` est pure : elle recalcule l'ordre depuis la recommandation stockee et liste tous les
blocages. `execute_recommendation` fait les I/O (lecture des soldes et du marche, envoi, journal).
Jamais appelee par un job ni par un agent : uniquement par la route declenchee par un clic.
"""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

log = get_logger(__name__)

QUOTE_PREFERENCE = ("USD", "USDC", "USDT", "EUR", "GBP")
TAKER_FEE = 0.0009
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "crypto-platform/revolutx")


@dataclass(frozen=True)
class ExecutionGate:
    # Revolut X est un compte reel, hors du mode paper / live de la plateforme (ADR-021)
    enabled: bool  # interrupteur revolutx_execution_enabled
    entries_allowed: bool  # kill switch inactif


@dataclass(frozen=True)
class ExecutionLimits:
    max_order_usd: float
    daily_max_usd: float
    max_snapshot_age_s: float = 900.0
    max_price_drift: float = 0.02


@dataclass(frozen=True)
class PairRule:
    symbol: str
    base: str
    quote: str
    base_step: Decimal
    quote_step: Decimal
    min_base: Decimal
    min_quote: Decimal
    active: bool = True


@dataclass(frozen=True)
class MarketQuote:
    bid: float | None
    ask: float | None
    mid: float | None


@dataclass
class OrderPlan:
    allowed: bool
    blockers: list[str] = field(default_factory=list)
    action: str = ""
    asset: str = ""
    symbol: str | None = None
    side: str = ""
    order_type: str = "market"
    fraction: float = 1.0  # part de la recommandation executee (0 a 1)
    base_size: str | None = None
    quote_size: str | None = None
    price: str | None = None
    est_price_usd: float | None = None
    est_amount_usd: float = 0.0
    est_fee_usd: float = 0.0
    client_order_id: str = ""
    body: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    source: str = "recommendation"

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}


def _dec(x: float) -> Decimal:
    return Decimal(str(x))


def _floor(x: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return x
    return (x / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _ceil(x: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return x
    return (x / step).to_integral_value(rounding=ROUND_CEILING) * step


def _fmt(x: Decimal, step: Decimal) -> str:
    return str(x.quantize(step)) if step > 0 else format(x, "f")


def scaled_amount(amount_usd: float, fraction: float) -> float:
    """Montant d'une part de recommandation, arrondi au centime (meme regle que l'interface)."""
    return round(amount_usd * fraction, 2)


def client_order_id(snapshot_id: int, action: str, asset: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{snapshot_id}:{action}:{asset}"))


def manual_client_order_id(snapshot_id: int, action: str, asset: str, intent_id: str) -> str:
    """Ordre manuel (ADR-026) : un identifiant par intention ouverte dans l'interface.

    Un double clic dans la meme fenetre renvoie le meme identifiant (refuse une seconde fois) ;
    une nouvelle fenetre permet un nouvel ordre volontaire sur le meme actif.
    """
    return str(uuid.uuid5(NAMESPACE, f"{snapshot_id}:{action}:{asset}:manual:{intent_id}"))


def plan_order(
    rec: dict[str, Any],
    *,
    order_type: str,
    confirm_amount_usd: float | None,
    gate: ExecutionGate,
    limits: ExecutionLimits,
    snapshot_id: int,
    snapshot_age_s: float,
    executed_today_usd: float,
    available: dict[str, float],
    pairs: dict[str, PairRule],
    tickers: dict[str, MarketQuote],
    rates: dict[str, float],
    fraction: float = 1.0,
    order_id: str | None = None,
) -> OrderPlan:
    """Ordre exact a envoyer et blocages. `confirm_amount_usd` None = previsualisation.

    `fraction` : part de la recommandation a executer (0,5 = la moitie). Le montant a confirmer
    est celui de cette part, arrondi au centime.
    """
    action = str(rec["action"])
    asset = str(rec["asset"])
    valid_fraction = 0.0 < fraction <= 1.0
    share = fraction if valid_fraction else 1.0
    amount = scaled_amount(float(rec["amount_usd"]), share)
    p = OrderPlan(
        allowed=False,
        action=action,
        asset=asset,
        side=action,
        order_type=order_type,
        fraction=fraction,
        client_order_id=order_id or client_order_id(snapshot_id, action, asset),
    )
    b = p.blockers
    if not valid_fraction:
        b.append(f"Pourcentage d'execution invalide ({fraction * 100:.0f} %) : entre 1 et 100 %")
    if not gate.enabled:
        b.append("Execution Revolut X desactivee dans Configuration")
    if action == "buy" and not gate.entries_allowed:
        b.append("Kill switch actif : achat refuse")
    if order_type not in {"market", "limit"}:
        b.append(f"Type d'ordre inconnu : {order_type}")
    if snapshot_age_s > limits.max_snapshot_age_s:
        b.append(
            f"Calcul vieux de {snapshot_age_s / 60:.0f} minutes "
            f"(max {limits.max_snapshot_age_s / 60:.0f} minutes) : actualiser"
        )
    if confirm_amount_usd is not None and abs(confirm_amount_usd - amount) > 0.01:
        b.append("Montant confirme different du montant recommande : actualiser")

    candidates = [
        pairs[f"{asset}/{q}"]
        for q in QUOTE_PREFERENCE
        if f"{asset}/{q}" in pairs
        and pairs[f"{asset}/{q}"].active
        and q in rates
        and (tickers.get(f"{asset}/{q}") or MarketQuote(None, None, None)).mid
    ]
    chosen: PairRule | None = None
    if action == "sell":
        chosen = candidates[0] if candidates else None
    else:
        for c in candidates:
            if available.get(c.quote, 0.0) * rates[c.quote] >= amount - 0.01:
                chosen = c
                break
        if chosen is None and candidates:
            cash = ", ".join(f"{available.get(c.quote, 0.0):.2f} {c.quote}" for c in candidates)
            b.append(
                f"Cash insuffisant pour {amount:.2f} USD (disponible : {cash}) : vendre d'abord"
            )
    if not candidates:
        b.append(f"Aucune paire active cotee pour {asset} sur Revolut X")
    if chosen is None:
        return p

    t = tickers[chosen.symbol]
    rate = rates[chosen.quote]
    mid = float(t.mid or 0.0)
    p.symbol = chosen.symbol
    p.est_price_usd = mid * rate
    ref = float(rec.get("price_usd") or 0.0)
    if ref > 0 and abs(p.est_price_usd / ref - 1.0) > limits.max_price_drift:
        b.append(
            f"Le prix a bouge de {(p.est_price_usd / ref - 1.0) * 100:+.1f} % depuis le calcul "
            f"(max {limits.max_price_drift * 100:.0f} %) : actualiser"
        )

    config: dict[str, Any] = {}
    if action == "sell":
        held = available.get(asset, 0.0)
        whole = held if (rec.get("fraction_of_holding") or 0.0) >= 0.999 else float(rec["qty"])
        wanted = min(whole, held) * share
        qty = _floor(_dec(wanted), chosen.base_step)
        p.base_size = _fmt(qty, chosen.base_step)
        config["base_size"] = p.base_size
        p.est_amount_usd = float(qty) * p.est_price_usd
        if qty <= 0 or qty < chosen.min_base:
            b.append(
                f"Quantite {p.base_size} {asset} sous le minimum de la paire ({chosen.min_base})"
            )
    else:
        quote_amount = _floor(_dec(amount / rate), chosen.quote_step)
        p.quote_size = _fmt(quote_amount, chosen.quote_step)
        config["quote_size"] = p.quote_size
        p.est_amount_usd = float(quote_amount) * rate
        if quote_amount < chosen.min_quote:
            b.append(
                f"Montant {p.quote_size} {chosen.quote} sous le minimum de la paire "
                f"({chosen.min_quote})"
            )
    if order_type == "limit":
        # post-only au meilleur prix du bon cote : ordre maker, 0 % de frais, peut ne pas s'executer
        if action == "buy":
            price = _floor(_dec(float(t.bid or t.mid or 0.0)), chosen.quote_step)
        else:
            price = _ceil(_dec(float(t.ask or t.mid or 0.0)), chosen.quote_step)
        p.price = _fmt(price, chosen.quote_step)
        config["price"] = p.price
        config["execution_instructions"] = ["post_only"]
        p.est_fee_usd = 0.0
    else:
        p.est_fee_usd = p.est_amount_usd * TAKER_FEE

    if p.est_amount_usd > limits.max_order_usd:
        b.append(
            f"Montant {p.est_amount_usd:.2f} USD au-dessus du plafond par ordre "
            f"({limits.max_order_usd:.0f} USD, Configuration)"
        )
    if executed_today_usd + p.est_amount_usd > limits.daily_max_usd:
        b.append(
            f"Plafond du jour depasse : {executed_today_usd:.2f} USD deja executes + "
            f"{p.est_amount_usd:.2f} USD > {limits.daily_max_usd:.0f} USD"
        )

    p.body = {
        "client_order_id": p.client_order_id,
        "symbol": chosen.symbol.replace("/", "-"),
        "side": action,
        "order_configuration": {order_type: config},
    }
    p.allowed = not b
    return p


# ---------------------------------------------------------------------------
# I/O


class ExecutionError(RuntimeError):
    def __init__(self, status: int, message: str, plan: OrderPlan | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.plan = plan


def _pair_rules(raw: dict[str, dict[str, Any]]) -> dict[str, PairRule]:
    out: dict[str, PairRule] = {}
    for key, v in raw.items():
        sym = key.replace("-", "/")
        base, _, quote = sym.partition("/")
        try:
            out[sym] = PairRule(
                symbol=sym,
                base=str(v.get("base") or base),
                quote=str(v.get("quote") or quote),
                base_step=Decimal(str(v.get("base_step") or "0")),
                quote_step=Decimal(str(v.get("quote_step") or "0")),
                min_base=Decimal(str(v.get("min_order_size") or "0")),
                min_quote=Decimal(str(v.get("min_order_size_quote") or "0")),
                active=str(v.get("status", "active")) == "active",
            )
        except ArithmeticError:
            continue
    return out


def executed_today_usd(session: Session, now: datetime | None = None) -> float:
    from app.models.revolutx import RevolutXExecution

    now = now or datetime.now(UTC)
    start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    total = session.execute(
        select(func.coalesce(func.sum(RevolutXExecution.est_amount_usd), 0.0)).where(
            RevolutXExecution.created_at >= start,
            RevolutXExecution.created_at < start + timedelta(days=1),
            RevolutXExecution.status != "error",
        )
    ).scalar()
    return float(total or 0.0)


def _find_recommendation(payload: dict[str, Any], action: str, asset: str) -> dict[str, Any]:
    for r in payload.get("recommendations") or []:
        if r.get("action") == action and r.get("asset") == asset:
            return dict(r)
    raise ExecutionError(404, "Recommandation absente du dernier calcul : actualiser")


def _manual_opportunity(
    payload: dict[str, Any], action: str, asset: str, amount_usd: float | None
) -> tuple[dict[str, Any] | None, list[str], list[str]]:
    """Ordre manuel sur un candidat du dernier calcul (ADR-026) : recommandation synthetique."""
    from app.strategies.opportunities import OpportunityParams, manual_opportunity_order

    opp = payload.get("opportunities") or {}
    candidates = {str(c.get("asset")): c for c in opp.get("candidates") or []}
    candidate = candidates.get(asset)
    if candidate is None:
        raise ExecutionError(404, f"{asset} absent des opportunites du dernier calcul : actualiser")
    wallet = {str(w.get("asset")): w for w in payload.get("wallet") or []}
    params = OpportunityParams(**(opp.get("params") or {}))
    order = manual_opportunity_order(
        candidate,
        action=action,
        amount_usd=amount_usd,
        holding=wallet.get(asset),
        wallet_total_usd=float((payload.get("summary") or {}).get("total_value_usd") or 0.0),
        held_alt_weight=float((opp.get("pocket") or {}).get("held_alt_weight") or 0.0),
        n_held_opportunities=sum(1 for a in wallet if a in candidates),
        params=params,
    )
    return order.rec, order.blockers, order.warnings


def prepare(
    session: Session,
    client: Any,
    *,
    snapshot_id: int,
    action: str,
    asset: str,
    order_type: str,
    confirm_amount_usd: float | None,
    settings: Settings | None = None,
    now: datetime | None = None,
    fraction: float = 1.0,
    source: str = "recommendation",
    amount_usd: float | None = None,
    intent_id: str | None = None,
) -> tuple[OrderPlan, dict[str, Any]]:
    """Relit le dernier calcul, les soldes et le marche, puis planifie l'ordre.

    `source="manual_opportunity"` : achat ou vente decides par l'humain sur un candidat etudie
    (ADR-026), montant saisi pour un achat, identifiant d'ordre lie a `intent_id`.
    """
    from app.revolutx import service
    from app.risk.killswitch import entries_allowed

    s = settings or get_settings()
    now = now or datetime.now(UTC)
    snap = service.latest_snapshot(session)
    if snap is None or snap.id != snapshot_id:
        raise ExecutionError(409, "Le calcul affiche n'est plus le dernier : actualiser")
    payload = json.loads(snap.payload_json)
    warnings: list[str] = []
    order_id: str | None = None
    if source == "manual_opportunity":
        if not intent_id:
            raise ExecutionError(400, "intent_id requis pour un ordre manuel")
        manual, blockers, warnings = _manual_opportunity(payload, action, asset, amount_usd)
        order_id = manual_client_order_id(snap.id, action, asset, intent_id)
        if manual is None:
            empty = OrderPlan(
                allowed=False,
                blockers=blockers,
                action=action,
                asset=asset,
                side=action,
                order_type=order_type,
                fraction=fraction,
                client_order_id=order_id,
                warnings=warnings,
                source=source,
            )
            return empty, {}
        rec = manual
    elif source == "recommendation":
        rec = _find_recommendation(payload, action, asset)
    else:
        raise ExecutionError(400, f"source inconnue : {source}")
    balances = client.balances()
    available = {
        str(b.get("currency", "")).upper(): float(b.get("available") or 0.0) for b in balances
    }
    tickers = service.ticker_map(client.tickers())
    quotes = {
        sym: MarketQuote(bid=t["bid"], ask=t["ask"], mid=t["mid"]) for sym, t in tickers.items()
    }
    plan = plan_order(
        rec,
        order_type=order_type,
        confirm_amount_usd=confirm_amount_usd,
        gate=ExecutionGate(
            enabled=s.revolutx_execution_enabled,
            entries_allowed=entries_allowed(session),
        ),
        limits=ExecutionLimits(
            max_order_usd=s.revolutx_max_order_usd, daily_max_usd=s.revolutx_daily_max_usd
        ),
        snapshot_id=snap.id,
        snapshot_age_s=(now - snap.ts).total_seconds(),
        executed_today_usd=executed_today_usd(session, now),
        available=available,
        pairs=_pair_rules(client.pairs()),
        tickers=quotes,
        rates=service.usd_rates(tickers),
        fraction=fraction,
        order_id=order_id,
    )
    plan.warnings = warnings
    plan.source = source
    return plan, rec


_execute_lock = threading.Lock()


def execute_recommendation(
    session: Session,
    client: Any,
    *,
    snapshot_id: int,
    action: str,
    asset: str,
    order_type: str,
    confirm_amount_usd: float,
    settings: Settings | None = None,
    fraction: float = 1.0,
    source: str = "recommendation",
    amount_usd: float | None = None,
    intent_id: str | None = None,
) -> dict[str, Any]:
    """Envoie l'ordre si tous les controles passent. Un seul envoi a la fois, idempotent."""
    from app.models import Order
    from app.models.revolutx import RevolutXExecution
    from app.revolutx.client import RevolutXError
    from app.risk.events import emit

    with _execute_lock:
        plan, rec = prepare(
            session,
            client,
            snapshot_id=snapshot_id,
            action=action,
            asset=asset,
            order_type=order_type,
            confirm_amount_usd=confirm_amount_usd,
            settings=settings,
            fraction=fraction,
            source=source,
            amount_usd=amount_usd,
            intent_id=intent_id,
        )
        existing = session.get(RevolutXExecution, plan.client_order_id)
        if existing is not None and existing.status != "error":
            raise ExecutionError(409, "Cet ordre a deja ete envoye", plan)
        if not plan.allowed or plan.body is None:
            raise ExecutionError(409, "Ordre refuse : " + " ; ".join(plan.blockers), plan)
        row = existing or RevolutXExecution(client_order_id=plan.client_order_id)
        row.snapshot_id = snapshot_id
        row.action = action
        row.asset = asset
        row.symbol = plan.symbol or ""
        row.order_type = order_type
        row.est_amount_usd = plan.est_amount_usd
        row.fraction = fraction
        row.source = source
        row.request_json = json.dumps(plan.body)
        row.inputs_json = json.dumps(rec.get("inputs") or {}, default=str)
        row.status = "sending"
        row.error = None
        session.add(row)
        session.flush()
        try:
            result = client.place_order(plan.body)
        except RevolutXError as exc:
            row.status = "error"
            row.error = str(exc)[:500]
            session.flush()
            emit(
                session,
                "revolutx_order_failed",
                "warning",
                {"asset": asset, "action": action, "error": row.error, "source": source},
                action="none",
                engine="revolutx",
            )
            raise ExecutionError(502, f"Revolut X a refuse l'ordre : {exc.message}", plan) from exc
        row.venue_order_id = str(result.get("venue_order_id") or "")
        row.status = str(result.get("state") or "new")
        row.response_json = json.dumps(result)
        est_price = plan.est_price_usd or float(rec.get("price_usd") or 0.0)
        session.add(
            Order(
                engine="revolutx",
                pair=plan.symbol or asset,
                side=action,
                order_type=order_type,
                qty=float(plan.base_size) if plan.base_size else plan.est_amount_usd / est_price,
                price=est_price,
                fill_price=None,
                fees=plan.est_fee_usd,
                status=row.status,
                details_json=json.dumps(
                    {
                        "venue_order_id": row.venue_order_id,
                        "client_order_id": plan.client_order_id,
                        "fraction": fraction,
                        "source": source,
                        "recommendation": rec,
                        "request": plan.body,
                    },
                    default=str,
                ),
            )
        )
        emit(
            session,
            "revolutx_order_sent",
            "warning",
            {
                "asset": asset,
                "action": action,
                "symbol": plan.symbol,
                "amount_usd": round(plan.est_amount_usd, 2),
                "fraction": fraction,
                "order_type": order_type,
                "state": row.status,
                "by": "human",
                "source": source,
            },
            action="order_" + action,
            engine="revolutx",
        )
        session.flush()
        log.info(
            "revolutx_order_sent",
            asset=asset,
            action=action,
            symbol=plan.symbol,
            amount=round(plan.est_amount_usd, 2),
            state=row.status,
        )
        return {"plan": plan.to_dict(), "venue_order_id": row.venue_order_id, "state": row.status}
