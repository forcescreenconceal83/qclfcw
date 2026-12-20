# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Fabrique ccxt et selection de l'univers de paires. Cles optionnelles (lecture publique)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import ccxt

from app.core.config import Settings, get_settings

STABLE_BASES = {"USDT", "USDC", "DAI", "TUSD", "USDE", "FDUSD", "BUSD", "USD1", "PYUSD", "USDD"}


def make_exchange(settings: Settings | None = None, *, with_keys: bool = False) -> Any:
    s = settings or get_settings()
    cls = getattr(ccxt, s.exchange)
    cfg: dict[str, Any] = {"enableRateLimit": True}
    if with_keys and s.exchange_api_key:
        cfg["apiKey"] = s.exchange_api_key
        cfg["secret"] = s.exchange_api_secret
        if s.exchange_api_passphrase:
            cfg["password"] = s.exchange_api_passphrase
    return cls(cfg)


def perp_symbol(base: str, quote: str = "USDT") -> str:
    return f"{base}/{quote}:{quote}"


def spot_symbol(base: str, quote: str = "USDT") -> str:
    return f"{base}/{quote}"


def funding_interval_hours(market: dict[str, Any], default: float = 8.0) -> float:
    info = market.get("info") or {}
    raw = info.get("fundingInterval") or info.get("fundingIntervalHours")
    if raw is None:
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return default
    # Bybit exprime l'intervalle en minutes
    return val / 60.0 if val > 24 else val


def top_perp_pairs(
    exchange: Any, n: int = 20, *, min_history_days: int = 730, quote: str = "USDT"
) -> list[dict[str, Any]]:
    """Top n perps lineaires par volume 24 h, hors stablecoins, avec spot actif et historique.

    Retourne des dicts {base, perp, spot, funding_interval_hours, quote_volume}.
    """
    markets = exchange.load_markets()
    cutoff = datetime.now(UTC) - timedelta(days=min_history_days)
    perps: list[dict[str, Any]] = []
    for m in markets.values():
        if not (m.get("swap") and m.get("linear") and m.get("active")):
            continue
        if m.get("quote") != quote or m.get("base") in STABLE_BASES:
            continue
        spot = spot_symbol(m["base"], quote)
        if spot not in markets or not markets[spot].get("active"):
            continue
        launch = (m.get("info") or {}).get("launchTime")
        if launch:
            try:
                launched = datetime.fromtimestamp(int(launch) / 1000, tz=UTC)
                if launched > cutoff:
                    continue
            except (TypeError, ValueError):
                pass
        perps.append(m)
    symbols = [m["symbol"] for m in perps]
    tickers: dict[str, Any] = {}
    for i in range(0, len(symbols), 200):
        tickers.update(exchange.fetch_tickers(symbols[i : i + 200]))
    ranked = sorted(perps, key=lambda m: tickers.get(m["symbol"], {}).get("quoteVolume") or 0.0)
    ranked.reverse()
    out: list[dict[str, Any]] = []
    for m in ranked[:n]:
        out.append(
            {
                "base": m["base"],
                "perp": m["symbol"],
                "spot": spot_symbol(m["base"], quote),
                "funding_interval_hours": funding_interval_hours(m),
                "quote_volume": tickers.get(m["symbol"], {}).get("quoteVolume") or 0.0,
            }
        )
    return out
