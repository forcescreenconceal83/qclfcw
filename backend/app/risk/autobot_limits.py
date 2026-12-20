# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Coupe-circuits d'AutoCryptoBot (ADR-028). Fonctions pures, testees avant le code.

Profil courageux decide par le proprietaire : pertes larges tolerees, aucune liquidation
automatique de la poche. Les garde-fous techniques (emballement, ecart de livre, donnees
perimees, cash introuvable) restent stricts. Toute modification des seuils passe par une entree
dans docs/decisions.md, comme risk/limits.py.
"""

from __future__ import annotations

from dataclasses import dataclass

# Plafond code en dur : ni l'API, ni les parametres, ni l'environnement ne le relevent.
AUTOBOT_MAX_BUDGET_EUR = 200.0


@dataclass(frozen=True)
class AutobotLimits:
    pause_equity_fraction: float = 0.50  # pause des achats si equity <= 50 % du budget
    daily_loss_fraction: float = 0.25  # plus d'achat du jour au-dela de 25 % de perte
    max_orders_per_day: int = 80  # anti-emballement (bug de boucle)
    max_orders_same_asset_10min: int = 3
    max_consecutive_refusals: int = 3
    max_daily_candle_age_h: float = 36.0
    max_hourly_candle_age_h: float = 2.0
    max_budget_eur: float = AUTOBOT_MAX_BUDGET_EUR  # informatif : le plafond reste 200 EUR


@dataclass(frozen=True)
class BreakerInput:
    budget_usd: float
    equity_usd: float
    day_start_equity_usd: float
    orders_today: int
    max_orders_same_asset_10min: int
    consecutive_refusals: int
    kill_switch: bool
    ledger_mismatch: bool
    cash_missing: bool
    daily_candle_age_h: float | None
    hourly_candle_age_h: float | None


@dataclass(frozen=True)
class Breaker:
    kind: str
    action: str  # pause | no_buy_today | no_buy | skip_cycle
    reason: str


def validate_budget(budget_eur: float, limits: AutobotLimits | None = None) -> float:
    """Budget d'un run : strictement positif et jamais au-dessus de 200 EUR."""
    if not budget_eur > 0:
        raise ValueError("budget : montant strictement positif attendu")
    if budget_eur > AUTOBOT_MAX_BUDGET_EUR:
        raise ValueError(f"budget : {AUTOBOT_MAX_BUDGET_EUR:.0f} EUR au plus (ADR-028)")
    return budget_eur


def check_breakers(s: BreakerInput, limits: AutobotLimits) -> list[Breaker]:
    out: list[Breaker] = []
    if s.budget_usd > 0 and s.equity_usd <= s.budget_usd * limits.pause_equity_fraction:
        out.append(
            Breaker(
                "equity_floor",
                "pause",
                f"equity de la poche {s.equity_usd:.2f} $ sous "
                f"{limits.pause_equity_fraction * 100:.0f} % du budget : pause des achats, "
                "reprise par le proprietaire",
            )
        )
    elif (
        s.day_start_equity_usd > 0
        and s.budget_usd > 0
        and s.day_start_equity_usd - s.equity_usd > s.budget_usd * limits.daily_loss_fraction
    ):
        out.append(
            Breaker(
                "daily_loss",
                "no_buy_today",
                f"perte du jour {s.day_start_equity_usd - s.equity_usd:.2f} $ au-dela de "
                f"{limits.daily_loss_fraction * 100:.0f} % du budget : plus d'achat aujourd'hui",
            )
        )
    if s.kill_switch:
        out.append(Breaker("kill_switch", "no_buy", "kill switch global actif"))
    if s.orders_today > limits.max_orders_per_day:
        out.append(
            Breaker(
                "runaway_day",
                "pause",
                f"{s.orders_today} ordres aujourd'hui (garde-fou {limits.max_orders_per_day})",
            )
        )
    if s.max_orders_same_asset_10min > limits.max_orders_same_asset_10min:
        out.append(
            Breaker(
                "runaway_asset",
                "pause",
                f"{s.max_orders_same_asset_10min} ordres sur un meme actif en 10 minutes",
            )
        )
    if s.consecutive_refusals >= limits.max_consecutive_refusals:
        out.append(
            Breaker("refusals", "pause", f"{s.consecutive_refusals} ordres refuses d'affilee")
        )
    if s.ledger_mismatch:
        out.append(Breaker("ledger", "pause", "livre de la poche different des ordres Revolut X"))
    if s.cash_missing:
        out.append(Breaker("cash", "pause", "cash de la poche introuvable sur le compte"))
    stale = []
    if s.daily_candle_age_h is None or s.daily_candle_age_h > limits.max_daily_candle_age_h:
        stale.append("bougie journaliere")
    if s.hourly_candle_age_h is None or s.hourly_candle_age_h > limits.max_hourly_candle_age_h:
        stale.append("bougie horaire")
    if stale:
        out.append(Breaker("stale_data", "skip_cycle", f"donnees perimees ({', '.join(stale)})"))
    return out
