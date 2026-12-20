# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""PnL d'un compte Revolut X a partir des ordres executes. Fonctions pures.

Methode du prix de revient moyen pondere par actif. Frais reels inclus (regle 7). Le PnL est
calcule dans la devise de cotation puis converti en USD au taux fourni (taux courant, ADR-018).
Les avoirs arrives hors historique (depot, transfert) n'ont pas de prix de revient.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

EPS = 1e-12


@dataclass(frozen=True)
class FilledOrder:
    id: str
    ts: int  # ms
    base: str
    quote: str
    side: str  # buy | sell
    qty: float  # quantite executee en base
    price: float  # prix moyen d'execution en devise de cotation
    fee: float = 0.0
    fee_currency: str | None = None


@dataclass
class Lot:
    qty: float = 0.0
    cost_usd: float = 0.0  # cout total des unites detenues (frais d'achat inclus)

    @property
    def avg_cost_usd(self) -> float | None:
        return self.cost_usd / self.qty if self.qty > EPS else None


@dataclass(frozen=True)
class TradeResult:
    order: FilledOrder
    value_usd: float
    fee_usd: float
    realized_pnl_usd: float | None = None  # ventes uniquement
    cost_basis_usd: float | None = None  # prix de revient unitaire au moment de la vente
    return_pct: float | None = None
    unmatched_qty: float = 0.0  # quantite vendue sans prix de revient connu
    skipped: bool = False  # devise de cotation sans taux USD


def replay(
    orders: list[FilledOrder], rates_usd: Mapping[str, float]
) -> tuple[list[TradeResult], dict[str, Lot]]:
    """Rejoue les ordres dans l'ordre chronologique. Retourne les resultats et les lots restants."""
    lots: dict[str, Lot] = {}
    results: list[TradeResult] = []
    for o in sorted(orders, key=lambda x: (x.ts, x.id)):
        rate = rates_usd.get(o.quote)
        if rate is None or o.qty <= 0 or o.price <= 0:
            results.append(TradeResult(order=o, value_usd=0.0, fee_usd=0.0, skipped=True))
            continue
        value_usd = o.qty * o.price * rate
        fee_in_base = o.fee_currency == o.base
        fee_usd = o.fee * o.price * rate if fee_in_base else o.fee * rate
        lot = lots.setdefault(o.base, Lot())
        if o.side == "buy":
            if fee_in_base:
                lot.qty += o.qty - o.fee
                lot.cost_usd += value_usd
            else:
                lot.qty += o.qty
                lot.cost_usd += value_usd + fee_usd
            results.append(TradeResult(order=o, value_usd=value_usd, fee_usd=fee_usd))
            continue
        removed = o.qty + (o.fee if fee_in_base else 0.0)
        proceeds = value_usd - (0.0 if fee_in_base else fee_usd)
        avg = lot.avg_cost_usd
        matched = min(removed, lot.qty) if avg is not None else 0.0
        realized: float | None = None
        ret: float | None = None
        if matched > EPS and avg is not None:
            share = matched / removed
            cost = avg * matched
            realized = proceeds * share - cost
            ret = realized / cost if cost > 0 else None
            lot.qty -= matched
            lot.cost_usd -= cost
            if lot.qty <= EPS:
                lot.qty, lot.cost_usd = 0.0, 0.0
        results.append(
            TradeResult(
                order=o,
                value_usd=value_usd,
                fee_usd=fee_usd,
                realized_pnl_usd=realized,
                cost_basis_usd=avg,
                return_pct=ret,
                unmatched_qty=max(0.0, removed - matched),
            )
        )
    return results, {k: v for k, v in lots.items() if v.qty > EPS or v.cost_usd > EPS}


def _trade_ref(t: TradeResult) -> dict[str, Any]:
    return {
        "asset": t.order.base,
        "pnl_usd": t.realized_pnl_usd,
        "return_pct": t.return_pct,
        "ts": t.order.ts,
        "order_id": t.order.id,
    }


def compute_stats(
    trades: list[TradeResult],
    lots: Mapping[str, Lot],
    holdings_qty: Mapping[str, float],
    prices_usd: Mapping[str, float],
    since_ts: int | None = None,
) -> dict[str, Any]:
    """Statistiques gains / pertes. `since_ts` ajoute le PnL realise depuis cette date."""
    priced = [t for t in trades if not t.skipped]
    closed = [t for t in priced if t.realized_pnl_usd is not None]
    wins = [t for t in closed if (t.realized_pnl_usd or 0.0) > 0]
    losses = [t for t in closed if (t.realized_pnl_usd or 0.0) < 0]
    gross_win = sum(t.realized_pnl_usd or 0.0 for t in wins)
    gross_loss = -sum(t.realized_pnl_usd or 0.0 for t in losses)

    per_asset: dict[str, dict[str, Any]] = {}

    def row(asset: str) -> dict[str, Any]:
        return per_asset.setdefault(
            asset,
            {
                "asset": asset,
                "realized_pnl_usd": 0.0,
                "unrealized_pnl_usd": None,
                "fees_usd": 0.0,
                "volume_usd": 0.0,
                "n_trades": 0,
                "qty_known": 0.0,
                "qty_unknown": 0.0,
                "avg_cost_usd": None,
                "value_usd": 0.0,
            },
        )

    for t in priced:
        r = row(t.order.base)
        r["realized_pnl_usd"] += t.realized_pnl_usd or 0.0
        r["fees_usd"] += t.fee_usd
        r["volume_usd"] += t.value_usd
        r["n_trades"] += 1

    unrealized = 0.0
    unknown_value = 0.0
    for asset, qty in holdings_qty.items():
        price = prices_usd.get(asset)
        if price is None or qty <= EPS:
            continue
        lot = lots.get(asset)
        avg = lot.avg_cost_usd if lot else None
        known = min(qty, lot.qty) if lot and avg is not None else 0.0
        r = row(asset)
        r["value_usd"] = qty * price
        r["qty_known"] = known
        r["qty_unknown"] = qty - known
        r["avg_cost_usd"] = avg
        if known > EPS and avg is not None:
            u = known * (price - avg)
            r["unrealized_pnl_usd"] = u
            unrealized += u
        unknown_value += (qty - known) * price

    realized = sum(t.realized_pnl_usd or 0.0 for t in closed)
    recent = (
        sum(t.realized_pnl_usd or 0.0 for t in closed if t.order.ts >= since_ts)
        if since_ts is not None
        else None
    )
    return {
        "n_trades": len(priced),
        "n_buys": sum(1 for t in priced if t.order.side == "buy"),
        "n_sells": sum(1 for t in priced if t.order.side == "sell"),
        "n_skipped": len(trades) - len(priced),
        "realized_pnl_usd": realized,
        "realized_pnl_recent_usd": recent,
        "unrealized_pnl_usd": unrealized,
        "total_pnl_usd": realized + unrealized,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": len(wins) / (len(wins) + len(losses)) if (wins or losses) else None,
        "avg_win_usd": gross_win / len(wins) if wins else None,
        "avg_loss_usd": -gross_loss / len(losses) if losses else None,
        "profit_factor": gross_win / gross_loss if gross_loss > 0 else None,
        "best_trade": _trade_ref(max(closed, key=lambda t: t.realized_pnl_usd or 0.0))
        if closed
        else None,
        "worst_trade": _trade_ref(min(closed, key=lambda t: t.realized_pnl_usd or 0.0))
        if closed
        else None,
        "fees_usd": sum(t.fee_usd for t in priced),
        "volume_usd": sum(t.value_usd for t in priced),
        "unknown_cost_value_usd": unknown_value,
        "first_trade_ts": priced[0].order.ts if priced else None,
        "last_trade_ts": priced[-1].order.ts if priced else None,
        "per_asset": sorted(per_asset.values(), key=lambda r: -float(r["value_usd"])),
    }


__all__ = ["FilledOrder", "Lot", "TradeResult", "compute_stats", "replay"]


# ---------------------------------------------------------------------------
# Profit de trading journalier et transferts (ADR-019)

DAY_MS = 86_400_000
FIAT = {"USD", "EUR", "GBP", "CHF", "PLN", "RON", "HUF", "CZK", "SEK", "NOK", "DKK"}
USD_LIKE = {"USD", "USDC", "USDT", "DAI", "PYUSD", "USDE", "FDUSD", "RLUSD", "USD1", "TUSD", "USDP"}


@dataclass(frozen=True)
class DailyProfit:
    day: int  # debut du jour UTC, ms
    profit_usd: float
    cumulative_usd: float
    realized_usd: float  # PnL realise par les ventes du jour
    fees_usd: float
    book_value_usd: float  # valeur des quantites achetees par le trading
    flows_usd: float  # ventes encaissees - achats payes


def _day(ts: int) -> int:
    return ts // DAY_MS * DAY_MS


def _asof(series: Mapping[int, float] | None, day: int) -> float | None:
    """Derniere valeur connue a ce jour (report des jours sans donnee)."""
    if not series:
        return None
    if day in series:
        return series[day]
    past = [d for d in series if d <= day]
    return series[max(past)] if past else None


def daily_trading_profit(
    orders: list[FilledOrder],
    closes_usd: Mapping[str, Mapping[int, float]],
    fx_usd: Mapping[str, Mapping[int, float]],
    *,
    start_day: int,
    end_day: int,
    live_prices_usd: Mapping[str, float] | None = None,
) -> list[DailyProfit]:
    """Profit de trading jour par jour, hors transferts.

    Livre = quantites achetees par des ordres. Profit du jour = valeur du livre a la cloture -
    valeur de la veille + flux de trading du jour (frais inclus). La part d'une vente portant
    sur des unites sans achat connu (recompenses, transferts) est ignoree. Le dernier jour est
    valorise au prix courant s'il est fourni.
    """
    by_day: dict[int, list[FilledOrder]] = {}
    for o in sorted(orders, key=lambda x: (x.ts, x.id)):
        by_day.setdefault(_day(o.ts), []).append(o)
    qty: dict[str, float] = {}
    lots: dict[str, Lot] = {}
    last_trade_price: dict[str, float] = {}
    out: list[DailyProfit] = []
    prev_value = 0.0
    cumulative = 0.0
    # le calcul part toujours du premier ordre ; seule la sortie est tronquee a start_day
    first = min([_day(start_day), *by_day])
    last = _day(end_day)
    days = range(first, last + DAY_MS, DAY_MS)

    def rate(quote: str, day: int) -> float | None:
        if quote in USD_LIKE:
            return 1.0
        return _asof(fx_usd.get(quote), day)

    for day in days:
        flows = fees = realized = 0.0
        for o in by_day.get(day, []):
            r = rate(o.quote, day)
            if r is None or o.qty <= 0 or o.price <= 0:
                continue
            value = o.qty * o.price * r
            fee_in_base = o.fee_currency == o.base
            fee_usd = o.fee * o.price * r if fee_in_base else o.fee * r
            last_trade_price[o.base] = o.price * r
            lot = lots.setdefault(o.base, Lot())
            held = qty.get(o.base, 0.0)
            if o.side == "buy":
                received = o.qty - (o.fee if fee_in_base else 0.0)
                cost = value + (0.0 if fee_in_base else fee_usd)
                qty[o.base] = held + received
                lot.qty += received
                lot.cost_usd += cost
                flows -= cost
                fees += fee_usd
                continue
            removed = o.qty + (o.fee if fee_in_base else 0.0)
            matched = min(removed, held)
            if matched <= EPS:
                continue
            share = matched / removed
            proceeds = (value - (0.0 if fee_in_base else fee_usd)) * share
            avg = lot.avg_cost_usd or 0.0
            realized += proceeds - avg * matched
            lot.qty -= matched
            lot.cost_usd -= avg * matched
            qty[o.base] = held - matched
            flows += proceeds
            fees += fee_usd * share
        is_last = day == last
        value_now = 0.0
        for asset, q in qty.items():
            if q <= EPS:
                continue
            price: float | None = None
            if is_last and live_prices_usd and asset in live_prices_usd:
                price = live_prices_usd[asset]
            if price is None:
                price = _asof(closes_usd.get(asset), day)
            if price is None:
                price = last_trade_price.get(asset, 0.0)
            value_now += q * price
        profit = value_now - prev_value + flows
        cumulative += profit
        if day < _day(start_day):
            prev_value = value_now
            continue
        out.append(
            DailyProfit(
                day=day,
                profit_usd=profit,
                cumulative_usd=cumulative,
                realized_usd=realized,
                fees_usd=fees,
                book_value_usd=value_now,
                flows_usd=flows,
            )
        )
        prev_value = value_now
    return out


@dataclass(frozen=True)
class Transfer:
    id: str
    ts: int
    currency: str
    amount: float  # positif = recu sur Revolut X, negatif = envoye


def fiat_transfers(
    transactions: list[dict[str, Any]], fiat: set[str] | None = None
) -> list[Transfer]:
    """Transferts d'argent reel : `receive` et `send` completes en devises fiat."""
    fiats = fiat or FIAT
    out: list[Transfer] = []
    for t in transactions:
        if t.get("status") != "completed" or t.get("type") not in {"receive", "send"}:
            continue
        leg = t.get("destination") if t["type"] == "receive" else t.get("source")
        if not leg or str(leg.get("currency", "")).upper() not in fiats:
            continue
        try:
            amount = abs(float(leg["amount"]))
        except (KeyError, TypeError, ValueError):
            continue
        sign = 1.0 if t["type"] == "receive" else -1.0
        out.append(
            Transfer(
                id=str(t["id"]),
                ts=int(t.get("created_date") or 0),
                currency=str(leg["currency"]).upper(),
                amount=sign * amount,
            )
        )
    return sorted(out, key=lambda x: (x.ts, x.id))


def transfers_summary(
    transfers: list[Transfer],
    fx_usd: Mapping[str, Mapping[int, float]],
    current_rates: Mapping[str, float],
) -> dict[str, Any]:
    """Argent reel net par devise et en USD (taux du jour du transfert et taux courant)."""
    by_currency: dict[str, float] = {}
    deposits = withdrawals = net_usd = net_now = 0.0
    missing: set[str] = set()
    for t in transfers:
        by_currency[t.currency] = by_currency.get(t.currency, 0.0) + t.amount
        r = 1.0 if t.currency in USD_LIKE else _asof(fx_usd.get(t.currency), _day(t.ts))
        if r is None:
            r = current_rates.get(t.currency)
        if r is None:
            missing.add(t.currency)
            continue
        usd = t.amount * r
        net_usd += usd
        if usd > 0:
            deposits += usd
        else:
            withdrawals -= usd
    for cur, amount in by_currency.items():
        now = 1.0 if cur in USD_LIKE else current_rates.get(cur)
        if now is not None:
            net_now += amount * now
    return {
        "by_currency": by_currency,
        "net_usd": net_usd,
        "net_usd_now": net_now,
        "deposits_usd": deposits,
        "withdrawals_usd": withdrawals,
        "count": len(transfers),
        "missing_rates": sorted(missing),
    }


def staking_rewards(transactions: list[dict[str, Any]]) -> dict[str, float]:
    """Quantites recues en recompense de staking, par actif."""
    out: dict[str, float] = {}
    for t in transactions:
        if t.get("status") != "completed" or t.get("type") != "reward":
            continue
        leg = t.get("destination") or {}
        try:
            amount = float(leg["amount"])
        except (KeyError, TypeError, ValueError):
            continue
        cur = str(leg.get("currency", "")).upper()
        out[cur] = out.get(cur, 0.0) + amount
    return out
