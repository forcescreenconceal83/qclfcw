# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Annonces officielles des exchanges (niveau "exchange", priorite 1, ADR-023).

- Binance, OKX, Bybit : annonces de listing (parseurs du sourcing satellite).
- Kraken : flux RSS de la categorie "asset listings" du blog.
- Coinbase et Kraken : nouveaux marches detectes par difference de la liste publique des marches
  avec la table `exchange_markets_seen`. Le premier passage amorce la table sans rien annoncer.
  Coinbase n'expose aucun flux d'annonces exploitable (blog en 403, Medium fige depuis 2022).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.news_sources import NewsItem, parse_feed, with_tier
from app.core.logging import get_logger
from app.models import ExchangeMarketSeen
from app.research.http import get_json
from app.satellite.sourcing import Http, ListingAnnouncement, collect_listings, parse_symbols

log = get_logger(__name__)

TIER = "exchange"
COINBASE_PRODUCTS_URL = "https://api.exchange.coinbase.com/products"
KRAKEN_PAIRS_URL = "https://api.kraken.com/0/public/AssetPairs"
EXCHANGE_FEEDS: dict[str, str] = {
    "kraken": "https://blog.kraken.com/category/product/asset-listings/feed",
}
EXCHANGE_LABELS = {"coinbase": "Coinbase", "kraken": "Kraken"}
# Codes historiques Kraken vers tickers usuels
KRAKEN_ALIASES = {"XBT": "BTC", "XDG": "DOGE"}
_SLASH_PAIR_RE = re.compile(r"\b([A-Z0-9]{2,12})/(?:USDT|USDC|USD|EUR)\b")
_KRAKEN_TITLE_RE = re.compile(r"^\s*([A-Za-z0-9]{2,12}) is (?:now )?available for trading", re.I)
_QUOTES = {"USDT", "USDC", "USD", "EUR", "BTC", "ETH"}
_NON_CRYPTO_WORDS = ("delist", "tradfi", "stock", "securities", "equity")


def extract_symbols(title: str) -> tuple[str, ...]:
    """Tickers d'un titre d'annonce : "(FOO)", "FOOUSDT", "FOO/USDT", "FOO is available for
    trading". Un retrait de cotation ou un produit actions (TradFi, bStocks, titres tokenises) ne
    rattache aucun ticker."""
    lowered = title.lower()
    if any(word in lowered for word in _NON_CRYPTO_WORDS):
        return ()
    found = list(parse_symbols(title)) + _SLASH_PAIR_RE.findall(title)
    m = _KRAKEN_TITLE_RE.match(title)
    if m:
        found.append(m.group(1).upper())
    return tuple(dict.fromkeys(s for s in found if s not in _QUOTES))


def announcement_to_item(ann: ListingAnnouncement) -> NewsItem:
    symbols = extract_symbols(ann.title) or tuple(ann.symbols)
    return with_tier(
        NewsItem(
            source=ann.exchange,
            title=ann.title,
            url=ann.url,
            published_at=ann.published_at,
            currencies=symbols,
        ),
        TIER,
    )


def collect_exchange_announcements(http: httpx.Client) -> list[NewsItem]:
    """Binance, OKX, Bybit (chaque source en panne est journalisee et ignoree)."""
    return [announcement_to_item(a) for a in collect_listings(Http(http)) if a.title and a.url]


def collect_exchange_feeds(
    http: httpx.Client, feeds: dict[str, str] | None = None
) -> list[NewsItem]:
    items: list[NewsItem] = []
    for source, url in (EXCHANGE_FEEDS if feeds is None else feeds).items():
        try:
            resp = http.get(url)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            log.warning("exchange_feed_failed", source=source, error=str(exc)[:200])
            continue
        for it in parse_feed(resp.text, source):
            items.append(with_tier(replace(it, currencies=extract_symbols(it.title)), TIER))
    return items


# --- Nouveaux marches par difference ------------------------------------------------------------


@dataclass(frozen=True)
class Market:
    symbol: str  # BASE/QUOTE normalise, cle de `exchange_markets_seen`
    base: str
    native: str  # identifiant de l'exchange, pour le titre (XYZ-USD, XYZ/USD)


def coinbase_markets(payload: Any) -> list[Market]:
    """Produits Coinbase en ligne (les produits retires sont ignores)."""
    out: list[Market] = []
    for p in payload if isinstance(payload, list) else []:
        if not isinstance(p, dict) or str(p.get("status") or "online") == "delisted":
            continue
        base = str(p.get("base_currency") or "").upper()
        quote = str(p.get("quote_currency") or "").upper()
        if base and quote:
            out.append(Market(f"{base}/{quote}", base, str(p.get("id") or f"{base}-{quote}")))
    return out


def _kraken_code(code: str) -> str:
    c = code.upper()
    return KRAKEN_ALIASES.get(c, c)


def kraken_markets(payload: Any) -> list[Market]:
    """Paires Kraken a partir de `wsname` (BASE/QUOTE), codes XBT et XDG normalises."""
    result = payload.get("result") if isinstance(payload, dict) else None
    out: list[Market] = []
    for key, p in (result or {}).items():
        if not isinstance(p, dict):
            continue
        ws = str(p.get("wsname") or "")
        if "/" not in ws:
            continue
        base_raw, quote_raw = ws.split("/", 1)
        base, quote = _kraken_code(base_raw), _kraken_code(quote_raw)
        if base and quote:
            out.append(Market(f"{base}/{quote}", base, ws or str(key)))
    return out


def diff_markets(
    exchange: str, markets: Iterable[Market], seen_symbols: set[str], now: datetime
) -> tuple[list[NewsItem], list[Market]]:
    """Pur. Renvoie (annonces, marches nouveaux). Une annonce par actif de base jamais vu ;
    une nouvelle paire d'un actif deja cote n'est pas un listing."""
    current = {m.symbol: m for m in markets}
    new = [m for s, m in sorted(current.items()) if s not in seen_symbols]
    seen_bases = {s.split("/", 1)[0] for s in seen_symbols}
    by_base: dict[str, list[Market]] = {}
    for m in new:
        if m.base not in seen_bases:
            by_base.setdefault(m.base, []).append(m)
    label = EXCHANGE_LABELS.get(exchange, exchange.capitalize())
    items: list[NewsItem] = []
    for base, ms in sorted(by_base.items()):
        natives = ", ".join(m.native for m in ms)
        items.append(
            with_tier(
                NewsItem(
                    source=exchange,
                    title=f"{label} liste {base} (nouveau marche {natives})",
                    url=_market_url(exchange, ms[0]),
                    published_at=now,
                    summary=f"Nouveau marche detecte dans la liste publique {label}.",
                    currencies=(base,),
                ),
                TIER,
            )
        )
    return items, new


def _market_url(exchange: str, market: Market) -> str:
    if exchange == "coinbase":
        return f"https://exchange.coinbase.com/trade/{market.native}"
    if exchange == "kraken":
        return f"https://pro.kraken.com/app/trade/{market.symbol.replace('/', '-').lower()}"
    return market.native


def fetch_market_lists(http: httpx.Client) -> dict[str, list[Market]]:
    """Listes publiques des marches (reseau uniquement ; une source en panne est absente)."""
    out: dict[str, list[Market]] = {}
    for exchange, url, parser in (
        ("coinbase", COINBASE_PRODUCTS_URL, coinbase_markets),
        ("kraken", KRAKEN_PAIRS_URL, kraken_markets),
    ):
        try:
            markets = parser(get_json(http, url))
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("exchange_markets_failed", exchange=exchange, error=str(exc)[:200])
            continue
        if markets:
            out[exchange] = markets
        else:
            log.warning("exchange_markets_empty", exchange=exchange)
    return out


def detect_new_markets(
    session: Session, market_lists: dict[str, list[Market]], now: datetime | None = None
) -> list[NewsItem]:
    """Compare aux marches deja vus et enregistre les nouveaux ; le 1er passage amorce sans
    annoncer."""
    ts = now or datetime.now(UTC)
    items: list[NewsItem] = []
    for exchange, markets in market_lists.items():
        seen = set(
            session.execute(
                select(ExchangeMarketSeen.symbol).where(ExchangeMarketSeen.exchange == exchange)
            ).scalars()
        )
        announced, new = diff_markets(exchange, markets, seen, ts)
        for m in new:
            session.add(ExchangeMarketSeen(exchange=exchange, symbol=m.symbol[:64], first_seen=ts))
        if not seen:
            log.info("exchange_markets_seeded", exchange=exchange, markets=len(new))
            continue
        if announced:
            log.info(
                "exchange_new_listings",
                exchange=exchange,
                assets=[i.currencies[0] for i in announced],
            )
        items.extend(announced)
    session.flush()
    return items
