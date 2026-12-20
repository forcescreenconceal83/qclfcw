# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Flux RSS / Atom publics de news crypto et rattachement aux actifs (ADR-022).

Parsing avec la bibliotheque standard (aucune dependance). Pas de LLM ici : collecte et
rattachement mecaniques ; le score de sentiment est fait par `agents/revolutx_news.py`.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models import News
from app.research.types import TIER_PRIORITY

log = get_logger(__name__)

FEEDS: dict[str, str] = {
    "coindesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "cointelegraph": "https://cointelegraph.com/rss",
    "decrypt": "https://decrypt.co/feed",
    "bitcoinmagazine": "https://bitcoinmagazine.com/.rss/full/",
    "thedefiant": "https://thedefiant.io/api/feed",
    "theblock": "https://www.theblock.co/rss.xml",
    "cryptopotato": "https://cryptopotato.com/feed/",
    # Newsletters (ADR-023). Echecs du sondage : The Daily Gwei (substack fige depuis 2022),
    # Milk Road (aucun flux RSS), The Block Daily (pas de flux distinct du flux media).
    "bankless": "https://www.bankless.com/rss/feed",
}
# Niveau de confiance de chaque flux (ADR-023) ; un flux absent n'a pas de niveau.
FEED_TIERS: dict[str, str] = {
    "coindesk": "media",
    "cointelegraph": "media",
    "decrypt": "media",
    "bitcoinmagazine": "media",
    "thedefiant": "media",
    "theblock": "media",
    "cryptopotato": "media",
    "bankless": "newsletter",
}
USER_AGENT = "Mozilla/5.0 (crypto-platform news reader)"
_TAG_RE = re.compile(r"<[^>]+>")
_ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass(frozen=True)
class NewsItem:
    source: str
    title: str
    url: str
    published_at: datetime
    summary: str = ""
    tier: str | None = None  # niveau de confiance (TIER_PRIORITY)
    priority: int | None = None
    currencies: tuple[str, ...] = ()  # tickers rattaches par la source (majuscules)
    votes: dict[str, int] | None = None  # ex. {"bullish": 3, "bearish": 1, "important": 0}


def with_tier(item: NewsItem, tier: str | None) -> NewsItem:
    """Copie de l'item avec le niveau et la priorite correspondante."""
    if tier is None:
        return item
    return replace(item, tier=tier, priority=TIER_PRIORITY.get(tier))


def feeds_for_tier(tier: str) -> dict[str, str]:
    return {name: url for name, url in FEEDS.items() if FEED_TIERS.get(name) == tier}


def _text(value: str | None, limit: int) -> str:
    raw = html.unescape(_TAG_RE.sub(" ", value or ""))
    return re.sub(r"\s+", " ", raw).strip()[:limit]


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    v = value.strip()
    try:
        dt = parsedate_to_datetime(v)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def parse_feed(xml_text: str, source: str) -> list[NewsItem]:
    """Items RSS 2.0 ou entrees Atom. Les elements sans titre, lien ou date sont ignores."""
    try:
        root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return []
    out: list[NewsItem] = []
    for item in root.iter("item"):
        title = _text(item.findtext("title"), 512)
        link = (item.findtext("link") or "").strip()
        published = _date(
            item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date")
        )
        if title and link and published:
            out.append(
                NewsItem(source, title, link, published, _text(item.findtext("description"), 400))
            )
    for entry in root.iter(f"{_ATOM}entry"):
        title = _text(entry.findtext(f"{_ATOM}title"), 512)
        link_el = entry.find(f"{_ATOM}link")
        link = (link_el.get("href") if link_el is not None else "") or ""
        published = _date(entry.findtext(f"{_ATOM}published") or entry.findtext(f"{_ATOM}updated"))
        summary = entry.findtext(f"{_ATOM}summary") or entry.findtext(f"{_ATOM}content")
        if title and link and published:
            out.append(NewsItem(source, title, link, published, _text(summary, 400)))
    return out


def match_assets(text: str, names: dict[str, str]) -> set[str]:
    """Actifs cites : ticker en majuscules et mot entier (3 caracteres ou plus), ou nom complet."""
    found: set[str] = set()
    for symbol, name in names.items():
        if len(symbol) >= 3 and re.search(
            rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])", text
        ):
            found.add(symbol)
            continue
        if name and len(name) >= 3 and re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE):
            found.add(symbol)
    return found


def news_hash(url: str, title: str) -> str:
    return hashlib.sha256(f"{url}|{title}".encode()).hexdigest()


def collect_rss(
    client: httpx.Client | None = None,
    feeds: dict[str, str] | None = None,
    tiers: dict[str, str] | None = None,
) -> list[NewsItem]:
    """Items des flux (tous par defaut), marques du niveau de confiance de leur flux."""
    http = client or httpx.Client(
        timeout=15.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
    )
    tier_map = FEED_TIERS if tiers is None else tiers
    items: list[NewsItem] = []
    try:
        for source, url in (FEEDS if feeds is None else feeds).items():
            try:
                resp = http.get(url)
                resp.raise_for_status()
                tier = tier_map.get(source)
                items.extend(with_tier(i, tier) for i in parse_feed(resp.text, source))
            except httpx.HTTPError as exc:
                log.warning("rss_failed", source=source, error=str(exc)[:200])
    finally:
        if client is None:
            http.close()
    return items


def _currencies_json(item: NewsItem) -> str | None:
    if not item.currencies:
        return None
    return json.dumps(sorted({c.upper() for c in item.currencies}))


def store_news(session: Session, items: list[NewsItem]) -> int:
    """Insere les news nouvelles (dedoublonnees par hash) et renvoie leur nombre.

    Une news deja presente sans niveau (ex. annonce stockee par le sourcing satellite) recoit le
    niveau, la priorite et les tickers ; les votes sont mis a jour a chaque passage.
    """
    hashes = {news_hash(i.url, i.title) for i in items}
    existing: dict[str, News] = (
        {r.hash: r for r in session.execute(select(News).where(News.hash.in_(hashes))).scalars()}
        if hashes
        else {}
    )
    n = 0
    for i in items:
        h = news_hash(i.url, i.title)
        currencies = _currencies_json(i)
        votes = json.dumps(i.votes, sort_keys=True) if i.votes is not None else None
        row = existing.get(h)
        if row is not None:
            if row.tier is None and i.tier is not None:
                row.tier = i.tier
                row.priority = i.priority
            if row.currencies_json is None and currencies is not None:
                row.currencies_json = currencies
            if votes is not None:
                row.votes_json = votes
            continue
        row = News(
            source=i.source[:32],
            url=i.url[:512],
            title=i.title[:512],
            summary=i.summary or None,
            published_at=i.published_at,
            hash=h,
            tier=i.tier,
            priority=i.priority,
            currencies_json=currencies,
            votes_json=votes,
        )
        session.add(row)
        existing[h] = row
        n += 1
    session.flush()
    return n
