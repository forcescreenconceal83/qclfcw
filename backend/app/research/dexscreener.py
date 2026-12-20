# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""DexScreener (niveau "data", priorite 3, ADR-023) : liquidite de la meilleure paire par ticker.

Deux methodes :
- contrat connu (plateformes CoinGecko) : `/tokens/v1/{chain}/{adresse}`, paires dont le jeton est
  la base ;
- sinon recherche `/latest/dex/search?q=TICKER`, symbole de base exact.
La recherche renvoie beaucoup de faux pools (liquidite de plusieurs milliards, volume de quelques
dollars) : une paire n'est retenue que si son volume 24 h et sa rotation (volume / liquidite)
depassent un minimum, plus strict pour la recherche que pour un contrat verifie.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.research.http import Throttle, as_dict, default_client, get_json, to_float
from app.satellite.sourcing import norm_chain

log = get_logger(__name__)

MIN_INTERVAL_S = 0.3  # 300 requetes par minute annoncees
SEARCH_MIN_VOLUME_USD = 10_000.0
SEARCH_MIN_TURNOVER = 0.01
CONTRACT_MIN_VOLUME_USD = 1_000.0
CONTRACT_MIN_TURNOVER = 0.001


def _nested(obj: dict[str, Any], key: str, sub: str) -> float | None:
    inner = obj.get(key)
    return to_float(inner.get(sub)) if isinstance(inner, dict) else None


def best_pair(
    pairs: Any,
    symbol: str,
    addresses: set[str] | None = None,
    min_volume: float = SEARCH_MIN_VOLUME_USD,
    min_turnover: float = SEARCH_MIN_TURNOVER,
) -> dict[str, Any] | None:
    """Pur. Paire de plus forte liquidite parmi les paires plausibles du ticker."""
    best: dict[str, Any] | None = None
    for p in pairs if isinstance(pairs, list) else []:
        if not isinstance(p, dict):
            continue
        base = as_dict(p.get("baseToken"))
        if addresses is not None:
            if str(base.get("address") or "").lower() not in addresses:
                continue
        elif str(base.get("symbol") or "").strip().upper() != symbol.upper():
            continue
        liq = _nested(p, "liquidity", "usd")
        vol = _nested(p, "volume", "h24")
        if not liq or liq <= 0 or vol is None or vol < min_volume or vol / liq < min_turnover:
            continue
        if best is None or liq > best["liquidity_usd"]:
            best = {
                "liquidity_usd": liq,
                "volume_24h_usd": vol,
                "chain": p.get("chainId"),
                "dex": p.get("dexId"),
                "pair_address": p.get("pairAddress"),
                "pair_url": p.get("url"),
            }
    return best


def fetch_liquidity(
    symbols: list[str],
    settings: Settings | None = None,
    http: httpx.Client | None = None,
    contracts: dict[str, dict[str, str]] | None = None,
    throttle: Throttle | None = None,
) -> dict[str, dict[str, Any]]:
    """Meilleure paire par ticker. `contracts` : ticker -> {plateforme CoinGecko: adresse}."""
    s = settings or get_settings()
    base_url = s.dexscreener_api_url.rstrip("/")
    client = http or default_client()
    pace = throttle or Throttle(MIN_INTERVAL_S)
    out: dict[str, dict[str, Any]] = {}
    try:
        for sym in sorted({x.upper() for x in symbols if x}):
            platforms = (contracts or {}).get(sym) or {}
            found: dict[str, Any] | None = None
            for platform, address in sorted(platforms.items()):
                pace.wait()
                try:
                    pairs = get_json(
                        client, f"{base_url}/tokens/v1/{norm_chain(platform)}/{address}"
                    )
                except (httpx.HTTPError, ValueError) as exc:
                    log.warning("dexscreener_token_failed", asset=sym, error=str(exc)[:160])
                    continue
                cand = best_pair(
                    pairs,
                    sym,
                    addresses={address.lower()},
                    min_volume=CONTRACT_MIN_VOLUME_USD,
                    min_turnover=CONTRACT_MIN_TURNOVER,
                )
                if cand and (found is None or cand["liquidity_usd"] > found["liquidity_usd"]):
                    found = {**cand, "method": "contract"}
            if found is None:
                pace.wait()
                try:
                    data = get_json(client, f"{base_url}/latest/dex/search", params={"q": sym})
                except (httpx.HTTPError, ValueError) as exc:
                    log.warning("dexscreener_search_failed", asset=sym, error=str(exc)[:160])
                    continue
                pairs = data.get("pairs") if isinstance(data, dict) else None
                cand = best_pair(pairs, sym)
                if cand:
                    found = {**cand, "method": "search"}
            if found is not None:
                out[sym] = found
    finally:
        if http is None:
            client.close()
    return out
