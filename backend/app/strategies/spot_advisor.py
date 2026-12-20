# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Conseiller spot (page Revolut X) : regles pures (etat du marche, wallet, params) -> conseils.

Aucun I/O, aucun LLM (regles 1 et 6). Reprend les strategies de la plateforme en journalier :
- TrendEmaCross : EMA rapide au-dessus de l'EMA lente ;
- TrendDonchian : etat de canal (cassure du plus haut, sortie sous le plus bas) ;
- filtre de regime des deux strategies (cloture au-dessus d'une EMA longue) ;
- NewsSentiment : score de l'agent de veille (ajuste le score, veto d'achat si tres negatif) ;
- core funding arb : funding annualise tres eleve = longs surcharges, veto d'achat ;
- satellite : candidat approuve par un humain, petite taille ;
- risk : kill switch (aucun achat), stops, plafond de concentration, reserve de cash.

Les regles sont idempotentes : appliquer les conseils puis reevaluer ne produit plus de conseil.
Voir ADR-018.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from app.strategies.indicators import donchian_state, ema, rate_of_change, realized_vol, rsi


class SpotAdvisorParams(BaseModel):
    """Parametres versionnes dans strategy_params (engine=revolutx)."""

    universe_size: int = Field(15, description="Actifs evalues en plus du wallet (volume 24 h)")
    ema_fast: int = Field(20, description="EMA rapide (jours)")
    ema_slow: int = Field(50, description="EMA lente (jours)")
    regime_len: int = Field(100, description="EMA de regime (jours)")
    donchian_entry: int = Field(55, description="Canal de cassure haussiere (jours)")
    donchian_exit: int = Field(20, description="Canal de sortie (jours)")
    sentiment_weight: float = Field(0.25, description="Poids du sentiment de veille dans le score")
    sentiment_veto: float = Field(-0.4, description="Sentiment sous lequel on n'achete pas")
    sentiment_mode: str = Field(
        "risk_only",
        description="risk_only : le sentiment ne peut que baisser le score (non backteste, "
        "ADR-022) ; both : ajuste dans les deux sens",
    )
    funding_crowded: float = Field(0.30, description="Funding annualise 7 j bloquant l'achat")
    buy_full: float = Field(0.9, description="Score donnant le poids maximal")
    buy_half: float = Field(0.3, description="Score donnant la moitie du poids maximal")
    reduce_below: float = Field(-0.3, description="Score sous lequel on plafonne defensivement")
    exit_below: float = Field(-0.6, description="Score sous lequel on sort totalement")
    max_weight: float = Field(0.35, description="Poids maximal d'une majeure backtestee")
    alt_max_weight: float = Field(0.10, description="Poids maximal hors des majeures backtestees")
    min_volume_usd: float = Field(100_000.0, description="Volume 24 h minimal pour acheter")
    defensive_fraction: float = Field(0.25, description="Plafond defensif = fraction du poids max")
    satellite_weight: float = Field(0.02, description="Poids d'un candidat satellite approuve")
    opportunity_weight: float = Field(0.02, description="Poids d'une opportunite speculative")
    satellite_max_tokens: int = Field(5, description="Nombre max de tokens satellite")
    min_cash_pct: float = Field(0.10, description="Reserve de cash minimale")
    rebalance_band: float = Field(0.03, description="Ecart de poids minimal pour agir")
    min_order_usd: float = Field(10.0, description="Montant minimal d'un conseil")
    stop_loss: float = Field(-0.25, description="Stop sur prix de revient si score negatif")
    hard_stop: float = Field(-0.40, description="Stop dur sur prix de revient")
    taker_fee: float = Field(0.0009, description="Frais taker Revolut X")
    maker_fee: float = Field(0.0, description="Frais maker Revolut X")
    default_slippage: float = Field(0.0005, description="Slippage si le spread est inconnu")
    # Signaux optionnels (recherche), tous desactives par defaut : comportement ADR-018 inchange
    momentum_filter: bool = Field(
        False, description="Achat de tendance seulement si le momentum est dans la moitie haute"
    )
    momentum_days: int = Field(90, description="Fenetre du momentum transversal (jours)")
    rsi_veto: bool = Field(False, description="Veto d'achat si le RSI journalier est trop haut")
    rsi_len: int = Field(14, description="Periode du RSI (jours, lissage de Wilder)")
    rsi_max: float = Field(80.0, description="RSI au-dessus duquel on n'achete pas")
    btc_regime_filter: bool = Field(
        False, description="Pas d'achat de tendance hors BTC quand BTC est sous son EMA de regime"
    )
    vol_target: bool = Field(
        False, description="Cible de tendance multipliee par min(1, vol cible / vol realisee)"
    )
    target_vol: float = Field(0.60, description="Volatilite annualisee cible")
    vol_window: int = Field(60, description="Fenetre de la volatilite realisee (jours)")
    fear_greed_filter: bool = Field(
        False, description="Veto d'achat quand le Fear & Greed Index est en avidite extreme"
    )
    fear_greed_max: int = Field(80, description="Fear & Greed a partir duquel on n'achete pas")


@dataclass(frozen=True)
class Candle:
    ts: int  # debut de bougie, ms
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class TrendSignals:
    """Signaux de tendance a la derniere bougie cloturee. None = historique insuffisant."""

    ema_trend: int | None
    donchian: int | None
    regime: int | None
    close: float
    history_days: int
    ema_fast: float | None = None
    ema_slow: float | None = None
    regime_ema: float | None = None
    donchian_high: float | None = None
    donchian_low: float | None = None
    momentum: float | None = None  # rendement sur momentum_days jours
    rsi: float | None = None  # RSI(rsi_len) de Wilder sur les clotures
    realized_vol: float | None = None  # volatilite annualisee sur vol_window jours


@dataclass(frozen=True)
class AssetState:
    asset: str
    price_usd: float
    trend: TrendSignals | None
    tradable: bool = True
    spread: float | None = None  # (ask - bid) / mid
    sentiment: float | None = None
    funding_annualized: float | None = None
    satellite_approved: bool = False
    major: bool = True  # dans l'univers backteste (20 majeures)
    opportunity: bool = False  # selectionne par strategies/opportunities.py (ADR-023)
    opportunity_score: float | None = None  # score de potentiel 0-100
    volume_24h_usd: float | None = None


@dataclass(frozen=True)
class Holding:
    asset: str
    qty: float
    available_qty: float
    cost_basis_usd: float | None  # prix de revient moyen par unite, None si inconnu
    known_qty: float  # quantite couverte par le prix de revient


@dataclass(frozen=True)
class Wallet:
    holdings: dict[str, Holding]
    cash_usd: float  # cash disponible (fiat + stablecoins) en USD
    cash_total_usd: float  # cash total, reserve comprise


@dataclass(frozen=True)
class AdvisorContext:
    entries_allowed: bool = True  # False si kill switch actif
    btc_regime: int | None = None  # regime de BTC (+1 / -1) a la derniere cloture, None si inconnu
    fear_greed: int | None = None  # Fear & Greed Index connu a la derniere cloture (0 a 100)


@dataclass(frozen=True)
class AssetAssessment:
    asset: str
    price_usd: float
    value_usd: float
    current_weight: float
    score: float | None
    stance: str  # strong_buy | buy | hold | reduce | exit | unknown | satellite | opportunity
    target_weight: float | None  # None = conserver sans cible
    target_source: str | None  # trend | satellite
    unrealized_return: float | None
    weight_cap: float = 0.35
    trend_score: float | None = None  # score avant sentiment : sert a l'ordre de priorite
    components: dict[str, float] = field(default_factory=dict)
    vetoes: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    # bloquent seulement les achats de tendance (pas les ventes ni le satellite)
    buy_blocks: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Recommendation:
    action: str  # buy | sell
    asset: str
    amount_usd: float
    qty: float
    price_usd: float
    rule: str  # hard_stop | stop_loss | trend_exit | trend_reduce | concentration | trend_buy
    # | satellite_buy | opportunity_buy
    score: float | None
    stance: str
    headline: str
    reasons: list[str]
    est_fee_usd: float
    est_slippage_usd: float
    fraction_of_holding: float | None = None
    inputs: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Advice:
    recommendations: list[Recommendation]
    assessments: dict[str, AssetAssessment]
    summary: dict[str, Any]


SELL_PRIORITY = {"hard_stop": 0, "stop_loss": 1, "trend_exit": 2, "trend_reduce": 3}


# ---------------------------------------------------------------------------
# Signaux


def trend_signals_series(
    candles: Sequence[Candle], params: SpotAdvisorParams
) -> list[TrendSignals]:
    """Signaux a chaque bougie, calcules uniquement avec les bougies precedentes ou courante."""
    closes = [c.close for c in candles]
    highs = [c.high for c in candles]
    lows = [c.low for c in candles]
    fast = ema(closes, params.ema_fast)
    slow = ema(closes, params.ema_slow)
    regime = ema(closes, params.regime_len)
    don = donchian_state(highs, lows, closes, params.donchian_entry, params.donchian_exit)
    mom = rate_of_change(closes, params.momentum_days)
    rsi_series = rsi(closes, params.rsi_len)
    vol = realized_vol(closes, params.vol_window)
    out: list[TrendSignals] = []
    for i, close in enumerate(closes):
        f, s, r = fast[i], slow[i], regime[i]
        dh = max(highs[i - params.donchian_entry : i]) if i >= params.donchian_entry else None
        dl = min(lows[i - params.donchian_exit : i]) if i >= params.donchian_exit else None
        out.append(
            TrendSignals(
                ema_trend=None if f is None or s is None else (1 if f > s else -1),
                donchian=don[i],
                regime=None if r is None else (1 if close > r else -1),
                close=close,
                history_days=i + 1,
                ema_fast=f,
                ema_slow=s,
                regime_ema=r,
                donchian_high=dh,
                donchian_low=dl,
                momentum=mom[i],
                rsi=rsi_series[i],
                realized_vol=vol[i],
            )
        )
    return out


def trend_signals(candles: Sequence[Candle], params: SpotAdvisorParams) -> TrendSignals | None:
    if not candles:
        return None
    return trend_signals_series(candles, params)[-1]


# ---------------------------------------------------------------------------
# Evaluation


def _pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f} %".replace(".", ",")


def _num(x: float) -> str:
    if abs(x) >= 100:
        return f"{x:,.0f}".replace(",", " ")
    if abs(x) >= 1:
        return f"{x:.2f}".replace(".", ",")
    return f"{x:.6g}".replace(".", ",")


def _usd(x: float) -> str:
    return f"{x:,.2f} $".replace(",", " ").replace(".", ",")


def _trend_reasons(t: TrendSignals, params: SpotAdvisorParams) -> list[str]:
    reasons: list[str] = []
    if t.ema_trend is not None and t.ema_fast is not None and t.ema_slow is not None:
        word = "haussiere" if t.ema_trend > 0 else "baissiere"
        cmp = ">" if t.ema_trend > 0 else "<"
        reasons.append(
            f"Tendance EMA {params.ema_fast}/{params.ema_slow} {word} "
            f"(EMA {params.ema_fast} {_num(t.ema_fast)} {cmp} EMA {params.ema_slow} "
            f"{_num(t.ema_slow)})"
        )
    if t.donchian is not None:
        if t.donchian > 0:
            reasons.append(
                f"Canal de Donchian : cassure haussiere du plus haut {params.donchian_entry} j"
            )
        elif t.donchian < 0:
            reasons.append(
                f"Canal de Donchian : cloture passee sous le plus bas {params.donchian_exit} j"
            )
        else:
            reasons.append("Canal de Donchian : aucune cassure recente")
    if t.regime is not None and t.regime_ema is not None:
        side = "au-dessus" if t.regime > 0 else "en dessous"
        reasons.append(
            f"Regime : prix {_num(t.close)} {side} de l'EMA {params.regime_len} "
            f"({_num(t.regime_ema)})"
        )
    return reasons


def assess(
    st: AssetState,
    holding: Holding | None,
    total_value: float,
    params: SpotAdvisorParams,
    ctx: AdvisorContext,
    *,
    momentum_ok: bool | None = None,
) -> AssetAssessment:
    """`momentum_ok` : resultat du classement transversal calcule par `recommend` (None si le
    filtre de momentum est inactif)."""
    components: dict[str, float] = {}
    reasons: list[str] = []
    vetoes: list[str] = []
    buy_blocks: list[str] = []
    t = st.trend
    score: float | None = None
    trend_score: float | None = None
    if t is not None:
        reasons.extend(_trend_reasons(t, params))
        if t.ema_trend is not None and t.donchian is not None and t.regime is not None:
            components = {
                "ema_trend": float(t.ema_trend),
                "donchian": float(t.donchian),
                "regime": float(t.regime),
            }
            score = (t.ema_trend + t.donchian + t.regime) / 3.0
            trend_score = score
        else:
            reasons.append(
                f"Historique insuffisant ({t.history_days} j) pour les 3 signaux de tendance"
            )
    else:
        reasons.append("Pas de bougies disponibles pour cet actif")
    if score is not None and st.sentiment is not None:
        components["sentiment"] = st.sentiment
        effect = st.sentiment if params.sentiment_mode == "both" else min(0.0, st.sentiment)
        score = max(-1.0, min(1.0, score + params.sentiment_weight * effect))
        note = "" if effect == st.sentiment else " (affiche, sans effet : entree prudente)"
        reasons.append(f"Sentiment des news : {st.sentiment:+.2f}{note}".replace(".", ","))
    if st.funding_annualized is not None:
        reasons.append(f"Funding perp Bybit 7 j : {_pct(st.funding_annualized)} annualise")

    cap = params.max_weight if st.major else params.alt_max_weight
    if not st.major:
        reasons.append(
            f"Hors des majeures du backtest : poids plafonne a {_pct(params.alt_max_weight, 0)}"
        )
    stance = "unknown"
    target: float | None = None
    source: str | None = None
    if score is not None:
        if score >= params.buy_full:
            stance, target = "strong_buy", cap
        elif score >= params.buy_half:
            stance, target = "buy", cap / 2
        elif score > params.reduce_below:
            stance, target = "hold", None
        elif score > params.exit_below:
            stance, target = "reduce", cap * params.defensive_fraction
        else:
            stance, target = "exit", 0.0
        if target is not None:
            source = "trend"
        if params.vol_target and stance in {"strong_buy", "buy"} and target is not None:
            # seules les cibles d'achat sont reduites : plafonds et sorties inchanges
            vol = t.realized_vol if t is not None else None
            if vol is not None and vol > 0:
                scale = min(1.0, params.target_vol / vol)
                if scale < 1.0:
                    target *= scale
                    reasons.append(
                        f"Volatilite realisee {params.vol_window} j {_pct(vol, 0)} > cible "
                        f"{_pct(params.target_vol, 0)} : cible ramenee a {_pct(target)}"
                    )
    if st.satellite_approved:
        reasons.append("Candidat satellite approuve par un humain (filtres durs passes)")
        trend_ok = score is None or score > params.reduce_below
        if trend_ok and (target is None or target < params.satellite_weight):
            target, source = params.satellite_weight, "satellite"
            if score is None:
                stance = "satellite"
    # opportunite speculative (ADR-023) : 2 % du wallet, jamais le plafond de tendance
    if st.opportunity and score is not None and score > params.reduce_below:
        target, source, stance = params.opportunity_weight, "opportunity", "opportunity"
        potential = "?" if st.opportunity_score is None else f"{st.opportunity_score:.0f}"
        reasons.append(
            f"Opportunite speculative : potentiel {potential}/100 (non backteste, ADR-023)"
        )

    if not ctx.entries_allowed:
        vetoes.append("Kill switch actif : aucun achat")
    if not st.tradable:
        vetoes.append("Aucune paire tradable sur Revolut X")
    if st.volume_24h_usd is not None and st.volume_24h_usd < params.min_volume_usd:
        vetoes.append(
            f"Volume 24 h Revolut X trop faible ({_usd(st.volume_24h_usd)} < "
            f"{_usd(params.min_volume_usd)})"
        )
    if st.sentiment is not None and st.sentiment <= params.sentiment_veto:
        vetoes.append(f"Sentiment tres negatif ({st.sentiment:+.2f})".replace(".", ","))
    if st.funding_annualized is not None and st.funding_annualized >= params.funding_crowded:
        vetoes.append(
            f"Funding a {_pct(st.funding_annualized)} annualise : positions longues surchargees"
        )
    if params.rsi_veto and t is not None and t.rsi is not None and t.rsi > params.rsi_max:
        vetoes.append(
            f"RSI {params.rsi_len} j a {t.rsi:.0f} > {params.rsi_max:.0f} : actif surachete"
        )
    if (
        params.fear_greed_filter
        and ctx.fear_greed is not None
        and ctx.fear_greed >= params.fear_greed_max
    ):
        vetoes.append(
            f"Fear & Greed Index a {ctx.fear_greed} (>= {params.fear_greed_max}) : "
            "avidite extreme du marche"
        )
    if momentum_ok is False:
        buy_blocks.append(f"Momentum {params.momentum_days} j hors de la moitie haute de l'univers")
    if (
        params.btc_regime_filter
        and st.asset != "BTC"
        and ctx.btc_regime is not None
        and ctx.btc_regime < 0
    ):
        buy_blocks.append("BTC sous son EMA de regime : pas d'achat de tendance hors BTC")

    value = holding.qty * st.price_usd if holding else 0.0
    ret: float | None = None
    if holding and holding.cost_basis_usd and holding.known_qty > 0 and st.price_usd > 0:
        ret = st.price_usd / holding.cost_basis_usd - 1.0
    return AssetAssessment(
        asset=st.asset,
        price_usd=st.price_usd,
        value_usd=value,
        current_weight=value / total_value if total_value > 0 else 0.0,
        score=score,
        trend_score=trend_score,
        stance=stance,
        target_weight=target,
        target_source=source,
        unrealized_return=ret,
        weight_cap=cap,
        components=components,
        vetoes=vetoes,
        reasons=reasons,
        buy_blocks=buy_blocks,
    )


# ---------------------------------------------------------------------------
# Recommandations


def momentum_top_half(assets: dict[str, AssetState]) -> dict[str, bool]:
    """Classement transversal du momentum : True si le rendement de l'actif est >= a la mediane
    des actifs evalues dont le momentum est connu (moitie haute, arrondie vers le haut si le nombre
    est impair). Un momentum inconnu n'est pas classe (False)."""
    values = {
        a: st.trend.momentum
        for a, st in assets.items()
        if st.trend is not None and st.trend.momentum is not None
    }
    if not values:
        return {a: False for a in assets}
    ordered = sorted(values.values())
    n = len(ordered)
    median = ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2
    return {a: a in values and values[a] >= median for a in assets}


def _floor_cents(x: float) -> float:
    return math.floor(x * 100) / 100


def _costs(amount: float, st: AssetState, params: SpotAdvisorParams) -> tuple[float, float]:
    slip = st.spread / 2 if st.spread is not None and st.spread > 0 else params.default_slippage
    return amount * params.taker_fee, amount * slip


def _inputs(
    asm: AssetAssessment, st: AssetState, h: Holding | None, rule: str, ctx: AdvisorContext
) -> dict[str, Any]:
    return {
        "buy_blocks": asm.buy_blocks,
        "btc_regime": ctx.btc_regime,
        "fear_greed": ctx.fear_greed,
        "rule": rule,
        "score": asm.score,
        "stance": asm.stance,
        "components": asm.components,
        "price_usd": st.price_usd,
        "current_weight": asm.current_weight,
        "target_weight": asm.target_weight,
        "target_source": asm.target_source,
        "unrealized_return": asm.unrealized_return,
        "cost_basis_usd": h.cost_basis_usd if h else None,
        "spread": st.spread,
        "sentiment": st.sentiment,
        "funding_annualized": st.funding_annualized,
        "satellite_approved": st.satellite_approved,
        "trend": asdict(st.trend) if st.trend else None,
        "vetoes": asm.vetoes,
    }


def _score_txt(score: float | None) -> str:
    return "inconnu" if score is None else f"{score:+.2f}".replace(".", ",")


def _sell_rule(
    asm: AssetAssessment, h: Holding, total: float, params: SpotAdvisorParams
) -> tuple[str, float, str] | None:
    """(regle, montant USD vise, titre) pour un actif detenu, ou None."""
    value = h.qty * asm.price_usd
    ret = asm.unrealized_return
    if ret is not None and ret <= params.hard_stop:
        return (
            "hard_stop",
            value,
            (
                f"Perte de {_pct(-ret, 0)} sur le prix de revient "
                f"(stop dur {_pct(params.hard_stop, 0)})"
            ),
        )
    if ret is not None and ret <= params.stop_loss and asm.score is not None and asm.score < 0:
        return (
            "stop_loss",
            value,
            (
                f"Perte de {_pct(-ret, 0)} sur le prix de revient et score negatif "
                f"({_score_txt(asm.score)}) : stop {_pct(params.stop_loss, 0)}"
            ),
        )
    if asm.target_weight == 0.0 and asm.score is not None:
        return (
            "trend_exit",
            value,
            (f"Signaux de tendance baissiers (score {_score_txt(asm.score)}) : sortie totale"),
        )
    defensive = asm.stance == "reduce" and asm.target_weight is not None
    cap = asm.target_weight if defensive and asm.target_weight is not None else asm.weight_cap
    if asm.current_weight > cap + params.rebalance_band:
        excess = value - cap * total
        if defensive:
            return (
                "trend_reduce",
                excess,
                (
                    f"Tendance degradee (score {_score_txt(asm.score)}) : ramener le poids de "
                    f"{_pct(asm.current_weight, 0)} a {_pct(cap, 0)} du wallet"
                ),
            )
        return (
            "concentration",
            excess,
            (
                f"{asm.asset} pese {_pct(asm.current_weight, 0)} du wallet, plafond "
                f"{_pct(asm.weight_cap, 0)}"
            ),
        )
    return None


def recommend(
    assets: dict[str, AssetState],
    wallet: Wallet,
    ctx: AdvisorContext,
    params: SpotAdvisorParams,
) -> Advice:
    holdings_value = sum(
        h.qty * assets[a].price_usd for a, h in wallet.holdings.items() if a in assets
    )
    total = wallet.cash_total_usd + holdings_value
    ranks = momentum_top_half(assets) if params.momentum_filter else {}
    assessments = {
        a: assess(
            st,
            wallet.holdings.get(a),
            total,
            params,
            ctx,
            momentum_ok=ranks.get(a, False) if params.momentum_filter else None,
        )
        for a, st in assets.items()
    }
    sells: list[Recommendation] = []
    if total > 0:
        for a, h in wallet.holdings.items():
            st = assets.get(a)
            if st is None or h.qty <= 0 or st.price_usd <= 0 or not st.tradable:
                continue
            asm = assessments[a]
            found = _sell_rule(asm, h, total, params)
            if found is None:
                continue
            rule, target_amount, headline = found
            qty = min(target_amount / st.price_usd, h.available_qty)
            amount = _floor_cents(qty * st.price_usd)
            if amount < params.min_order_usd:
                continue
            fee, slip = _costs(amount, st, params)
            sells.append(
                Recommendation(
                    action="sell",
                    asset=a,
                    amount_usd=amount,
                    qty=qty,
                    price_usd=st.price_usd,
                    rule=rule,
                    score=asm.score,
                    stance=asm.stance,
                    headline=headline,
                    reasons=[headline, *asm.reasons],
                    est_fee_usd=fee,
                    est_slippage_usd=slip,
                    fraction_of_holding=qty / h.qty,
                    inputs=_inputs(asm, st, h, rule, ctx),
                )
            )
    sells.sort(key=lambda r: (SELL_PRIORITY.get(r.rule, 9), -r.amount_usd))

    proceeds = sum(r.amount_usd - r.est_fee_usd - r.est_slippage_usd for r in sells)
    min_cash = params.min_cash_pct * total
    budget = wallet.cash_usd + proceeds - min_cash
    sold = {r.asset for r in sells}
    satellite_held = sum(
        1
        for a, asm in assessments.items()
        if asm.target_source == "satellite" and asm.current_weight > 0
    )
    candidates = [
        asm
        for a, asm in assessments.items()
        if a not in sold
        and not asm.vetoes
        and not (asm.target_source == "trend" and asm.buy_blocks)
        # le plafond defensif (reduce) n'est jamais une cible d'achat
        and (
            asm.stance in {"strong_buy", "buy"} or asm.target_source in {"satellite", "opportunity"}
        )
        and asm.target_weight is not None
        and asm.target_weight > 0
    ]
    # a score egal : majeures d'abord, puis ordre de l'univers (volume 24 h)
    candidates.sort(
        key=lambda x: (
            {"trend": 0, "satellite": 1, "opportunity": 2}.get(x.target_source or "", 3),
            # priorite sur le score de tendance, avant sentiment : un score LLM negatif sur un
            # actif ne doit jamais faire acheter davantage un autre actif (ADR-022)
            -(
                x.score
                if params.sentiment_mode == "both" and x.score is not None
                else (x.trend_score if x.trend_score is not None else -2)
            ),
            not assets[x.asset].major,
        )
    )
    buys: list[Recommendation] = []
    for asm in candidates if total > 0 else []:
        assert asm.target_weight is not None
        gap = asm.target_weight - asm.current_weight
        if gap <= 0 or (asm.current_weight > 0 and gap <= params.rebalance_band):
            continue
        is_sat = asm.target_source == "satellite"
        if is_sat and asm.current_weight == 0 and satellite_held >= params.satellite_max_tokens:
            continue
        amount = _floor_cents(min(gap * total, max(0.0, budget)))
        if amount < params.min_order_usd:
            continue
        st = assets[asm.asset]
        held = wallet.holdings.get(asm.asset)
        is_opp = asm.target_source == "opportunity"
        rule = "satellite_buy" if is_sat else ("opportunity_buy" if is_opp else "trend_buy")
        if is_opp:
            potential = st.opportunity_score
            headline = (
                f"Opportunite speculative (potentiel "
                f"{'?' if potential is None else f'{potential:.0f}'}/100) : position de "
                f"{_pct(asm.target_weight, 0)} du wallet"
            )
        elif is_sat:
            headline = (
                f"Candidat satellite approuve : position de {_pct(asm.target_weight, 0)} du wallet"
            )
        else:
            headline = (
                f"Signaux de tendance haussiers (score {_score_txt(asm.score)}) : viser "
                f"{_pct(asm.target_weight, 0)} du wallet (actuel {_pct(asm.current_weight, 0)})"
            )
        reasons = [headline, *asm.reasons]
        if amount < _floor_cents(gap * total):
            reasons.append(
                f"Montant limite par le cash disponible (reserve de {_pct(params.min_cash_pct, 0)} "
                "conservee)"
            )
        fee, slip = _costs(amount, st, params)
        budget -= amount
        if is_sat and asm.current_weight == 0:
            satellite_held += 1
        buys.append(
            Recommendation(
                action="buy",
                asset=asm.asset,
                amount_usd=amount,
                qty=amount / st.price_usd if st.price_usd > 0 else 0.0,
                price_usd=st.price_usd,
                rule=rule,
                score=asm.score,
                stance=asm.stance,
                headline=headline,
                reasons=reasons,
                est_fee_usd=fee,
                est_slippage_usd=slip,
                inputs=_inputs(asm, st, held, rule, ctx),
            )
        )

    recs = sells + buys
    summary: dict[str, Any] = {
        "total_value_usd": total,
        "cash_usd": wallet.cash_usd,
        "cash_total_usd": wallet.cash_total_usd,
        "cash_weight": wallet.cash_total_usd / total if total > 0 else 0.0,
        "invested_usd": holdings_value,
        "min_cash_usd": min_cash,
        "budget_after_sells_usd": wallet.cash_usd + proceeds - min_cash,
        "entries_allowed": ctx.entries_allowed,
        "sell_total_usd": sum(r.amount_usd for r in sells),
        "buy_total_usd": sum(r.amount_usd for r in buys),
        "est_costs_usd": sum(r.est_fee_usd + r.est_slippage_usd for r in recs),
        "n_sells": len(sells),
        "n_buys": len(buys),
    }
    return Advice(recommendations=recs, assessments=assessments, summary=summary)
