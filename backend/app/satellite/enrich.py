# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Enrichissement des candidats : GoPlus (securite du contrat, holders), DexScreener (liquidite,
volume, age). Produit les FilterInputs des filtres durs. Tolerant aux pannes (None = absent).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.models import Candidate, utcnow
from app.satellite.filters import FilterInputs, FilterThresholds, run_filters
from app.satellite.sourcing import Http, dexscreener_pairs_to_sheet

log = get_logger(__name__)

GOPLUS_CHAIN_IDS = {
    "ethereum": "1",
    "bsc": "56",
    "polygon": "137",
    "arbitrum": "42161",
    "base": "8453",
    "avalanche": "43114",
    "optimism": "10",
}


def _truthy(v: Any) -> bool | None:
    if v is None or v == "":
        return None
    return str(v) in {"1", "true", "True"}


def goplus_security(http: Http, settings: Settings, chain: str, contract: str) -> dict[str, Any]:
    """Retourne {contract_verified, mint_unlimited, top10_holders_pct, raw}, {} si indisponible."""
    base = settings.goplus_api_url.rstrip("/")
    try:
        if chain == "solana":
            data = http.get_json(
                f"{base}/solana/token_security", params={"contract_addresses": contract}
            )
            info = (data.get("result") or {}).get(contract) or {}
            if not info:
                return {}
            mintable = (info.get("mintable") or {}).get("status")
            holders = info.get("holders") or []
            top10 = sum(float(h.get("percent") or 0.0) for h in holders[:10]) or None
            return {
                "contract_verified": True,  # programmes SPL standard ; verif = pas de mint autorite
                "mint_unlimited": _truthy(mintable),
                "top10_holders_pct": top10,
                "raw": {k: info.get(k) for k in ("mintable", "freezable", "holder_count")},
            }
        chain_id = GOPLUS_CHAIN_IDS.get(chain)
        if chain_id is None:
            return {}
        data = http.get_json(
            f"{base}/token_security/{chain_id}", params={"contract_addresses": contract}
        )
        info = (data.get("result") or {}).get(contract.lower()) or {}
        if not info:
            return {}
        holders = info.get("holders") or []
        top10 = sum(float(h.get("percent") or 0.0) for h in holders[:10]) or None
        return {
            "contract_verified": _truthy(info.get("is_open_source")),
            "mint_unlimited": _truthy(info.get("is_mintable")),
            "top10_holders_pct": top10,
            "raw": {
                k: info.get(k)
                for k in (
                    "is_open_source",
                    "is_mintable",
                    "is_proxy",
                    "is_honeypot",
                    "buy_tax",
                    "sell_tax",
                    "owner_address",
                    "holder_count",
                    "can_take_back_ownership",
                )
            },
        }
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.warning("goplus_failed", chain=chain, error=str(exc)[:160])
        return {}


def dexscreener_refresh(
    http: Http, settings: Settings, chain: str, contract: str
) -> dict[str, Any]:
    base = settings.dexscreener_api_url.rstrip("/")
    try:
        pairs = http.get_json(f"{base}/tokens/v1/{chain}/{contract}")
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("dexscreener_refresh_failed", error=str(exc)[:160])
        return {}
    sheet = dexscreener_pairs_to_sheet(contract, chain, pairs if isinstance(pairs, list) else [])
    if sheet is None:
        return {}
    out = dict(sheet.market)
    if sheet.launched_at:
        out["launched_at"] = sheet.launched_at.isoformat()
    return out


def build_inputs(
    c: Candidate, market: dict[str, Any], security: dict[str, Any], now: datetime
) -> FilterInputs:
    launched = c.launched_at
    if launched is None and market.get("launched_at"):
        launched = datetime.fromisoformat(str(market["launched_at"]))
    if launched is not None and launched.tzinfo is None:
        launched = launched.replace(tzinfo=UTC)
    age_hours = (now - launched).total_seconds() / 3600 if launched else None
    cex = market.get("cex_listing") or {}
    days_ago = None
    if cex.get("published_at"):
        pub = datetime.fromisoformat(str(cex["published_at"]))
        days_ago = (now - pub).total_seconds() / 86400
    return FilterInputs(
        liquidity_usd=market.get("liquidity_usd"),
        volume_24h_usd=market.get("volume_24h_usd"),
        age_hours=age_hours,
        contract_verified=security.get("contract_verified"),
        mint_unlimited=security.get("mint_unlimited"),
        top10_holders_pct=security.get("top10_holders_pct"),
        cex_listed_or_announced=bool(cex) if cex else False,
        cex_listing_days_ago=days_ago,
    )


def enrich_and_filter(
    session: Session,
    c: Candidate,
    http: Http,
    settings: Settings | None = None,
    thresholds: FilterThresholds | None = None,
    now: datetime | None = None,
) -> bool:
    """Met a jour market_json, filters_json, filters_passed et le statut. Retourne passed."""
    s = settings or get_settings()
    now = now or utcnow()
    market: dict[str, Any] = json.loads(c.market_json or "{}")
    market.update(
        {
            k: v
            for k, v in dexscreener_refresh(http, s, c.chain, c.contract).items()
            if v is not None
        }
    )
    security = goplus_security(http, s, c.chain, c.contract)
    if security:
        market["security"] = security
    inputs = build_inputs(c, market, security, now)
    result = run_filters(inputs, thresholds)
    c.market_json = json.dumps(market, default=str)
    c.filters_json = json.dumps(result.to_dict())
    c.filters_passed = result.passed
    c.filters_at = now
    if c.status in {"sourced", "rejected", "filtered"}:
        c.status = "filtered" if result.passed else "rejected"
    return result.passed
