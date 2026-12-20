# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Sourcing satellite : DexScreener (profils et boosts recents), CoinGecko (recently added),
annonces de listing CEX (Binance, OKX, Bybit), CryptoPanic. Une fiche par token, dedup par
(chain, contract). Chaque collecteur est tolerant : une source en panne ne bloque pas les autres.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.models import Candidate, News, utcnow

log = get_logger(__name__)

CHAIN_ALIASES = {
    "ethereum": "ethereum",
    "eth": "ethereum",
    "solana": "solana",
    "sol": "solana",
    "base": "base",
    "bsc": "bsc",
    "binance-smart-chain": "bsc",
    "arbitrum": "arbitrum",
    "arbitrum-one": "arbitrum",
    "polygon": "polygon",
    "polygon-pos": "polygon",
    "avalanche": "avalanche",
    "optimism": "optimism",
    "optimistic-ethereum": "optimism",
}


@dataclass
class TokenSheet:
    symbol: str
    name: str
    chain: str
    contract: str
    source: str
    url: str = ""
    launched_at: datetime | None = None
    market: dict[str, Any] = field(default_factory=dict)
    cex_listing: dict[str, Any] | None = None


def norm_chain(chain: str) -> str:
    c = chain.lower().strip()
    return CHAIN_ALIASES.get(c, c)


class Http:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(
            timeout=10.0, headers={"User-Agent": "crypto-platform/0.1 (paper research)"}
        )

    def get_json(self, url: str, **kwargs: Any) -> Any:
        r = self._client.get(url, **kwargs)
        r.raise_for_status()
        return r.json()


# --- DexScreener -----------------------------------------------------------------------------


def dexscreener_pairs_to_sheet(
    token_addr: str, chain: str, pairs: list[dict[str, Any]]
) -> TokenSheet | None:
    """Agrege les paires d'un token : liquidite totale, volume 24 h, plus ancienne creation."""
    if not pairs:
        return None
    best = max(pairs, key=lambda p: float((p.get("liquidity") or {}).get("usd") or 0.0))
    base = best.get("baseToken") or {}
    liquidity = sum(float((p.get("liquidity") or {}).get("usd") or 0.0) for p in pairs)
    volume = sum(float((p.get("volume") or {}).get("h24") or 0.0) for p in pairs)
    created = [int(p["pairCreatedAt"]) for p in pairs if p.get("pairCreatedAt")]
    launched = datetime.fromtimestamp(min(created) / 1000, tz=UTC) if created else None
    return TokenSheet(
        symbol=str(base.get("symbol") or "?").upper()[:32],
        name=str(base.get("name") or "")[:128],
        chain=norm_chain(str(best.get("chainId") or chain)),
        contract=token_addr,
        source="dexscreener",
        url=str(best.get("url") or ""),
        launched_at=launched,
        market={
            "liquidity_usd": liquidity,
            "volume_24h_usd": volume,
            "price_usd": float(best.get("priceUsd") or 0.0) or None,
            "fdv_usd": float(best.get("fdv") or 0.0) or None,
            "pair_address": best.get("pairAddress"),
            "dex": best.get("dexId"),
            "pairs": len(pairs),
            "url": best.get("url"),
        },
    )


def collect_dexscreener(http: Http, settings: Settings, limit: int = 60) -> list[TokenSheet]:
    base = settings.dexscreener_api_url.rstrip("/")
    addrs: dict[str, set[str]] = {}
    for path in ("/token-profiles/latest/v1", "/token-boosts/latest/v1"):
        try:
            rows = http.get_json(f"{base}{path}")
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("dexscreener_failed", path=path, error=str(exc))
            continue
        for r in rows if isinstance(rows, list) else []:
            chain = norm_chain(str(r.get("chainId") or ""))
            addr = str(r.get("tokenAddress") or "")
            if chain and addr:
                addrs.setdefault(chain, set()).add(addr)
    sheets: list[TokenSheet] = []
    for chain, addr_set in addrs.items():
        batch = sorted(addr_set)[:limit]
        for i in range(0, len(batch), 30):
            chunk = batch[i : i + 30]
            try:
                pairs = http.get_json(f"{base}/tokens/v1/{chain}/{','.join(chunk)}")
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("dexscreener_tokens_failed", chain=chain, error=str(exc))
                continue
            by_token: dict[str, list[dict[str, Any]]] = {}
            for p in pairs if isinstance(pairs, list) else []:
                t = str((p.get("baseToken") or {}).get("address") or "")
                if t:
                    by_token.setdefault(t.lower(), []).append(p)
            for addr in chunk:
                sheet = dexscreener_pairs_to_sheet(addr, chain, by_token.get(addr.lower(), []))
                if sheet is not None:
                    sheets.append(sheet)
    return sheets


# --- CoinGecko ---------------------------------------------------------------------------------


def collect_coingecko(http: Http, settings: Settings) -> list[TokenSheet]:
    """Recently added : endpoint /coins/list/new (peut exiger une cle ; degrade en silence)."""
    base = settings.coingecko_api_url.rstrip("/")
    headers = (
        {"x-cg-demo-api-key": settings.coingecko_api_key} if settings.coingecko_api_key else {}
    )
    try:
        rows = http.get_json(f"{base}/coins/list/new", headers=headers)
    except (httpx.HTTPError, ValueError) as exc:
        log.info("coingecko_unavailable", error=str(exc)[:120])
        return []
    sheets: list[TokenSheet] = []
    for r in rows if isinstance(rows, list) else []:
        cid = str(r.get("id") or "")
        if not cid:
            continue
        try:
            coin = http.get_json(
                f"{base}/coins/{cid}",
                params={"localization": "false", "tickers": "false", "community_data": "false"},
                headers=headers,
            )
        except (httpx.HTTPError, ValueError):
            continue
        platforms: dict[str, str] = coin.get("platforms") or {}
        for plat, addr in platforms.items():
            if not addr:
                continue
            md = coin.get("market_data") or {}
            sheets.append(
                TokenSheet(
                    symbol=str(coin.get("symbol") or "").upper()[:32],
                    name=str(coin.get("name") or "")[:128],
                    chain=norm_chain(plat),
                    contract=str(addr),
                    source="coingecko",
                    url=f"https://www.coingecko.com/en/coins/{cid}",
                    market={
                        "price_usd": ((md.get("current_price") or {}).get("usd")),
                        "volume_24h_usd": ((md.get("total_volume") or {}).get("usd")),
                        "fdv_usd": ((md.get("fully_diluted_valuation") or {}).get("usd")),
                        "url": f"https://www.coingecko.com/en/coins/{cid}",
                    },
                )
            )
            break
    return sheets


# --- Annonces de listing CEX ---

SYMBOL_RE = re.compile(r"\(([A-Z0-9]{2,12})\)")
PAIR_RE = re.compile(r"\b([A-Z0-9]{2,12})(?:USDT|USDC|USD)\b")
TIER12 = {"binance", "okx", "bybit", "coinbase", "kraken", "kucoin", "gate", "bitget"}


@dataclass(frozen=True)
class ListingAnnouncement:
    exchange: str
    title: str
    url: str
    published_at: datetime
    symbols: tuple[str, ...]


def parse_symbols(title: str) -> tuple[str, ...]:
    """Symboles cites dans un titre : "(FOO)" ou "FOOUSDT" (Bybit, OKX)."""
    found = SYMBOL_RE.findall(title) + PAIR_RE.findall(title)
    return tuple(dict.fromkeys(s for s in found if s not in {"USDT", "USDC", "USD", "BTC", "ETH"}))


def collect_listings(http: Http) -> list[ListingAnnouncement]:
    out: list[ListingAnnouncement] = []
    sources: list[tuple[str, str, Callable[[Any], list[ListingAnnouncement]]]] = [
        (
            "binance",
            "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query"
            "?type=1&pageNo=1&pageSize=20&catalogId=48",
            _parse_binance,
        ),
        (
            "okx",
            "https://www.okx.com/api/v5/support/announcements?annType=announcements-new-listings",
            _parse_okx,
        ),
        (
            "bybit",
            "https://api.bybit.com/v5/announcements/index?locale=en-US&type=new_crypto&limit=20",
            _parse_bybit,
        ),
    ]
    for name, url, parser in sources:
        try:
            out.extend(parser(http.get_json(url)))
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.warning("listing_source_failed", exchange=name, error=str(exc)[:160])
    return out


def _parse_binance(data: Any) -> list[ListingAnnouncement]:
    out = []
    for cat in (data.get("data") or {}).get("catalogs") or []:
        for a in cat.get("articles") or []:
            title = str(a.get("title") or "")
            out.append(
                ListingAnnouncement(
                    "binance",
                    title,
                    f"https://www.binance.com/en/support/announcement/{a.get('code')}",
                    datetime.fromtimestamp(int(a.get("releaseDate") or 0) / 1000, tz=UTC),
                    parse_symbols(title),
                )
            )
    return out


def _parse_okx(data: Any) -> list[ListingAnnouncement]:
    out = []
    for block in data.get("data") or []:
        for a in block.get("details") or []:
            title = str(a.get("title") or "")
            out.append(
                ListingAnnouncement(
                    "okx",
                    title,
                    str(a.get("url") or ""),
                    datetime.fromtimestamp(int(a.get("pTime") or 0) / 1000, tz=UTC),
                    parse_symbols(title),
                )
            )
    return out


def _parse_bybit(data: Any) -> list[ListingAnnouncement]:
    out = []
    for a in (data.get("result") or {}).get("list") or []:
        title = str(a.get("title") or "")
        out.append(
            ListingAnnouncement(
                "bybit",
                title,
                str(a.get("url") or ""),
                datetime.fromtimestamp(int(a.get("dateTimestamp") or 0) / 1000, tz=UTC),
                parse_symbols(title),
            )
        )
    return out


# --- CryptoPanic (news, pas de contrat : alimente `news` et les annonces) ----------------------


def collect_cryptopanic(http: Http, settings: Settings) -> list[ListingAnnouncement]:
    if not settings.cryptopanic_api_key:
        return []
    try:
        data = http.get_json(
            "https://cryptopanic.com/api/v1/posts/",
            params={"auth_token": settings.cryptopanic_api_key, "filter": "hot", "public": "true"},
        )
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("cryptopanic_failed", error=str(exc)[:160])
        return []
    out = []
    for p in data.get("results") or []:
        title = str(p.get("title") or "")
        if "list" not in title.lower():
            continue
        syms = tuple(str(c.get("code")) for c in p.get("currencies") or [] if c.get("code"))
        out.append(
            ListingAnnouncement(
                "cryptopanic",
                title,
                str(p.get("url") or ""),
                datetime.fromisoformat(str(p.get("published_at")).replace("Z", "+00:00")),
                syms,
            )
        )
    return out


# --- Persistance ---


def news_hash(url: str, title: str) -> str:
    return hashlib.sha256(f"{url}|{title}".encode()).hexdigest()


def store_announcements(session: Session, anns: list[ListingAnnouncement]) -> int:
    existing = set(session.execute(select(News.hash)).scalars())
    n = 0
    for a in anns:
        h = news_hash(a.url, a.title)
        if h in existing:
            continue
        session.add(
            News(
                source=a.exchange,
                url=a.url[:512],
                title=a.title[:512],
                published_at=a.published_at,
                hash=h,
            )
        )
        existing.add(h)
        n += 1
    return n


def upsert_sheets(
    session: Session, sheets: list[TokenSheet], anns: list[ListingAnnouncement]
) -> dict[str, int]:
    by_symbol: dict[str, ListingAnnouncement] = {}
    for a in anns:
        if a.exchange in TIER12:
            for s in a.symbols:
                prev = by_symbol.get(s)
                if prev is None or a.published_at > prev.published_at:
                    by_symbol[s] = a
    created = updated = 0
    for sh in sheets:
        row = session.execute(
            select(Candidate).where(Candidate.chain == sh.chain, Candidate.contract == sh.contract)
        ).scalar_one_or_none()
        ann = by_symbol.get(sh.symbol)
        market = dict(sh.market)
        if ann is not None:
            market["cex_listing"] = {
                "exchange": ann.exchange,
                "title": ann.title,
                "url": ann.url,
                "published_at": ann.published_at.isoformat(),
            }
        if row is None:
            session.add(
                Candidate(
                    token=sh.symbol,
                    name=sh.name,
                    chain=sh.chain,
                    contract=sh.contract,
                    source=sh.source,
                    sources_json=json.dumps([sh.source]),
                    launched_at=sh.launched_at,
                    market_json=json.dumps(market, default=str),
                    status="sourced",
                )
            )
            created += 1
        else:
            sources = set(json.loads(row.sources_json or "[]"))
            sources.add(sh.source)
            row.sources_json = json.dumps(sorted(sources))
            old = json.loads(row.market_json or "{}")
            old.update({k: v for k, v in market.items() if v is not None})
            row.market_json = json.dumps(old, default=str)
            if sh.launched_at and not row.launched_at:
                row.launched_at = sh.launched_at
            row.updated_at = utcnow()
            updated += 1
    return {"created": created, "updated": updated}


def run_sourcing(
    session: Session, settings: Settings | None = None, http: Http | None = None
) -> dict[str, int]:
    s = settings or get_settings()
    h = http or Http()
    sheets = collect_dexscreener(h, s) + collect_coingecko(h, s)
    anns = collect_listings(h) + collect_cryptopanic(h, s)
    report = upsert_sheets(session, sheets, anns)
    report["news"] = store_announcements(session, anns)
    report["sheets"] = len(sheets)
    report["announcements"] = len(anns)
    log.info("sourcing_done", **report)
    return report
