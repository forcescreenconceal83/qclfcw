# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Stockage des donnees par actif et assemblage du contrat `AssetResearch` (ADR-023).

`merge_asset_research` est pur et teste ; les fonctions a session lisent `research_asset_data`
et `news` puis l'appellent.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import News, ResearchAssetData
from app.research.http import to_float
from app.research.types import AssetResearch

SRC_DEFILLAMA_PROTOCOLS = "defillama_protocols"
SRC_DEFILLAMA_FEES = "defillama_fees"
SRC_DEFILLAMA_UNLOCKS = "defillama_unlocks"
SRC_COINGECKO_MARKETS = "coingecko_markets"
SRC_COINGECKO_DEVELOPER = "coingecko_developer"
SRC_DEXSCREENER = "dexscreener"
SRC_EXCHANGE = "exchange_announcements"
SRC_CRYPTOPANIC = "cryptopanic"

LISTINGS_WINDOW = timedelta(days=30)
VOTES_WINDOW = timedelta(hours=48)


@dataclass(frozen=True)
class SourceRow:
    ts: datetime
    data: dict[str, Any]


def save_source_data(
    session: Session,
    source: str,
    data_by_asset: dict[str, dict[str, Any]],
    now: datetime | None = None,
) -> int:
    """Upsert (actif, source) : une ligne par actif, remplacee a chaque rafraichissement."""
    ts = now or datetime.now(UTC)
    clean = {a.strip().upper()[:32]: d for a, d in data_by_asset.items() if a and a.strip()}
    if not clean:
        return 0
    existing = {
        r.asset: r
        for r in session.execute(
            select(ResearchAssetData).where(ResearchAssetData.source == source)
        ).scalars()
    }
    for asset, data in clean.items():
        payload = json.dumps(data, default=str, sort_keys=True)
        row = existing.get(asset)
        if row is None:
            session.add(ResearchAssetData(asset=asset, source=source, ts=ts, data_json=payload))
        else:
            row.ts = ts
            row.data_json = payload
    session.flush()
    return len(clean)


def load_source_rows(session: Session, assets: list[str]) -> dict[str, dict[str, SourceRow]]:
    """actif -> source -> derniere ligne."""
    wanted = sorted({a.upper() for a in assets if a})
    out: dict[str, dict[str, SourceRow]] = {}
    if not wanted:
        return out
    rows = session.execute(
        select(ResearchAssetData).where(ResearchAssetData.asset.in_(wanted))
    ).scalars()
    for r in rows:
        try:
            data = json.loads(r.data_json or "{}")
        except ValueError:
            continue
        if isinstance(data, dict):
            out.setdefault(r.asset, {})[r.source] = SourceRow(r.ts, data)
    return out


def source_timestamps(session: Session, source: str) -> dict[str, datetime]:
    return {
        asset: ts
        for asset, ts in session.execute(
            select(ResearchAssetData.asset, ResearchAssetData.ts).where(
                ResearchAssetData.source == source
            )
        ).all()
    }


def _currencies(row: News) -> set[str]:
    try:
        raw = json.loads(row.currencies_json or "[]")
    except ValueError:
        return set()
    return {str(c).upper() for c in raw} if isinstance(raw, list) else set()


def exchange_listings(
    session: Session, assets: list[str], now: datetime
) -> dict[str, tuple[str, ...]]:
    """Exchanges (niveau "exchange") ayant annonce l'actif sur 30 jours."""
    wanted = {a.upper() for a in assets}
    rows = session.execute(
        select(News).where(
            News.tier == "exchange",
            News.published_at >= now - LISTINGS_WINDOW,
            News.published_at <= now,
        )
    ).scalars()
    found: dict[str, set[str]] = {}
    for r in rows:
        for c in _currencies(r) & wanted:
            found.setdefault(c, set()).add(r.source)
    return {a: tuple(sorted(s)) for a, s in found.items()}


def cryptopanic_votes(
    session: Session, assets: list[str], now: datetime
) -> dict[str, tuple[int, int, int]]:
    """Somme des votes (bullish, bearish, nombre de posts) des posts CryptoPanic sur 48 h."""
    wanted = {a.upper() for a in assets}
    rows = session.execute(
        select(News).where(
            News.tier == "aggregator",
            News.published_at >= now - VOTES_WINDOW,
            News.published_at <= now,
        )
    ).scalars()
    out: dict[str, tuple[int, int, int]] = {}
    for r in rows:
        try:
            votes = json.loads(r.votes_json or "{}")
        except ValueError:
            votes = {}
        if not isinstance(votes, dict):
            votes = {}
        bull = int(to_float(votes.get("bullish")) or 0)
        bear = int(to_float(votes.get("bearish")) or 0)
        for c in _currencies(r) & wanted:
            b0, s0, n0 = out.get(c, (0, 0, 0))
            out[c] = (b0 + bull, s0 + bear, n0 + 1)
    return out


def _same_coin(defillama_gecko: Any, coingecko_id: str | None) -> bool | None:
    """True / False si les deux identifiants sont connus, None sinon (rattachement par symbole)."""
    if not defillama_gecko or not coingecko_id:
        return None
    return str(defillama_gecko) == coingecko_id


def _int_or_none(value: Any) -> int | None:
    v = to_float(value)
    return int(v) if v is not None else None


def merge_asset_research(
    asset: str,
    rows: dict[str, SourceRow],
    listings: tuple[str, ...] = (),
    votes: tuple[int, int, int] = (0, 0, 0),
) -> AssetResearch:
    """Pur. Assemble les dernieres donnees par source en un `AssetResearch`.

    Garde-fou de collision de symbole : une donnee DefiLlama dont le gecko_id differe de l'id
    CoinGecko retenu pour le ticker est ecartee (extra["rejected"]).
    """
    extra: dict[str, object] = {}
    rejected: list[str] = []
    used: dict[str, SourceRow] = {}

    market = rows.get(SRC_COINGECKO_MARKETS)
    m = market.data if market else {}
    if market and m:
        used[SRC_COINGECKO_MARKETS] = market
    dev_row = rows.get(SRC_COINGECKO_DEVELOPER)
    dev = dev_row.data if dev_row else {}
    coingecko_id = str(m.get("id")) if m.get("id") else (str(dev["id"]) if dev.get("id") else None)
    if dev.get("id") and coingecko_id and dev.get("id") != coingecko_id:
        rejected.append(SRC_COINGECKO_DEVELOPER)
        dev = {}

    def defillama(source: str, fallback_gecko: Any = None) -> dict[str, Any]:
        row = rows.get(source)
        if row is None or not row.data:
            return {}
        match = _same_coin(row.data.get("gecko_id") or fallback_gecko, coingecko_id)
        if match is False:
            rejected.append(source)
            return {}
        extra[f"{source}_match"] = "gecko_id" if match else "symbol"
        used[source] = row
        return row.data

    protocols = defillama(SRC_DEFILLAMA_PROTOCOLS)
    fees = defillama(SRC_DEFILLAMA_FEES, protocols.get("gecko_id"))
    if SRC_DEFILLAMA_PROTOCOLS in rejected and fees:
        rejected.append(SRC_DEFILLAMA_FEES)  # fees rattachees au meme groupe de protocoles
        used.pop(SRC_DEFILLAMA_FEES, None)
        fees = {}
    unlocks = defillama(SRC_DEFILLAMA_UNLOCKS)
    if dev_row is not None and dev:
        used[SRC_COINGECKO_DEVELOPER] = dev_row
    dex_row = rows.get(SRC_DEXSCREENER)
    dex = dex_row.data if dex_row else {}
    if dex_row and dex:
        used[SRC_DEXSCREENER] = dex_row

    if protocols:
        extra.update(
            {
                "tvl_change_1d": protocols.get("tvl_change_1d"),
                "tvl_change_7d": protocols.get("tvl_change_7d"),
                "defillama_category": protocols.get("category"),
                "defillama_protocols": protocols.get("protocols"),
            }
        )
    if dex:
        extra.update(
            {
                "dex_volume_24h_usd": dex.get("volume_24h_usd"),
                "dex_pair_url": dex.get("pair_url"),
                "dex_method": dex.get("method"),
            }
        )
    if dev and dev.get("developer_data_available") is False:
        extra["developer_data_available"] = False
    if rejected:
        extra["rejected"] = sorted(set(rejected))
    bull, bear, n_posts = votes
    if n_posts:
        extra["cryptopanic_posts_48h"] = n_posts

    sources = list(used)
    if listings:
        sources.append(SRC_EXCHANGE)
    if n_posts:
        sources.append(SRC_CRYPTOPANIC)
    extra["source_ts"] = {k: v.ts.isoformat() for k, v in used.items()}

    return AssetResearch(
        asset=asset.upper(),
        name=str(m.get("name") or protocols.get("name") or unlocks.get("name") or ""),
        coingecko_id=coingecko_id
        or (str(protocols["gecko_id"]) if protocols.get("gecko_id") else None)
        or (str(unlocks["gecko_id"]) if unlocks.get("gecko_id") else None),
        market_cap_usd=to_float(m.get("market_cap")),
        market_cap_rank=_int_or_none(m.get("market_cap_rank")),
        price_change_30d=to_float(m.get("price_change_30d")),
        tvl_usd=to_float(protocols.get("tvl_usd")),
        tvl_change_30d=to_float(protocols.get("tvl_change_30d")),
        fees_30d_usd=to_float(fees.get("fees_30d_usd")),
        fees_change_30d=to_float(fees.get("fees_change_30d")),
        dev_commits_4w=_int_or_none(dev.get("commit_count_4_weeks")),
        unlock_known=bool(unlocks),
        unlock_next_30d_pct=to_float(unlocks.get("unlock_next_30d_pct")),
        listings_30d=tuple(listings),
        cryptopanic_bullish=bull,
        cryptopanic_bearish=bear,
        dex_liquidity_usd=to_float(dex.get("liquidity_usd")),
        sources=tuple(sources),
        updated_at=max((r.ts for r in used.values()), default=None),
        extra=extra,
    )


def latest_asset_research(
    session: Session, assets: list[str], now: datetime | None = None
) -> dict[str, AssetResearch]:
    ts = now or datetime.now(UTC)
    wanted = sorted({a.strip().upper() for a in assets if a and a.strip()})
    rows = load_source_rows(session, wanted)
    listings = exchange_listings(session, wanted, ts)
    votes = cryptopanic_votes(session, wanted, ts)
    return {
        a: merge_asset_research(a, rows.get(a, {}), listings.get(a, ()), votes.get(a, (0, 0, 0)))
        for a in wanted
    }
