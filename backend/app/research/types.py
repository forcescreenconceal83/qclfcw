# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Contrat partage entre collecteurs (I/O) et regles pures d'opportunites (ADR-023)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

# Niveau de confiance d'une source, du plus fiable au moins fiable. Priorite = ordre de lecture.
# Seuls les niveaux FACT_TIERS peuvent fournir un fait ; "social" ne sert qu'au sentiment.
TIER_PRIORITY: dict[str, int] = {
    "exchange": 1,  # annonces officielles Binance, OKX, Bybit, Coinbase, Kraken
    "aggregator": 2,  # CryptoPanic (votes)
    "data": 3,  # DefiLlama, DexScreener, CoinGecko
    "media": 4,  # CoinDesk, The Block, Cointelegraph, Decrypt...
    "newsletter": 5,  # The Daily Gwei, Bankless, Milk Road...
    "social": 6,  # X, Telegram, YouTube : sentiment uniquement, jamais un fait
}
FACT_TIERS = frozenset({"exchange", "aggregator", "data", "media", "newsletter"})


@dataclass(frozen=True)
class AssetResearch:
    """Donnees de marche et fondamentales d'un actif, derniere valeur connue par source."""

    asset: str  # ticker, ex. "ONDO"
    name: str = ""
    coingecko_id: str | None = None
    market_cap_usd: float | None = None
    market_cap_rank: int | None = None
    price_change_30d: float | None = None  # fraction, ex. 0.25 = +25 %
    tvl_usd: float | None = None  # DefiLlama, protocole associe
    tvl_change_30d: float | None = None  # fraction
    fees_30d_usd: float | None = None  # DefiLlama fees / revenue
    fees_change_30d: float | None = None  # fraction
    dev_commits_4w: int | None = None  # CoinGecko developer_data (GitHub)
    unlock_known: bool = False  # True si le calendrier d'unlocks DefiLlama couvre l'actif
    unlock_next_30d_pct: float | None = None  # part de l'offre en circulation debloquee sous 30 j
    listings_30d: tuple[str, ...] = ()  # exchanges tier 1 ayant annonce un listing sous 30 j
    cryptopanic_bullish: int = 0
    cryptopanic_bearish: int = 0
    dex_liquidity_usd: float | None = None  # DexScreener, meilleure paire
    sources: tuple[str, ...] = ()  # sources ayant fourni une donnee
    updated_at: datetime | None = None
    extra: dict[str, object] = field(default_factory=dict)
