# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Pertinence des news pour le profil d'interet (ADR-027) : fonction pure, sans LLM."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.research.interest_terms import all_terms, covered_criteria
from app.research.relevance import ArticleView, InterestProfile, rank_articles, score_article
from app.strategies.opportunities import QUANT_WEIGHTS

NOW = datetime(2026, 9, 14, 12, tzinfo=UTC)

PROFILE = InterestProfile(
    held={"SOL": "Solana", "TON": "Toncoin"},
    watched={"FET": "Fetch.ai", "ONDO": "Ondo"},
    universe={"BTC": "Bitcoin", "ETH": "Ethereum"},
    terms=all_terms("revolut"),
)


def art(title: str, hours: float = 1.0, tier: str = "media", summary: str = "") -> ArticleView:
    return ArticleView(
        id=1,
        title=title,
        summary=summary,
        source="coindesk",
        tier=tier,
        published_at=NOW - timedelta(hours=hours),
    )


def test_terms_cover_every_rule_criterion() -> None:
    filters = {"universe", "volume", "market_cap", "history", "regime", "unlock", "sentiment"}
    assert set(QUANT_WEIGHTS) <= covered_criteria()
    assert filters <= covered_criteria()


def test_held_asset_beats_generic_article() -> None:
    held = score_article(art("Solana network upgrade goes live"), PROFILE, NOW)
    generic = score_article(art("Crypto markets are quiet today"), PROFILE, NOW)
    assert held.score > generic.score
    assert "SOL" in held.assets and "detenu" in " ".join(held.reasons)
    assert generic.score == 0


def test_terms_and_extra_keywords_count() -> None:
    r = score_article(art("New token unlock schedule announced"), PROFILE, NOW)
    assert r.score > 0 and any("risques" in x for x in r.reasons)
    extra = score_article(art("Revolut expands crypto offer"), PROFILE, NOW)
    assert extra.score > 0 and any("ajoutes" in x for x in extra.reasons)


def test_source_tier_and_age_weight() -> None:
    exch = score_article(art("Binance will list FET", tier="exchange"), PROFILE, NOW)
    social = score_article(art("Binance will list FET", tier="social"), PROFILE, NOW)
    assert exch.score > social.score
    fresh = score_article(art("ONDO partnership", hours=1), PROFILE, NOW)
    old = score_article(art("ONDO partnership", hours=48), PROFILE, NOW)
    assert fresh.score > old.score * 3


def test_rank_keeps_relevant_only_and_limits() -> None:
    items = [art("Crypto markets are quiet")] + [
        ArticleView(
            id=i,
            title=f"Bitcoin ETF inflows {i}",
            summary="",
            source="theblock",
            tier="media",
            published_at=NOW - timedelta(hours=i),
        )
        for i in range(2, 80)
    ]
    ranked = rank_articles(items, PROFILE, NOW, limit=60)
    assert len(ranked) == 60
    assert all(r.score > 0 for _a, r in ranked)
    assert ranked[0][0].id == 2
