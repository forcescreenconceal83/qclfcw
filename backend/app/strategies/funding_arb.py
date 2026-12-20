# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regles du funding arbitrage (long spot + short perp, delta neutre).

Fonctions pures : (etat de marche, portefeuille, params) -> signaux. Aucun I/O.
Utilisees a l'identique par le backtest et par l'adaptateur Hummingbot.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel, Field

HOURS_PER_YEAR = 365 * 24


class FundingArbParams(BaseModel):
    """Parametres versionnes dans strategy_params (engine=hummingbot)."""

    entry_threshold: float = Field(0.15, description="Funding annualise net minimal a l'entree")
    lookback_days: int = Field(7, description="Fenetre glissante pour la moyenne d'entree")
    exit_threshold: float = Field(0.05, description="Funding annualise net sous lequel on sort")
    exit_days: int = Field(3, description="Fenetre glissante pour la moyenne de sortie")
    liq_min: float = Field(0.25, description="Distance de liquidation minimale du short")
    max_pct_per_pair: float = Field(0.20, description="Part max du capital core par paire")
    max_pairs: int = Field(5, description="Nombre max de paires ouvertes")
    leverage: float = Field(1.0, description="Levier du short (1x = marge = notionnel)")
    maker_fee: float = Field(0.0002, description="Frais maker par leg")
    taker_fee: float = Field(0.00055, description="Frais taker par leg")
    slippage: float = Field(0.0005, description="Slippage par leg (fraction du prix)")
    use_taker: bool = Field(True, description="Entree/sortie au taker (conservateur)")
    min_hold_days: int = Field(30, description="Duree minimale supposee pour amortir les frais")
    maintenance_margin: float = Field(0.005, description="Marge de maintenance du perp")
    funding_interval_hours: float = Field(8.0, description="Intervalle de funding par defaut")


@dataclass(frozen=True)
class PairSnapshot:
    """Etat d'une paire a un instant t (funding et prix)."""

    pair: str
    funding_rates: tuple[float, ...]  # taux bruts, du plus ancien au plus recent
    funding_interval_hours: float
    spot_price: float
    perp_price: float


@dataclass(frozen=True)
class OpenPosition:
    pair: str
    entry_spot: float
    entry_perp: float
    qty: float  # quantite par leg
    opened_ts: int  # ms
    margin: float  # marge du short en USD


@dataclass(frozen=True)
class Portfolio:
    capital: float  # capital core total (cash + positions au cout)
    cash: float
    positions: dict[str, OpenPosition] = field(default_factory=dict)


@dataclass(frozen=True)
class Signal:
    action: str  # "enter" | "exit"
    pair: str
    reason: str
    metrics: dict[str, float] = field(default_factory=dict)
    notional: float = 0.0  # notionnel par leg pour une entree


def annualize(rate: float, interval_hours: float) -> float:
    return rate * (HOURS_PER_YEAR / interval_hours)


def round_trip_cost(params: FundingArbParams) -> float:
    """Cout aller-retour total en fraction du notionnel d'un leg (2 legs, entree + sortie)."""
    fee = params.taker_fee if params.use_taker else params.maker_fee
    return 4 * (fee + params.slippage)


def fee_drag_annualized(params: FundingArbParams) -> float:
    """Amortissement annualise du cout aller-retour sur la duree minimale de detention."""
    return round_trip_cost(params) * (365.0 / params.min_hold_days)


def window_size(days: float, interval_hours: float) -> int:
    return max(1, round(days * 24 / interval_hours))


def mean_annualized(rates: tuple[float, ...], interval_hours: float, days: float) -> float | None:
    """Moyenne annualisee des `days` derniers jours de funding. None si historique insuffisant."""
    n = window_size(days, interval_hours)
    if len(rates) < n:
        return None
    window = rates[-n:]
    return annualize(sum(window) / n, interval_hours)


def net_annualized(snap: PairSnapshot, params: FundingArbParams, days: float) -> float | None:
    gross = mean_annualized(snap.funding_rates, snap.funding_interval_hours, days)
    if gross is None:
        return None
    return gross - fee_drag_annualized(params)


def liquidation_price(entry_perp: float, leverage: float, maintenance_margin: float) -> float:
    """Prix de liquidation approximatif d'un short isole a levier donne."""
    return entry_perp * (1.0 + 1.0 / leverage - maintenance_margin)


def liquidation_distance(pos: OpenPosition, mark_price: float, params: FundingArbParams) -> float:
    liq = liquidation_price(pos.entry_perp, params.leverage, params.maintenance_margin)
    return (liq - mark_price) / mark_price


def position_allocation(capital: float, params: FundingArbParams) -> float:
    """Capital immobilise par paire : spot + marge du short."""
    return capital * params.max_pct_per_pair


def notional_per_leg(capital: float, params: FundingArbParams) -> float:
    """Notionnel par leg : l'allocation couvre le spot et la marge (notionnel / levier)."""
    alloc = position_allocation(capital, params)
    return alloc / (1.0 + 1.0 / params.leverage)


def exit_signals(
    snapshots: dict[str, PairSnapshot], portfolio: Portfolio, params: FundingArbParams
) -> list[Signal]:
    signals: list[Signal] = []
    for pair, pos in portfolio.positions.items():
        snap = snapshots.get(pair)
        if snap is None:
            signals.append(Signal("exit", pair, "no_data"))
            continue
        dist = liquidation_distance(pos, snap.perp_price, params)
        if dist < params.liq_min:
            signals.append(
                Signal(
                    "exit", pair, "liq_distance", {"liq_distance": dist, "liq_min": params.liq_min}
                )
            )
            continue
        net = net_annualized(snap, params, params.exit_days)
        if net is not None and net < params.exit_threshold:
            signals.append(
                Signal(
                    "exit",
                    pair,
                    "funding_low",
                    {"net_annualized_exit": net, "exit_threshold": params.exit_threshold},
                )
            )
    return signals


def entry_signals(
    snapshots: dict[str, PairSnapshot],
    portfolio: Portfolio,
    params: FundingArbParams,
    exiting: frozenset[str] = frozenset(),
) -> list[Signal]:
    open_after_exits = {p for p in portfolio.positions if p not in exiting}
    slots = params.max_pairs - len(open_after_exits)
    if slots <= 0:
        return []
    alloc = position_allocation(portfolio.capital, params)
    candidates: list[tuple[float, PairSnapshot]] = []
    for pair, snap in snapshots.items():
        if pair in open_after_exits or pair in exiting:
            continue
        net = net_annualized(snap, params, params.lookback_days)
        if net is None or net <= params.entry_threshold:
            continue
        # Anti-churn : on n'entre pas sur une paire que la regle de sortie fermerait aussitot
        net_short = net_annualized(snap, params, params.exit_days)
        if net_short is not None and net_short < params.exit_threshold:
            continue
        candidates.append((net, snap))
    candidates.sort(key=lambda c: c[0], reverse=True)
    signals: list[Signal] = []
    cash = portfolio.cash
    for net, snap in candidates[:slots]:
        if cash < alloc:
            break
        cash -= alloc
        signals.append(
            Signal(
                "enter",
                snap.pair,
                "funding_high",
                {
                    "net_annualized": net,
                    "entry_threshold": params.entry_threshold,
                    "gross_annualized": mean_annualized(
                        snap.funding_rates, snap.funding_interval_hours, params.lookback_days
                    )
                    or 0.0,
                    "fee_drag": fee_drag_annualized(params),
                },
                notional=notional_per_leg(portfolio.capital, params),
            )
        )
    return signals


def evaluate(
    snapshots: dict[str, PairSnapshot], portfolio: Portfolio, params: FundingArbParams
) -> list[Signal]:
    """Point d'entree unique : sorties d'abord, puis entrees sur les slots liberes."""
    exits = exit_signals(snapshots, portfolio, params)
    exiting = frozenset(s.pair for s in exits)
    entries = entry_signals(snapshots, portfolio, params, exiting)
    return exits + entries
