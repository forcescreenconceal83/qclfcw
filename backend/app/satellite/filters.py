# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Six filtres durs du satellite (spec 5.1 etape 2). Fonctions pures, donnee absente = rejet."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from pydantic import BaseModel, Field


class FilterThresholds(BaseModel):
    min_liquidity_usd: float = Field(500_000.0)
    max_top10_holders_pct: float = Field(0.50)
    min_age_hours: float = Field(72.0)
    min_volume_to_liquidity: float = Field(0.20)
    cex_window_days: int = Field(30)


class FilterInputs(BaseModel):
    """Valeurs mesurees. None = donnee indisponible, donc filtre en echec (pas de doute)."""

    liquidity_usd: float | None = None
    volume_24h_usd: float | None = None
    age_hours: float | None = None
    contract_verified: bool | None = None
    mint_unlimited: bool | None = None
    top10_holders_pct: float | None = None
    cex_listed_or_announced: bool | None = None
    cex_listing_days_ago: float | None = None


@dataclass(frozen=True)
class FilterCheck:
    name: str
    label: str
    passed: bool
    value: float | bool | None
    threshold: float | bool | None
    unit: str


@dataclass(frozen=True)
class FilterResult:
    passed: bool
    checks: tuple[FilterCheck, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "checks": [asdict(c) for c in self.checks]}

    def failed_names(self) -> list[str]:
        return [c.name for c in self.checks if not c.passed]


def run_filters(inputs: FilterInputs, t: FilterThresholds | None = None) -> FilterResult:
    t = t or FilterThresholds()
    checks: list[FilterCheck] = []

    liq = inputs.liquidity_usd
    checks.append(
        FilterCheck(
            "liquidity",
            "Liquidite >= 500 k USD",
            liq is not None and liq >= t.min_liquidity_usd,
            liq,
            t.min_liquidity_usd,
            "usd",
        )
    )

    contract_ok = inputs.contract_verified is True and inputs.mint_unlimited is False
    checks.append(
        FilterCheck(
            "contract",
            "Contrat verifie, pas de mint illimite",
            contract_ok,
            contract_ok if (inputs.contract_verified is not None) else None,
            True,
            "bool",
        )
    )

    top10 = inputs.top10_holders_pct
    checks.append(
        FilterCheck(
            "holders",
            "Top 10 wallets <= 50 % de la supply",
            top10 is not None and top10 <= t.max_top10_holders_pct,
            top10,
            t.max_top10_holders_pct,
            "pct",
        )
    )

    age = inputs.age_hours
    checks.append(
        FilterCheck(
            "age",
            "Age >= 72 h",
            age is not None and age >= t.min_age_hours,
            age,
            t.min_age_hours,
            "hours",
        )
    )

    vol = inputs.volume_24h_usd
    ratio = (vol / liq) if (vol is not None and liq) else None
    checks.append(
        FilterCheck(
            "volume",
            "Volume 24 h >= 20 % de la liquidite",
            ratio is not None and ratio >= t.min_volume_to_liquidity,
            ratio,
            t.min_volume_to_liquidity,
            "ratio",
        )
    )

    cex = inputs.cex_listed_or_announced
    recent = inputs.cex_listing_days_ago is None or inputs.cex_listing_days_ago <= t.cex_window_days
    checks.append(
        FilterCheck(
            "cex_listing",
            "Listing CEX tier 1-2 (30 j) ou annonce",
            cex is True and recent,
            cex,
            True,
            "bool",
        )
    )
    return FilterResult(passed=all(c.passed for c in checks), checks=tuple(checks))
