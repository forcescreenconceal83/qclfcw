# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Univers de l'arene : 20 paires spot USDT, donnees publiques Bybit (ADR-031, choix 4B top 20).

Source : les 20 majeures de data/pairs.json, qui forment l'univers d'AutoCryptoBot
(engines/registry.load_universe) et sont toutes cotees sur Revolut X (le cycle AutoCryptoBot du
2026-11-02 les evalue toutes). La liste est figee ici, et non relue dans data/pairs.json, pour
que l'historique de l'arene reste reproductible si ce fichier est regenere par
scripts/backfill_funding.py. Toute modification passe par une note dans docs/decisions.md.
"""

from __future__ import annotations

ARENA_QUOTE = "USDT"
ARENA_TIMEFRAME = "1m"

ARENA_BASES: tuple[str, ...] = (
    "BTC",
    "ETH",
    "SOL",
    "XRP",
    "BNB",
    "DOGE",
    "ADA",
    "LINK",
    "AVAX",
    "DOT",
    "LTC",
    "NEAR",
    "SUI",
    "UNI",
    "AAVE",
    "ARB",
    "ENA",
    "ONDO",
    "WLD",
    "ETHFI",
)


def arena_pairs() -> list[str]:
    return [f"{b}/{ARENA_QUOTE}" for b in ARENA_BASES]
