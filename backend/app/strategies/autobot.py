# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Politique d'AutoCryptoBot (ADR-028) : fonction pure `(etat, poche, params) -> signaux`.

Aucun I/O ni appel LLM (regle 6) : l'IA arrive deja faite sous forme de scores stockes
(conviction de `agents/autobot_outlook.py`, sentiment de `asset_sentiment`).

- Score quantitatif : tendance journaliere (EMA 20/50, Donchian 55/20, regime EMA 100) et tendance
  horaire ; pour une opportunite speculative, part quantitative du score de potentiel (ADR-023).
- L'IA oriente et encourage : 40 % du score combine, poids augmente jusqu'a x1,5, part speculative
  de 20 a 40 % du budget, prises de profit retardees. Aucun veto IA.
- Regle 1 : une entree exige un signal quantitatif favorable ; le LLM ne fixe aucun montant.
- Profil courageux : tout le budget utilisable, 10 positions, 50 % par actif, petits ordres.
Idempotent : appliquer les signaux puis relancer la decision ne produit plus rien.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import BaseModel, Field

from app.strategies.spot_advisor import TrendSignals

SELL_ORDER = {"hard_stop": 0, "stop_loss": 1, "exit": 2, "take_profit": 3, "rebalance": 4}


class AutobotParams(BaseModel):
    """Parametres versionnes dans strategy_params (engine autobot)."""

    ai_weight: float = Field(0.4, description="Part de l'IA dans le score combine")
    conviction_boost: float = Field(0.5, description="Poids x (1 + boost x note IA positive)")
    sentiment_share: float = Field(0.3, description="Part du sentiment news dans la note IA")
    ai_stale_hours: float = Field(24.0, description="Age au-dela duquel une vue IA est neutre")
    hourly_weight: float = Field(0.25, description="Part de la tendance horaire (score quant)")
    entry_threshold: float = Field(0.15, description="Score combine minimal pour entrer")
    exit_threshold: float = Field(-0.2, description="Score combine sous lequel on sort")
    max_positions: int = Field(10, description="Positions au plus")
    max_asset_weight: float = Field(0.5, description="Poids maximal d'un actif dans la poche")
    spec_min: float = Field(0.2, description="Part speculative minimale (si candidats)")
    spec_max: float = Field(0.4, description="Part speculative maximale (conviction haute)")
    min_quant_opportunity: float = Field(35.0, description="Part quantitative minimale (0-100)")
    cash_reserve: float = Field(0.0, description="Reserve de cash (profil courageux : 0)")
    rebalance_band: float = Field(0.02, description="Ecart minimal, en part du budget, pour agir")
    take_profit_1: float = Field(0.08, description="Gain declenchant la premiere prise de profit")
    take_profit_2: float = Field(0.15, description="Gain declenchant la seconde prise de profit")
    take_profit_fraction: float = Field(1 / 3, description="Part de la position vendue")
    high_conviction: float = Field(75.0, description="Conviction retardant les prises de profit")
    tp_delay_factor: float = Field(1.5, description="Seuils de prise de profit x ce facteur")
    hard_stop: float = Field(-0.40, description="Stop dur sur prix de revient")
    stop_loss: float = Field(-0.25, description="Stop si la tendance est baissiere")
    min_order_usd: float = Field(5.0, description="Ordre minimal (le minimum de la paire prime)")
    taker_fee: float = Field(0.0009, description="Frais taker Revolut X")
    maker_fee: float = Field(0.0, description="Frais maker Revolut X")
    default_slippage: float = Field(0.0005, description="Slippage si le spread est inconnu")
    use_limit_orders: bool = Field(True, description="Ordres limite post-only par defaut")


@dataclass(frozen=True)
class AssetView:
    asset: str
    price_usd: float
    daily: TrendSignals | None
    hourly_trend: int | None = None  # +1 / -1 (EMA horaires), None si inconnu
    major: bool = True
    opportunity: bool = False
    filters_passed: bool = False
    quant_score: float | None = None  # part quantitative du potentiel (0-100), opportunites
    conviction: float | None = None  # 0-100, agent autobot_outlook
    conviction_age_h: float | None = None
    sentiment: float | None = None  # -1 a 1, asset_sentiment
    spread: float | None = None  # (ask - bid) / mid


@dataclass(frozen=True)
class Position:
    asset: str
    qty: float
    avg_cost_usd: float
    tp_done: int = 0


@dataclass(frozen=True)
class Pocket:
    cash_usd: float
    positions: dict[str, Position]


@dataclass(frozen=True)
class BotContext:
    buys_allowed: bool = True  # False : kill switch, pause, perte du jour
    use_ai: bool = True  # False : livre contrefactuel "sans IA"


@dataclass(frozen=True)
class AssetScore:
    asset: str
    quant: float | None
    ai: float | None
    combined: float | None
    eligible: bool
    reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BotSignal:
    action: str  # buy | sell
    asset: str
    amount_usd: float
    qty: float
    price_usd: float
    rule: str  # hard_stop | stop_loss | exit | take_profit | rebalance | entry
    reasons: list[str]
    est_fee_usd: float
    est_slippage_usd: float
    fraction_of_position: float | None = None
    inputs: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BotDecision:
    signals: list[BotSignal]
    scores: dict[str, AssetScore]
    targets: dict[str, float]  # poids cible dans la poche
    equity_usd: float
    spec_share: float


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _daily_score(t: TrendSignals | None) -> float | None:
    if t is None:
        return None
    comps = [c for c in (t.ema_trend, t.donchian, t.regime) if c is not None]
    return sum(comps) / len(comps) if comps else None


def score_asset(v: AssetView, p: AutobotParams, use_ai: bool) -> AssetScore:
    reasons: list[str] = []
    d = _daily_score(v.daily)
    h = float(v.hourly_trend) if v.hourly_trend is not None else None
    if v.opportunity:
        base = None if v.quant_score is None else _clip((v.quant_score - 50.0) / 50.0)
        if base is not None and d is not None:
            base = 0.5 * base + 0.5 * d
    else:
        base = d
    quant: float | None
    if base is None:
        quant = h * p.hourly_weight if h is not None and v.opportunity else None
    elif h is None:
        quant = base
    else:
        quant = (1 - p.hourly_weight) * base + p.hourly_weight * h

    ai: float | None = None
    if use_ai:
        fresh = (
            v.conviction is not None
            and v.conviction_age_h is not None
            and v.conviction_age_h <= p.ai_stale_hours
        )
        conv = _clip((v.conviction - 50.0) / 50.0) if fresh and v.conviction is not None else None
        if conv is not None and v.sentiment is not None:
            ai = (1 - p.sentiment_share) * conv + p.sentiment_share * _clip(v.sentiment)
        elif conv is not None:
            ai = conv
        elif v.sentiment is not None:
            ai = p.sentiment_share * _clip(v.sentiment)
    combined: float | None
    if quant is None:
        combined = None
    elif ai is None:
        combined = quant
    else:
        combined = (1 - p.ai_weight) * quant + p.ai_weight * ai

    # Regle 1 : un signal quantitatif favorable est exige pour entrer
    if v.opportunity:
        eligible = (
            v.filters_passed
            and v.quant_score is not None
            and v.quant_score >= p.min_quant_opportunity
            and quant is not None
            and quant > 0
        )
        if not v.filters_passed:
            reasons.append("filtres durs non passes")
        elif v.quant_score is None or v.quant_score < p.min_quant_opportunity:
            reasons.append(f"part quantitative sous {p.min_quant_opportunity:.0f}")
    else:
        favorable = (d is not None and d > 0) or v.hourly_trend == 1
        eligible = quant is not None and quant > 0 and favorable
        if not favorable:
            reasons.append("aucune tendance haussiere (journaliere ou horaire)")
    return AssetScore(v.asset, quant, ai, combined, eligible, reasons)


def _costs(amount: float, v: AssetView, p: AutobotParams) -> tuple[float, float]:
    fee_rate = p.maker_fee if p.use_limit_orders else p.taker_fee
    half_spread = (v.spread / 2) if v.spread is not None else p.default_slippage
    return amount * fee_rate, amount * max(half_spread, 0.0)


def _inputs(v: AssetView, s: AssetScore, target: float | None, p: AutobotParams) -> dict[str, Any]:
    return {
        "price_usd": v.price_usd,
        "quant": s.quant,
        "ai": s.ai,
        "combined": s.combined,
        "eligible": s.eligible,
        "target_weight": target,
        "daily": None
        if v.daily is None
        else {"ema": v.daily.ema_trend, "donchian": v.daily.donchian, "regime": v.daily.regime},
        "hourly_trend": v.hourly_trend,
        "conviction": v.conviction,
        "conviction_age_h": v.conviction_age_h,
        "sentiment": v.sentiment,
        "opportunity": v.opportunity,
        "quant_score": v.quant_score,
        "params": p.model_dump(),
    }


def decide(
    assets: dict[str, AssetView], pocket: Pocket, ctx: BotContext, p: AutobotParams
) -> BotDecision:
    scores = {a: score_asset(v, p, ctx.use_ai) for a, v in assets.items()}
    values = {
        a: pos.qty * assets[a].price_usd
        for a, pos in pocket.positions.items()
        if a in assets and pos.qty > 0
    }
    equity = pocket.cash_usd + sum(values.values())
    band = p.rebalance_band * equity

    # 1. candidats a l'entree, classes par score combine
    ranked = sorted(
        (
            s
            for s in scores.values()
            if s.eligible and s.combined is not None and s.combined >= p.entry_threshold
        ),
        key=lambda s: -(s.combined or 0.0),
    )[: p.max_positions]
    chosen = {s.asset for s in ranked}
    # positions conservees sans cible : entre le seuil de sortie et le seuil d'entree
    holds = {
        a
        for a in values
        if a not in chosen
        and scores[a].combined is not None
        and (scores[a].combined or 0.0) > p.exit_threshold
    }

    def raw(s: AssetScore) -> float:
        boost = 1.0 + p.conviction_boost * max(s.ai or 0.0, 0.0) if ctx.use_ai else 1.0
        return max(s.combined or 0.0, 0.0) * boost

    spec = [s for s in ranked if assets[s.asset].opportunity]
    majors = [s for s in ranked if not assets[s.asset].opportunity]
    if spec:
        mean_ai = sum(max(s.ai or 0.0, 0.0) for s in spec) / len(spec) if ctx.use_ai else 0.0
        spec_share = p.spec_min + (p.spec_max - p.spec_min) * mean_ai
    else:
        spec_share = 0.0
    shares = {"spec": spec_share, "majors": 1.0 - spec_share if majors else 0.0}
    investable = max(equity * (1 - p.cash_reserve) - sum(values[a] for a in holds), 0.0)
    targets: dict[str, float] = {}
    for group, items in (("majors", majors), ("spec", spec)):
        total_raw = sum(raw(s) for s in items)
        for s in items:
            w = shares[group] * raw(s) / total_raw if total_raw > 0 else 0.0
            share_of_equity = w * investable / equity if equity > 0 else 0.0
            targets[s.asset] = min(share_of_equity, p.max_asset_weight)
    for a in holds:
        targets[a] = values[a] / equity if equity > 0 else 0.0

    signals: list[BotSignal] = []
    cash = pocket.cash_usd

    # 2. ventes : une regle par actif, par priorite
    for a, pos in pocket.positions.items():
        if a not in assets or pos.qty <= 0:
            continue
        v, s = assets[a], scores[a]
        price = v.price_usd
        gain = price / pos.avg_cost_usd - 1.0 if pos.avg_cost_usd > 0 else 0.0
        value = values.get(a, 0.0)
        rule: str | None = None
        fraction = 1.0
        reasons: list[str] = []
        if gain <= p.hard_stop:
            rule, reasons = "hard_stop", [f"{gain * 100:.1f} % sous le prix de revient"]
        elif gain <= p.stop_loss and (s.quant is None or s.quant < 0):
            rule, reasons = "stop_loss", [f"{gain * 100:.1f} % et tendance baissiere"]
        elif s.combined is not None and s.combined <= p.exit_threshold:
            rule, reasons = "exit", [f"score combine {s.combined:+.2f}"]
        else:
            factor = (
                p.tp_delay_factor
                if ctx.use_ai
                and v.conviction is not None
                and v.conviction >= p.high_conviction
                and (v.conviction_age_h or 0.0) <= p.ai_stale_hours
                else 1.0
            )
            if pos.tp_done == 0 and gain >= p.take_profit_1 * factor:
                rule, fraction = "take_profit", p.take_profit_fraction
                reasons = [f"+{gain * 100:.1f} % : premiere prise de profit"]
            elif pos.tp_done == 1 and gain >= p.take_profit_2 * factor:
                rule, fraction = "take_profit", p.take_profit_fraction
                reasons = [f"+{gain * 100:.1f} % : seconde prise de profit"]
            else:
                target_value = targets.get(a, 0.0) * equity
                if value - target_value > band:
                    rule = "rebalance"
                    fraction = (value - target_value) / value
                    reasons = [f"poids cible {targets.get(a, 0.0) * 100:.1f} %"]
        if rule is None:
            continue
        qty = pos.qty * fraction
        amount = round(qty * price, 2)
        if rule in {"take_profit", "rebalance"} and amount < p.min_order_usd:
            continue
        fee, slip = _costs(amount, v, p)
        cash += amount - fee - slip
        signals.append(
            BotSignal(
                action="sell",
                asset=a,
                amount_usd=amount,
                qty=qty,
                price_usd=price,
                rule=rule,
                reasons=reasons,
                est_fee_usd=fee,
                est_slippage_usd=slip,
                fraction_of_position=fraction,
                inputs=_inputs(v, s, targets.get(a), p),
            )
        )

    # 3. achats : vers la cible, dans la limite du cash de la poche
    if ctx.buys_allowed:
        sold = {x.asset for x in signals}
        fee_rate = p.maker_fee if p.use_limit_orders else p.taker_fee
        for s in ranked:
            a = s.asset
            if a in sold:
                continue
            v = assets[a]
            want = targets.get(a, 0.0) * equity - values.get(a, 0.0)
            if want <= band:
                continue
            amount = round(min(want, cash / (1 + fee_rate)) - 0.005, 2)
            if amount < p.min_order_usd:
                continue
            fee, slip = _costs(amount, v, p)
            cash -= amount + fee
            signals.append(
                BotSignal(
                    action="buy",
                    asset=a,
                    amount_usd=amount,
                    qty=amount / v.price_usd,
                    price_usd=v.price_usd,
                    rule="entry" if a not in values else "rebalance",
                    reasons=[
                        f"score combine {s.combined:+.2f}, poids cible {targets[a] * 100:.1f} %"
                    ],
                    est_fee_usd=fee,
                    est_slippage_usd=slip,
                    inputs=_inputs(v, s, targets.get(a), p),
                )
            )
    signals.sort(key=lambda x: (x.action != "sell", SELL_ORDER.get(x.rule, 9)))
    return BotDecision(signals, scores, targets, equity, spec_share)


def apply_signals(
    pocket: Pocket, signals: list[BotSignal], prices: dict[str, float], p: AutobotParams
) -> Pocket:
    """Execution simulee au prix donne, frais et slippage inclus (mode ombre, backtest, tests)."""
    cash = pocket.cash_usd
    positions = dict(pocket.positions)
    for s in signals:
        price = prices.get(s.asset, s.price_usd)
        pos = positions.get(s.asset)
        if s.action == "sell":
            if pos is None or pos.qty <= 0:
                continue
            qty = min(s.qty, pos.qty)
            proceeds = qty * price
            cash += proceeds - s.est_fee_usd - s.est_slippage_usd
            remaining = pos.qty - qty
            if remaining <= pos.qty * 1e-9:
                positions.pop(s.asset, None)
            else:
                tp = pos.tp_done + 1 if s.rule == "take_profit" else pos.tp_done
                positions[s.asset] = replace(pos, qty=remaining, tp_done=tp)
        else:
            spend = s.amount_usd + s.est_fee_usd
            if spend > cash + 1e-9:
                continue
            qty = (s.amount_usd - s.est_slippage_usd) / price
            cash -= spend
            if pos is None:
                positions[s.asset] = Position(s.asset, qty, s.amount_usd / qty if qty else price)
            else:
                total_cost = pos.qty * pos.avg_cost_usd + s.amount_usd
                new_qty = pos.qty + qty
                positions[s.asset] = replace(pos, qty=new_qty, avg_cost_usd=total_cost / new_qty)
    return Pocket(cash_usd=cash, positions=positions)
