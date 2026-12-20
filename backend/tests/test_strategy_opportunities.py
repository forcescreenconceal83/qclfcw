# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Opportunites speculatives : filtres durs, score de potentiel, selection (ADR-023)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.research.types import AssetResearch
from app.strategies.opportunities import (
    AiStudy,
    OpportunityInput,
    OpportunityParams,
    assess_opportunities,
)
from app.strategies.spot_advisor import TrendSignals

P = OpportunityParams()
UP = TrendSignals(ema_trend=1, donchian=1, regime=1, close=1.0, history_days=200)
DOWN = TrendSignals(ema_trend=-1, donchian=-1, regime=-1, close=1.0, history_days=200)


def research(asset: str, **kw: object) -> AssetResearch:
    base: dict[str, object] = {
        "asset": asset,
        "name": asset.title(),
        "market_cap_usd": 400e6,
        "market_cap_rank": 180,
        "tvl_change_30d": 0.3,
        "fees_change_30d": 0.2,
        "dev_commits_4w": 60,
        "unlock_known": True,
        "unlock_next_30d_pct": 0.0,
        "listings_30d": ("coinbase",),
    }
    base.update(kw)
    return AssetResearch(**base)  # type: ignore[arg-type]


def ai(potential: float = 75, confidence: float = 0.8, catalysts: int = 1) -> AiStudy:
    return AiStudy(
        potential=potential,
        confidence=confidence,
        thesis="these",
        catalysts=tuple(("Listing Coinbase", "coinbase", "exchange") for _ in range(catalysts)),
        risks=("volatilite",),
    )


def inp(asset: str, **kw: object) -> OpportunityInput:
    base: dict[str, object] = {
        "asset": asset,
        "major": False,
        "volume_24h_usd": 900_000.0,
        "history_days": 200,
        "trend": UP,
        "momentum_30d": 0.40,
        "btc_momentum_30d": 0.05,
        "volume_ratio_7_30": 1.8,
        "research": research(asset),
        "news_sentiment": 0.2,
        "ai": ai(),
    }
    base.update(kw)
    return OpportunityInput(**base)  # type: ignore[arg-type]


def by_asset(results: list) -> dict:  # type: ignore[type-arg]
    return {r.asset: r for r in results}


def test_strong_candidate_passes_and_is_selected() -> None:
    (r,) = assess_opportunities([inp("ONDO")], P, held_alt_weight=0.0)
    assert r.filters_passed and r.selected
    assert r.quant_score >= P.min_quant_score and r.ai_score == 75
    assert r.total_score == pytest.approx(P.weight_quant * r.quant_score + P.weight_ai * 75)
    assert any("Coinbase" in x for x in r.reasons)


@pytest.mark.parametrize(
    ("override", "check"),
    [
        ({"major": True}, "universe"),
        ({"research": research("X", market_cap_rank=12)}, "universe"),
        ({"volume_24h_usd": 100_000.0}, "volume"),
        ({"research": research("X", market_cap_usd=10e6)}, "market_cap"),
        ({"research": research("X", market_cap_usd=20e9, market_cap_rank=400)}, "market_cap"),
        ({"research": None}, "market_cap"),
        ({"history_days": 40}, "history"),
        ({"trend": DOWN}, "regime"),
        ({"trend": None}, "regime"),
        ({"research": research("X", unlock_next_30d_pct=0.05)}, "unlock"),
        ({"news_sentiment": -0.6}, "sentiment"),
    ],
)
def test_each_hard_filter_rejects(override: dict[str, object], check: str) -> None:
    (r,) = assess_opportunities([inp("X", **override)], P, held_alt_weight=0.0)
    failed = {c.name for c in r.checks if c.passed is False}
    assert check in failed and not r.filters_passed and not r.selected


def test_unknown_unlock_passes_with_warning() -> None:
    (r,) = assess_opportunities(
        [inp("X", research=research("X", unlock_known=False, unlock_next_30d_pct=None))],
        P,
        held_alt_weight=0.0,
    )
    assert r.filters_passed
    unlock = next(c for c in r.checks if c.name == "unlock")
    assert unlock.passed is None
    assert any("unlock" in w.lower() for w in r.warnings)


def test_ai_alone_cannot_push_a_weak_quant_profile() -> None:
    weak = inp(
        "WEAK",
        momentum_30d=-0.1,
        volume_ratio_7_30=0.7,
        research=research(
            "WEAK", tvl_change_30d=-0.3, fees_change_30d=-0.3, dev_commits_4w=0, listings_30d=()
        ),
        ai=ai(potential=100, confidence=1.0),
    )
    (r,) = assess_opportunities([weak], P, held_alt_weight=0.0)
    assert r.filters_passed and r.quant_score < P.min_quant_score and not r.selected


def test_ai_score_requires_confidence_and_cited_catalysts() -> None:
    low_conf = inp("A", ai=ai(potential=90, confidence=0.3))
    no_facts = inp("B", ai=ai(potential=90, confidence=0.9, catalysts=0))
    missing = inp("C", ai=None)
    res = by_asset(assess_opportunities([low_conf, no_facts, missing], P, held_alt_weight=0.0))
    assert res["A"].ai_score is None and not res["A"].selected
    assert res["B"].ai_score == P.uncited_ai_cap and not res["B"].selected
    assert res["C"].ai_score is None and not res["C"].selected


def test_selection_respects_max_picks_and_pocket() -> None:
    cands = [inp(f"T{i}", momentum_30d=0.2 + i * 0.05) for i in range(6)]
    res = assess_opportunities(cands, P, held_alt_weight=0.0)
    assert sum(r.selected for r in res) == P.max_picks
    selected = [r for r in res if r.selected]
    assert selected == sorted(selected, key=lambda r: -r.total_score)
    # poche deja occupee a 5 % : il ne reste de place que pour 0 opportunite de 2 %
    res = assess_opportunities(cands, P, held_alt_weight=0.05)
    assert sum(r.selected for r in res) == 0
    res = assess_opportunities(cands, P, held_alt_weight=0.03)
    assert sum(r.selected for r in res) == 1


def test_relative_momentum_ranks_within_candidates() -> None:
    slow = inp("SLOW", momentum_30d=0.06)
    fast = inp("FAST", momentum_30d=0.9)
    res = by_asset(assess_opportunities([slow, fast], P, held_alt_weight=0.0))
    assert res["FAST"].quant_components["momentum"] > res["SLOW"].quant_components["momentum"]


def test_results_are_deterministic_and_pure() -> None:
    cands = [inp("A"), inp("B", momentum_30d=0.1)]
    frozen = [replace(c) for c in cands]
    assert assess_opportunities(cands, P, 0.0) == assess_opportunities(frozen, P, 0.0)
