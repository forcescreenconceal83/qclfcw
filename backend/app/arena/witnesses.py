# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Agents temoins de l'arene : sous eux, un agent est elimine (ADR-031).

Un genome temoin a is_witness vrai et family "witness:<cle>".
"""

from __future__ import annotations

WITNESSES: tuple[tuple[str, str], ...] = (
    ("cash", "Ne rien faire"),
    ("btc_hold", "Acheter et garder du BTC"),
)


def witness_family(key: str) -> str:
    return f"witness:{key}"
