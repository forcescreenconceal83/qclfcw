# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Coupe-circuits et regles de l'etage 3 de l'arene, argent reel (ADR-041). Fonctions pures,
testees avant le code.

Toute modification de ces seuils passe par une entree dans docs/decisions.md, comme
risk/limits.py et risk/autobot_limits.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

# Plafond code en dur : ni l'API, ni les parametres, ni l'environnement ne le relevent.
ARENA_LIVE_MAX_BUDGET_EUR = 200.0


@dataclass(frozen=True)
class ArenaLiveLimits:
    max_agents: int = 3  # agents a l'etage 3 en meme temps ; budget / max_agents par agent
    promotion_interval_days: int = 7  # une promotion vers l'etage 3 par semaine au plus
    demotion_loss_fraction: float = 0.10  # retrogradation a 10 % de perte de l'allocation
    max_orders_per_day: int = 40  # anti-emballement, ordres envoyes seulement
    max_orders_same_pair_10min: int = 3
    max_consecutive_refusals: int = 3
    max_candle_age_min: float = 10.0  # bougies du store plus vieilles : passage saute
    max_forecast_age_min: float = 45.0  # prevision plus vieille : plus d'achat pour l'agent
    entry_max_delay_min: float = 10.0  # entree du rejeu plus vieille : occasion manquee
    limit_ttl_min: float = 15.0  # ordre limite non execute annule apres ce delai
    min_order_usd: float = 1.0
    max_budget_eur: float = ARENA_LIVE_MAX_BUDGET_EUR  # informatif : le plafond reste 200 EUR


@dataclass(frozen=True)
class LiveBreakerInput:
    sent_orders_today: int
    max_sent_same_pair_10min: int
    consecutive_refusals: int
    kill_switch: bool
    ledger_mismatch: bool
    cash_missing: bool
    candle_age_min: float | None


@dataclass(frozen=True)
class Breaker:
    kind: str
    action: str  # pause | no_buy | skip_cycle
    reason: str


def validate_budget(budget_eur: float) -> float:
    """Budget du run reel : strictement positif et jamais au-dessus de 200 EUR."""
    if not budget_eur > 0:
        raise ValueError("budget : montant strictement positif attendu")
    if budget_eur > ARENA_LIVE_MAX_BUDGET_EUR:
        raise ValueError(f"budget : {ARENA_LIVE_MAX_BUDGET_EUR:.0f} EUR au plus (ADR-041)")
    return budget_eur


def agent_allocation(budget_usd: float, limits: ArenaLiveLimits) -> float:
    return budget_usd / limits.max_agents


def check_breakers(s: LiveBreakerInput, limits: ArenaLiveLimits) -> list[Breaker]:
    out: list[Breaker] = []
    if s.kill_switch:
        out.append(Breaker("kill_switch", "no_buy", "kill switch global actif"))
    if s.sent_orders_today > limits.max_orders_per_day:
        out.append(
            Breaker(
                "runaway_day",
                "pause",
                f"{s.sent_orders_today} ordres envoyes aujourd'hui "
                f"(garde-fou {limits.max_orders_per_day})",
            )
        )
    if s.max_sent_same_pair_10min > limits.max_orders_same_pair_10min:
        out.append(
            Breaker(
                "runaway_pair",
                "pause",
                f"{s.max_sent_same_pair_10min} ordres envoyes sur une meme paire en 10 minutes",
            )
        )
    if s.consecutive_refusals >= limits.max_consecutive_refusals:
        out.append(
            Breaker("refusals", "pause", f"{s.consecutive_refusals} ordres refuses d'affilee")
        )
    if s.ledger_mismatch:
        out.append(Breaker("ledger", "pause", "livre de l'arene different du compte Revolut X"))
    if s.cash_missing:
        out.append(Breaker("cash", "pause", "cash de l'arene introuvable sur le compte"))
    if s.candle_age_min is None or s.candle_age_min > limits.max_candle_age_min:
        age = "absentes" if s.candle_age_min is None else f"vieilles de {s.candle_age_min:.0f} min"
        out.append(Breaker("stale_data", "skip_cycle", f"bougies de l'arene {age}"))
    return out


def demotion_reason(
    equity_usd: float,
    allocation_usd: float,
    replay_drawdown: float,
    max_drawdown: float,
    limits: ArenaLiveLimits,
) -> tuple[str, str] | None:
    """Retrogradation immediate : perte du livre reel ou drawdown du rejeu au-dela du juge."""
    if allocation_usd > 0 and equity_usd < allocation_usd * (1 - limits.demotion_loss_fraction):
        loss = 1 - equity_usd / allocation_usd
        return (
            "live_loss",
            f"perte reelle de {loss * 100:.1f} % de l'allocation "
            f"(seuil {limits.demotion_loss_fraction * 100:.0f} %)",
        )
    if -replay_drawdown > max_drawdown:
        return (
            "drawdown",
            f"drawdown du rejeu {replay_drawdown * 100:.1f} % au-dela de "
            f"{max_drawdown * 100:.0f} %",
        )
    return None


def can_promote(
    n_stage3: int, last_promotion_at: datetime | None, now: datetime, limits: ArenaLiveLimits
) -> tuple[bool, str]:
    if n_stage3 >= limits.max_agents:
        return False, f"{n_stage3} agents deja a l'etage 3 ({limits.max_agents} au plus)"
    interval = timedelta(days=limits.promotion_interval_days)
    if last_promotion_at is not None and now - last_promotion_at < interval:
        return False, (
            f"derniere promotion vers l'etage 3 il y a moins de "
            f"{limits.promotion_interval_days} jours"
        )
    return True, "place libre"
