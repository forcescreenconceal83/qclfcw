# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Termes d'interet des news (ADR-027) : ceux que regardent deja les recommandations et les
opportunites speculatives. Un test lie chaque critere du score de potentiel et chaque filtre
d'opportunite a au moins un groupe : si une regle gagne un critere, le profil doit suivre.
"""

from __future__ import annotations

# groupe -> (criteres des regles couverts, termes recherches, insensibles a la casse)
TERM_GROUPS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "momentum_volume": (
        ("momentum", "volume", "trend"),
        (
            "rally",
            "surge",
            "breakout",
            "all-time high",
            "ath",
            "inflows",
            "outflows",
            "volume",
            "momentum",
        ),
    ),
    "fondamentaux": (
        ("fundamentals",),
        ("tvl", "total value locked", "revenue", "fees", "buyback", "burn", "staking yield"),
    ),
    "catalyseurs": (
        ("catalyst",),
        (
            "listing",
            "lists",
            "will list",
            "delisting",
            "delist",
            "binance",
            "coinbase",
            "okx",
            "bybit",
            "kraken",
            "launchpool",
            "airdrop",
            "partnership",
        ),
    ),
    "developpement": (
        ("dev",),
        ("mainnet", "testnet", "upgrade", "hard fork", "release", "github"),
    ),
    "risques": (
        ("unlock", "sentiment", "regime"),
        (
            "unlock",
            "vesting",
            "dilution",
            "liquidity",
            "regulation",
            "sec",
            "mica",
            "hack",
            "exploit",
            "lawsuit",
            "sanction",
        ),
    ),
    "signaux_conseiller": (
        ("ema", "donchian", "funding", "fear_greed", "btc_regime"),
        (
            "trend",
            "support",
            "resistance",
            "funding rate",
            "liquidations",
            "fear & greed",
            "fear and greed",
            "sentiment",
            "etf",
            "bitcoin dominance",
        ),
    ),
    "capitalisation": (
        ("market_cap", "history", "universe"),
        ("market cap", "top 100", "coingecko", "valuation"),
    ),
}


def all_terms(extra: str = "") -> dict[str, tuple[str, ...]]:
    """Termes par groupe, plus les mots-cles ajoutes dans Configuration (separes par virgule)."""
    out = {group: terms for group, (_criteria, terms) in TERM_GROUPS.items()}
    added = tuple(t.strip().lower() for t in extra.split(",") if t.strip())
    if added:
        out["ajoutes"] = added
    return out


def covered_criteria() -> set[str]:
    return {c for criteria, _terms in TERM_GROUPS.values() for c in criteria}
