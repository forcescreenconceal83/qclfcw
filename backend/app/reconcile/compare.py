# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Comparaison pure entre positions declarees et positions reelles."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Discrepancy:
    pair: str
    declared_qty: float
    actual_qty: float
    kind: str  # missing_on_exchange | unexpected_on_exchange | qty_mismatch

    @property
    def diff(self) -> float:
        return self.actual_qty - self.declared_qty


def compare_positions(
    declared: dict[str, float], actual: dict[str, float], tolerance: float = 0.01
) -> list[Discrepancy]:
    """Compare des quantites par paire. `tolerance` est relative a la quantite declaree."""
    out: list[Discrepancy] = []
    for pair, dq in declared.items():
        aq = actual.get(pair)
        if aq is None or aq == 0.0:
            out.append(Discrepancy(pair, dq, 0.0, "missing_on_exchange"))
        elif abs(aq - dq) > tolerance * max(abs(dq), 1e-12):
            out.append(Discrepancy(pair, dq, aq, "qty_mismatch"))
    for pair, aq in actual.items():
        if pair not in declared and aq != 0.0:
            out.append(Discrepancy(pair, 0.0, aq, "unexpected_on_exchange"))
    return out
