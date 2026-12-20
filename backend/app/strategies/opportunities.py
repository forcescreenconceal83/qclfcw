# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Opportunites speculatives (actifs peu connus) : filtres durs, score de potentiel, selection.

Fonctions pures (regle 6), aucun I/O ni appel LLM : l'etude IA arrive deja faite dans `AiStudy`.
Le LLM ne peut pas faire entrer un actif seul : la part quantitative doit passer son propre seuil
et un score IA sans fait cite est plafonne. Non backteste (ADR-023) : tailles minuscules.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import BaseModel, Field

from app.research.types import AssetResearch
from app.strategies.spot_advisor import TrendSignals


class OpportunityParams(BaseModel):
    """Parametres versionnes avec ceux du conseiller (strategy_params, engine=revolutx)."""

    exclude_top_rank: int = Field(50, description="Rang de capitalisation exclu (actifs connus)")
    min_volume_usd: float = Field(250_000.0, description="Volume 24 h Revolut X minimal")
    min_market_cap: float = Field(50e6, description="Capitalisation minimale (anti microcap)")
    max_market_cap: float = Field(5e9, description="Capitalisation maximale (peu connu)")
    min_history_days: int = Field(100, description="Jours de bougies Revolut X minimum")
    max_unlock_pct: float = Field(0.02, description="Unlock maximal sous 30 j (part de l'offre)")
    sentiment_veto: float = Field(-0.4, description="Sentiment news bloquant")
    min_ai_confidence: float = Field(0.5, description="Confiance minimale de l'etude IA")
    uncited_ai_cap: float = Field(50.0, description="Plafond du score IA sans fait cite")
    min_quant_score: float = Field(50.0, description="Part quantitative minimale, seule")
    min_ai_score: float = Field(60.0, description="Score IA minimal")
    min_total_score: float = Field(65.0, description="Score de potentiel minimal")
    weight_quant: float = Field(0.6)
    weight_ai: float = Field(0.4)
    max_picks: int = Field(3, description="Opportunites conseillees au plus")
    weight: float = Field(0.02, description="Poids d'une opportunite dans le wallet")
    pocket_max: float = Field(0.06, description="Poche speculative totale")


@dataclass(frozen=True)
class AiStudy:
    potential: float  # 0 a 100
    confidence: float  # 0 a 1
    thesis: str
    catalysts: tuple[tuple[str, str, str], ...] = ()  # (fait, source, niveau) valides
    risks: tuple[str, ...] = ()


@dataclass(frozen=True)
class OpportunityInput:
    asset: str
    major: bool
    volume_24h_usd: float | None
    history_days: int
    trend: TrendSignals | None
    momentum_30d: float | None
    btc_momentum_30d: float | None
    volume_ratio_7_30: float | None  # volume moyen 7 j / 30 j
    research: AssetResearch | None
    news_sentiment: float | None
    ai: AiStudy | None


@dataclass(frozen=True)
class OpportunityCheck:
    name: str
    label: str
    passed: bool | None  # None = inconnu, accepte avec avertissement
    value: str


@dataclass(frozen=True)
class OpportunityAssessment:
    asset: str
    filters_passed: bool
    checks: tuple[OpportunityCheck, ...]
    quant_score: float
    quant_components: dict[str, float]
    ai_score: float | None
    total_score: float
    selected: bool = False
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    catalysts: tuple[tuple[str, str, str], ...] = ()
    risks: tuple[str, ...] = ()
    thesis: str = ""


QUANT_WEIGHTS = {
    "momentum": 0.30,
    "volume": 0.20,
    "fundamentals": 0.20,
    "catalyst": 0.15,
    "dev": 0.15,
}


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _usd(x: float) -> str:
    if x >= 1e9:
        return f"{x / 1e9:.1f} Md $".replace(".", ",")
    if x >= 1e6:
        return f"{x / 1e6:.0f} M $"
    return f"{x / 1e3:.0f} k $"


def _pct(x: float) -> str:
    return f"{x * 100:+.0f} %"


def _checks(i: OpportunityInput, p: OpportunityParams) -> list[OpportunityCheck]:
    r = i.research
    rank = r.market_cap_rank if r else None
    cap = r.market_cap_usd if r else None
    out = [
        OpportunityCheck(
            "universe",
            "Hors 20 majeures et hors actifs les plus connus",
            not i.major and (rank is None or rank > p.exclude_top_rank),
            "majeure" if i.major else (f"rang {rank}" if rank else "rang inconnu"),
        ),
        OpportunityCheck(
            "volume",
            f"Volume 24 h Revolut X >= {_usd(p.min_volume_usd)}",
            i.volume_24h_usd is not None and i.volume_24h_usd >= p.min_volume_usd,
            _usd(i.volume_24h_usd) if i.volume_24h_usd is not None else "inconnu",
        ),
        OpportunityCheck(
            "market_cap",
            f"Capitalisation entre {_usd(p.min_market_cap)} et {_usd(p.max_market_cap)}",
            cap is not None and p.min_market_cap <= cap <= p.max_market_cap,
            _usd(cap) if cap is not None else "inconnue",
        ),
        OpportunityCheck(
            "history",
            f"Au moins {p.min_history_days} jours cotes sur Revolut X",
            i.history_days >= p.min_history_days,
            f"{i.history_days} j",
        ),
        OpportunityCheck(
            "regime",
            "Tendance de fond haussiere (cloture > EMA de regime)",
            i.trend is not None and i.trend.regime == 1,
            "inconnue"
            if i.trend is None or i.trend.regime is None
            else ("haussiere" if i.trend.regime == 1 else "baissiere"),
        ),
    ]
    if r is not None and r.unlock_known:
        pct = r.unlock_next_30d_pct or 0.0
        out.append(
            OpportunityCheck(
                "unlock",
                f"Unlock sous 30 j <= {p.max_unlock_pct * 100:.0f} % de l'offre",
                pct <= p.max_unlock_pct,
                f"{pct * 100:.1f} %",
            )
        )
    else:
        out.append(OpportunityCheck("unlock", "Calendrier d'unlocks connu", None, "non couvert"))
    out.append(
        OpportunityCheck(
            "sentiment",
            f"Sentiment des news > {p.sentiment_veto:+.1f}",
            i.news_sentiment is None or i.news_sentiment > p.sentiment_veto,
            "aucun" if i.news_sentiment is None else f"{i.news_sentiment:+.2f}",
        )
    )
    return out


def _quant(i: OpportunityInput, percentile: float | None) -> tuple[dict[str, float], list[str]]:
    r = i.research
    reasons: list[str] = []
    comp: dict[str, float] = {}
    rel = None
    if i.momentum_30d is not None:
        rel = i.momentum_30d - (i.btc_momentum_30d or 0.0)
    if rel is None:
        comp["momentum"] = 0.0
    else:
        pct_rank = percentile if percentile is not None else (1.0 if rel > 0 else 0.0)
        comp["momentum"] = 0.5 * _clamp(rel / 0.5) + 0.5 * pct_rank
        reasons.append(f"Momentum 30 j {_pct(i.momentum_30d or 0.0)} ({_pct(rel)} vs BTC)")
    ratio = i.volume_ratio_7_30
    comp["volume"] = 0.0 if ratio is None else _clamp((ratio - 0.8) / 1.2)
    if ratio is not None:
        reasons.append(f"Volume 7 j = {ratio:.1f} x la moyenne 30 j".replace(".", ","))
    changes: list[tuple[float, str]] = []
    if r is not None:
        if r.tvl_change_30d is not None:
            changes.append((r.tvl_change_30d, "TVL"))
        if r.fees_change_30d is not None:
            changes.append((r.fees_change_30d, "revenus"))
    if changes:
        comp["fundamentals"] = sum(_clamp((c + 0.2) / 0.7) for c, _ in changes) / len(changes)
        reasons.append("DefiLlama : " + ", ".join(f"{lab} 30 j {_pct(c)}" for c, lab in changes))
    else:
        comp["fundamentals"] = 0.5  # actif sans protocole DeFi : neutre
    listings = r.listings_30d if r else ()
    comp["catalyst"] = 1.0 if listings else 0.0
    if listings:
        reasons.append("Listing recent annonce par " + ", ".join(x.title() for x in listings))
    commits = r.dev_commits_4w if r else None
    comp["dev"] = 0.0 if commits is None else _clamp(commits / 50)
    if commits is not None:
        reasons.append(f"Activite GitHub : {commits} commits sur 4 semaines")
    return comp, reasons


def _ai_score(ai: AiStudy | None, p: OpportunityParams) -> float | None:
    if ai is None or ai.confidence < p.min_ai_confidence:
        return None
    score = max(0.0, min(100.0, ai.potential))
    if not ai.catalysts:
        score = min(score, p.uncited_ai_cap)
    return score


def assess_opportunities(
    inputs: list[OpportunityInput],
    params: OpportunityParams,
    held_alt_weight: float,
) -> list[OpportunityAssessment]:
    """Evalue et selectionne les opportunites, triees par score de potentiel decroissant.

    `held_alt_weight` : poids du wallet deja investi hors majeures (poche speculative occupee).
    """
    rels = {
        i.asset: i.momentum_30d - (i.btc_momentum_30d or 0.0)
        for i in inputs
        if i.momentum_30d is not None
    }
    ordered = sorted(rels.values())
    n = len(ordered)

    def percentile(asset: str) -> float | None:
        if asset not in rels or n < 2:
            return None
        return ordered.index(rels[asset]) / (n - 1)

    results: list[OpportunityAssessment] = []
    for i in inputs:
        checks = _checks(i, params)
        passed = all(c.passed is not False for c in checks)
        comp, reasons = _quant(i, percentile(i.asset))
        quant = 100.0 * sum(QUANT_WEIGHTS[k] * v for k, v in comp.items())
        ai_score = _ai_score(i.ai, params)
        total = params.weight_quant * quant + params.weight_ai * (ai_score or 0.0)
        warnings = [
            f"Unlock : {c.value}, risque de dilution non verifie"
            for c in checks
            if c.name == "unlock" and c.passed is None
        ]
        if i.ai is not None and ai_score is None:
            warnings.append("Etude IA trop peu confiante : ignoree")
        elif i.ai is not None and not i.ai.catalysts:
            warnings.append("Etude IA sans fait cite depuis une source fiable : score plafonne")
        results.append(
            OpportunityAssessment(
                asset=i.asset,
                filters_passed=passed,
                checks=tuple(checks),
                quant_score=quant,
                quant_components=comp,
                ai_score=ai_score,
                total_score=total,
                reasons=tuple(reasons),
                warnings=tuple(warnings),
                catalysts=i.ai.catalysts if i.ai else (),
                risks=i.ai.risks if i.ai else (),
                thesis=i.ai.thesis if i.ai else "",
            )
        )
    results.sort(key=lambda a: (-a.total_score, a.asset))
    room = max(0.0, params.pocket_max - held_alt_weight)
    slots = min(params.max_picks, math.floor(room / params.weight + 1e-9))
    out: list[OpportunityAssessment] = []
    for a in results:
        eligible = (
            a.filters_passed
            and a.quant_score >= params.min_quant_score
            and a.ai_score is not None
            and a.ai_score >= params.min_ai_score
            and a.total_score >= params.min_total_score
        )
        if eligible and slots > 0:
            slots -= 1
            out.append(_selected(a))
        else:
            out.append(a)
    return out


def _selected(a: OpportunityAssessment) -> OpportunityAssessment:
    return replace(a, selected=True)


# ---------------------------------------------------------------------------
# Ordre manuel sur une opportunite (ADR-026) : la decision est humaine, la regle borne


@dataclass(frozen=True)
class ManualOrder:
    rec: dict[str, Any] | None
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def manual_opportunity_order(
    candidate: dict[str, Any],
    *,
    action: str,
    amount_usd: float | None,
    holding: dict[str, Any] | None,
    wallet_total_usd: float,
    held_alt_weight: float,
    n_held_opportunities: int,
    params: OpportunityParams,
) -> ManualOrder:
    """Recommandation synthetique pour un achat ou une vente manuels sur un candidat etudie.

    Achat : seulement si tous les filtres durs passent ; montant choisi par l'humain. La poche et le
    nombre d'opportunites detenues deviennent des avertissements. Le cash, le minimum de la paire,
    le kill switch et les plafonds sont verifies ensuite par `plan_order` (ADR-021).
    Vente : seulement sur une quantite detenue, quel que soit l'etat des filtres.
    """
    asset = str(candidate.get("asset") or "")
    blockers: list[str] = []
    warnings: list[str] = []
    default_amount = round(params.weight * wallet_total_usd, 2)
    inputs: dict[str, Any] = {
        "source": "manual_opportunity",
        "decided_by": "human",
        "asset": asset,
        "filters_passed": bool(candidate.get("filters_passed")),
        "recommended": bool(candidate.get("recommended")),
        "total_score": candidate.get("total_score"),
        "quant_score": candidate.get("quant_score"),
        "ai_score": candidate.get("ai_score"),
        "checks": candidate.get("checks") or [],
        "default_amount_usd": default_amount,
        "params": {"weight": params.weight, "pocket_max": params.pocket_max},
    }
    if action not in {"buy", "sell"}:
        return ManualOrder(None, [f"Sens inconnu : {action}"])

    if action == "sell":
        qty = float((holding or {}).get("qty") or 0.0)
        if qty <= 0:
            return ManualOrder(None, [f"Aucune quantite de {asset} detenue a vendre"])
        price = float((holding or {}).get("price_usd") or candidate.get("price_usd") or 0.0)
        value = float((holding or {}).get("value_usd") or qty * price)
        rec = {
            "action": "sell",
            "asset": asset,
            "amount_usd": round(value, 2),
            "qty": qty,
            "price_usd": price,
            "fraction_of_holding": 1.0,
            "rule": "manual_opportunity",
            "headline": f"Vente manuelle de l'opportunite {asset}",
            "reasons": ["Decision humaine (ADR-026)"],
            "inputs": inputs,
        }
        return ManualOrder(rec, [], warnings)

    if not candidate.get("filters_passed"):
        failed = [str(c.get("name")) for c in candidate.get("checks") or [] if not c.get("passed")]
        detail = f" ({', '.join(failed)})" if failed else ""
        return ManualOrder(None, [f"Candidat rejete par un filtre dur{detail} : achat impossible"])
    price = float(candidate.get("price_usd") or 0.0)
    if price <= 0:
        blockers.append(f"Prix de {asset} indisponible dans le calcul : actualiser")
    if amount_usd is None or not math.isfinite(amount_usd) or amount_usd <= 0:
        blockers.append("Montant d'achat a saisir (superieur a 0)")
    if blockers:
        return ManualOrder(None, blockers, warnings)
    assert amount_usd is not None
    if not candidate.get("recommended"):
        score = float(candidate.get("total_score") or 0)
        warnings.append(
            f"Hors conseil : potentiel {score:.0f} / 100 sous le seuil de la regle. Non backteste."
        )
    if wallet_total_usd > 0:
        after = held_alt_weight + amount_usd / wallet_total_usd
        if after > params.pocket_max:
            warnings.append(
                f"La poche speculative passerait a {after * 100:.1f} % du wallet "
                f"(regle : {params.pocket_max * 100:.0f} %)"
            )
    if n_held_opportunities >= params.max_picks:
        warnings.append(
            f"{n_held_opportunities} opportunites deja detenues "
            f"(regle : {params.max_picks} au plus)"
        )
    inputs["amount_usd"] = round(amount_usd, 2)
    rec = {
        "action": "buy",
        "asset": asset,
        "amount_usd": round(amount_usd, 2),
        "qty": amount_usd / price,
        "price_usd": price,
        "fraction_of_holding": None,
        "rule": "manual_opportunity",
        "headline": f"Achat manuel de l'opportunite {asset}",
        "reasons": ["Decision humaine (ADR-026)", *warnings],
        "inputs": inputs,
    }
    return ManualOrder(rec, [], warnings)


__all__ = [
    "AiStudy",
    "OpportunityAssessment",
    "OpportunityCheck",
    "OpportunityInput",
    "OpportunityParams",
    "ManualOrder",
    "assess_opportunities",
    "manual_opportunity_order",
]
