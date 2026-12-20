# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""CryptoPanic (niveau "aggregator", priorite 2, ADR-023) : news avec tickers et votes.

API a cle (gratuite, saisie dans Configuration). Deux formes de reponse sont acceptees :
- v2 (`/api/developer/v2/posts/`) : `instruments[].code`, `original_url`, `votes` ;
- v1 historique (`/api/v1/posts/`) : `currencies[].code`, `url`, `domain`, `votes`.
Les votes `positive` / `negative` / `important` sont normalises en bullish / bearish / important.
Sans cle : aucune requete, liste vide (journalise une seule fois).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from app.agents.news_sources import NewsItem, with_tier
from app.core.config import Settings
from app.core.logging import get_logger
from app.research.http import default_client, get_json, to_float

log = get_logger(__name__)

TIER = "aggregator"
SOURCE = "cryptopanic"
API_URLS = (
    "https://cryptopanic.com/api/developer/v2/posts/",
    "https://cryptopanic.com/api/v1/posts/",
)
_state = {"warned_no_key": False}


def _int(value: Any) -> int:
    v = to_float(value)
    return max(int(v), 0) if v is not None else 0


def normalize_votes(raw: Any) -> dict[str, int]:
    """Votes CryptoPanic vers {"bullish", "bearish", "important"} (entiers >= 0)."""
    votes = raw if isinstance(raw, dict) else {}
    return {
        "bullish": _int(votes.get("positive", votes.get("bullish"))),
        "bearish": _int(votes.get("negative", votes.get("bearish"))),
        "important": _int(votes.get("important")),
    }


def _date(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _codes(post: dict[str, Any]) -> tuple[str, ...]:
    raw = post.get("instruments")
    if not isinstance(raw, list):
        raw = post.get("currencies")
    codes: list[str] = []
    for c in raw if isinstance(raw, list) else []:
        code = str((c.get("code") if isinstance(c, dict) else c) or "").strip().upper()
        if code and len(code) <= 16:
            codes.append(code)
    return tuple(dict.fromkeys(codes))


def parse_posts(data: Any) -> list[NewsItem]:
    """Posts CryptoPanic (v1 ou v2) vers NewsItem. Sans titre, lien ou date : ignore."""
    results = data.get("results") if isinstance(data, dict) else None
    out: list[NewsItem] = []
    for post in results if isinstance(results, list) else []:
        if not isinstance(post, dict):
            continue
        title = str(post.get("title") or "").strip()
        url = str(post.get("original_url") or post.get("url") or "").strip()
        published = _date(post.get("published_at") or post.get("created_at"))
        if not (title and url and published):
            continue
        out.append(
            with_tier(
                NewsItem(
                    source=SOURCE,
                    title=title[:512],
                    url=url,
                    published_at=published,
                    summary=str(post.get("description") or "")[:400],
                    currencies=_codes(post),
                    votes=normalize_votes(post.get("votes")),
                ),
                TIER,
            )
        )
    return out


def collect_cryptopanic_news(
    settings: Settings,
    http: httpx.Client | None = None,
    currencies: list[str] | None = None,
    api_urls: tuple[str, ...] = API_URLS,
) -> list[NewsItem]:
    """Derniers posts publics. Essaie l'API v2 puis l'API v1 si la premiere est introuvable."""
    key = settings.cryptopanic_api_key
    if not key:
        if not _state["warned_no_key"]:
            log.info("cryptopanic_no_key")
            _state["warned_no_key"] = True
        return []
    params: dict[str, str] = {"auth_token": key, "public": "true", "kind": "news"}
    if currencies:
        params["currencies"] = ",".join(sorted({c.upper() for c in currencies})[:50])
    client = http or default_client()
    try:
        for url in api_urls:
            try:
                return parse_posts(get_json(client, url, params=params))
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                # Jamais la cle dans les logs : seul le code HTTP est journalise.
                log.warning("cryptopanic_failed", endpoint=url, status=status)
                if status not in (404, 410):
                    return []
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("cryptopanic_failed", endpoint=url, error=type(exc).__name__)
                return []
        return []
    finally:
        if http is None:
            client.close()
