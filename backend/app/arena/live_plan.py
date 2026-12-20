# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regle de l'etage 3 de l'arene (ADR-041) : du rejeu de l'agent aux ordres reels.

Fonction pure, sans I/O ni LLM. A chaque passage, l'agent est rejoue par le simulateur sur la
periode de son livre reel, comme a l'etage 2 ; on compare les paires qu'il tient dans le rejeu
(avec l'instant de decision de l'entree) aux positions reelles :
- une position reelle que le rejeu ne tient plus, ou qu'il tient depuis une autre entree, est
  vendue en entier, au marche (sortie, stop, prise de profit, duree maximale) ;
- une entree du rejeu absente en reel est achetee si elle date de `entry_max_delay_ms` au plus
  (sinon l'occasion est manquee : on ne court pas apres le prix), pour `position_size` x equity
  du livre, bornee par son cash ; ordre limite si le genome est en limite, au marche sinon.
Une paire avec un ordre deja ouvert attend son execution. Ventes d'abord.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class LivePosition:
    pair: str
    qty: float
    avg_cost_usd: float
    entry_ts: int  # instant de decision de l'entree du rejeu qui a ouvert la position


@dataclass(frozen=True)
class PlanInput:
    replay_entries: Mapping[str, int]  # paire tenue par le rejeu -> instant de decision
    positions: Mapping[str, LivePosition]
    busy: frozenset[str]  # paires avec un ordre reel ouvert
    prices: Mapping[str, float]  # prix USD par paire
    equity_usd: float
    cash_usd: float
    position_size: float
    order_type: str  # limit | market (genome)
    now_ms: int
    entries_allowed: bool
    entry_max_delay_ms: int
    min_amount_usd: float = 1.0


@dataclass(frozen=True)
class LiveSignal:
    action: str  # buy | sell
    pair: str
    asset: str
    qty: float
    price_usd: float
    amount_usd: float
    order_type: str
    rule: str  # entry | exit | demotion | stop
    decision_ts: int
    reasons: list[str] = field(default_factory=list)


def asset_of(pair: str) -> str:
    return pair.split("/")[0]


def _sell(p: LivePosition, price: float, rule: str, reason: str) -> LiveSignal:
    return LiveSignal(
        action="sell",
        pair=p.pair,
        asset=asset_of(p.pair),
        qty=p.qty,
        price_usd=price,
        amount_usd=p.qty * price,
        order_type="market",
        rule=rule,
        decision_ts=p.entry_ts,
        reasons=[reason],
    )


def plan_actions(inp: PlanInput) -> list[LiveSignal]:
    out: list[LiveSignal] = []
    for pair, pos in sorted(inp.positions.items()):
        if pair in inp.busy:
            continue
        entry = inp.replay_entries.get(pair)
        if entry is not None and entry == pos.entry_ts:
            continue
        price = inp.prices.get(pair) or pos.avg_cost_usd
        why = "le rejeu est sorti" if entry is None else "le rejeu a change de position"
        out.append(_sell(pos, price, "exit", why))
    if not inp.entries_allowed:
        return out
    cash = inp.cash_usd
    for pair, entry in sorted(inp.replay_entries.items()):
        if pair in inp.positions or pair in inp.busy:
            continue
        if inp.now_ms - entry > inp.entry_max_delay_ms:
            continue
        px = inp.prices.get(pair)
        if not px or px <= 0:
            continue
        amount = min(inp.position_size * inp.equity_usd, cash)
        if amount < inp.min_amount_usd:
            continue
        cash -= amount
        out.append(
            LiveSignal(
                action="buy",
                pair=pair,
                asset=asset_of(pair),
                qty=amount / px,
                price_usd=px,
                amount_usd=amount,
                order_type=inp.order_type,
                rule="entry",
                decision_ts=entry,
                reasons=[f"entree du rejeu il y a {(inp.now_ms - entry) // 60_000} min"],
            )
        )
    return out


def liquidation(
    positions: Mapping[str, LivePosition], prices: Mapping[str, float], rule: str
) -> list[LiveSignal]:
    """Tout vendre au marche (retrogradation, arret)."""
    return [
        _sell(p, prices.get(pair) or p.avg_cost_usd, rule, f"liquidation ({rule})")
        for pair, p in sorted(positions.items())
    ]
