# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Orchestration des collecteurs de recherche (ADR-023).

Deux phases par job : reseau d'abord (aucune ecriture en base pendant les appels HTTP, pour ne
pas tenir le verrou d'ecriture SQLite), puis ecritures groupees. Chaque source est isolee : une
source en panne est journalisee et n'empeche pas les autres. Aucun LLM ici.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.agents.news_sources import NewsItem, collect_rss, feeds_for_tier, store_news
from app.core.config import Settings
from app.core.logging import get_logger
from app.research import coingecko, defillama, dexscreener
from app.research.cryptopanic import collect_cryptopanic_news
from app.research.exchanges import (
    Market,
    collect_exchange_announcements,
    collect_exchange_feeds,
    detect_new_markets,
    fetch_market_lists,
)
from app.research.http import Throttle, default_client
from app.research.store import (
    SRC_COINGECKO_DEVELOPER,
    SRC_COINGECKO_MARKETS,
    SRC_DEFILLAMA_FEES,
    SRC_DEFILLAMA_PROTOCOLS,
    SRC_DEFILLAMA_UNLOCKS,
    SRC_DEXSCREENER,
    load_source_rows,
    save_source_data,
    source_timestamps,
)

log = get_logger(__name__)

MAX_DEVELOPER_PER_RUN = 20
MAX_DEX_PER_RUN = 20


def _guard[T](report: dict[str, Any], name: str, fn: Callable[[], T], default: T) -> T:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - une source ne doit jamais casser les autres
        log.warning("research_source_failed", source=name, error=str(exc)[:200])
        report["errors"][name] = type(exc).__name__
        return default


def collect_news(
    session: Session,
    settings: Settings,
    http: httpx.Client | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Collecte toutes les news par ordre de priorite (exchange, aggregator, media, newsletter)
    et les stocke avec leur niveau. Renvoie un rapport de comptage."""
    ts = now or datetime.now(UTC)
    client = http or default_client()
    report: dict[str, Any] = {"fetched": {}, "errors": {}}
    batches: dict[str, list[NewsItem]] = {}
    market_lists: dict[str, list[Market]] = {}
    empty: list[NewsItem] = []
    try:
        batches["exchange_announcements"] = _guard(
            report, "exchange_announcements", lambda: collect_exchange_announcements(client), empty
        )
        batches["exchange_feeds"] = _guard(
            report, "exchange_feeds", lambda: collect_exchange_feeds(client), empty
        )
        market_lists = _guard(report, "exchange_markets", lambda: fetch_market_lists(client), {})
        batches["cryptopanic"] = _guard(
            report, "cryptopanic", lambda: collect_cryptopanic_news(settings, client), empty
        )
        batches["media"] = _guard(
            report, "media", lambda: collect_rss(client, feeds_for_tier("media")), empty
        )
        batches["newsletter"] = _guard(
            report, "newsletter", lambda: collect_rss(client, feeds_for_tier("newsletter")), empty
        )
    finally:
        if http is None:
            client.close()

    try:
        new_markets = detect_new_markets(session, market_lists, ts)
    except Exception as exc:  # noqa: BLE001
        log.warning("research_source_failed", source="exchange_markets_diff", error=str(exc)[:200])
        report["errors"]["exchange_markets_diff"] = type(exc).__name__
        session.rollback()
        new_markets = []
    ordered = (
        batches["exchange_announcements"]
        + batches["exchange_feeds"]
        + new_markets
        + batches["cryptopanic"]
        + batches["media"]
        + batches["newsletter"]
    )
    report["fetched"] = {name: len(items) for name, items in batches.items()}
    report["fetched"]["exchange_new_markets"] = len(new_markets)
    report["stored"] = store_news(session, ordered)
    log.info("research_news", **report)
    return report


def _rotation(assets: list[str], last: dict[str, datetime], limit: int) -> list[str]:
    """Actifs jamais rafraichis d'abord, puis les plus anciens ; au plus `limit`."""
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    return sorted(assets, key=lambda a: (last.get(a, epoch), a))[:limit]


def refresh_asset_data(
    session: Session,
    settings: Settings,
    assets: list[str],
    http: httpx.Client | None = None,
    now: datetime | None = None,
    coingecko_throttle: Throttle | None = None,
    dex_throttle: Throttle | None = None,
) -> dict[str, Any]:
    """Rafraichit DefiLlama (tous les tickers), CoinGecko (marches des actifs, fiche developpeur de
    20 actifs au plus) et DexScreener (20 actifs au plus), par rotation des plus anciens."""
    ts = now or datetime.now(UTC)
    wanted = sorted({a.strip().upper() for a in assets if a and a.strip()})
    report: dict[str, Any] = {"assets": len(wanted), "saved": {}, "errors": {}}

    # Lectures prealables (rotation, identifiants et contrats deja connus)
    stored = load_source_rows(session, wanted)
    dev_last = source_timestamps(session, SRC_COINGECKO_DEVELOPER)
    dex_last = source_timestamps(session, SRC_DEXSCREENER)

    client = http or default_client(90.0)
    cg_pace = coingecko_throttle or Throttle(coingecko.MIN_INTERVAL_S)
    dex_pace = dex_throttle or Throttle(dexscreener.MIN_INTERVAL_S)
    results: dict[str, dict[str, dict[str, Any]]] = {}
    no_rows: list[dict[str, Any]] = []
    no_data: dict[str, dict[str, Any]] = {}
    no_fields: dict[str, Any] = {}
    try:
        raw = _guard(
            report, SRC_DEFILLAMA_PROTOCOLS, lambda: defillama.fetch_protocols_raw(client), no_rows
        )
        if raw:
            lite = defillama.fetch_lite_protocols(client)
            results[SRC_DEFILLAMA_PROTOCOLS] = defillama.aggregate_protocols(raw, lite)
            results[SRC_DEFILLAMA_FEES] = _guard(
                report, SRC_DEFILLAMA_FEES, lambda: defillama.fetch_fees(client, raw), {}
            )
        results[SRC_DEFILLAMA_UNLOCKS] = _guard(
            report, SRC_DEFILLAMA_UNLOCKS, lambda: defillama.fetch_unlocks(client, ts), {}
        )
        if wanted:
            markets = _guard(
                report,
                SRC_COINGECKO_MARKETS,
                lambda: coingecko.fetch_markets(wanted, settings, client, cg_pace),
                no_data,
            )
            results[SRC_COINGECKO_MARKETS] = markets

            coin_ids: dict[str, str] = {}
            for a in wanted:
                old = stored.get(a, {}).get(SRC_COINGECKO_MARKETS)
                cid = (markets.get(a) or {}).get("id") or (old.data.get("id") if old else None)
                if cid:
                    coin_ids[a] = str(cid)
            developer: dict[str, dict[str, Any]] = {}
            for a in _rotation(sorted(coin_ids), dev_last, MAX_DEVELOPER_PER_RUN):
                data = _guard(
                    report,
                    f"{SRC_COINGECKO_DEVELOPER}:{a}",
                    partial(coingecko.fetch_developer, coin_ids[a], settings, client, cg_pace),
                    no_fields,
                )
                if data:
                    developer[a] = data
            results[SRC_COINGECKO_DEVELOPER] = developer

            contracts: dict[str, dict[str, str]] = {}
            for a in wanted:
                fresh = developer.get(a)
                old_dev = stored.get(a, {}).get(SRC_COINGECKO_DEVELOPER)
                platforms = (fresh or (old_dev.data if old_dev else {})).get("platforms")
                if isinstance(platforms, dict) and platforms:
                    contracts[a] = {str(k): str(v) for k, v in platforms.items()}
            dex_assets = _rotation(wanted, dex_last, MAX_DEX_PER_RUN)
            results[SRC_DEXSCREENER] = _guard(
                report,
                SRC_DEXSCREENER,
                lambda: dexscreener.fetch_liquidity(
                    dex_assets, settings, client, contracts, dex_pace
                ),
                {},
            )
    finally:
        if http is None:
            client.close()

    for source, data in results.items():
        if data:
            report["saved"][source] = save_source_data(session, source, data, ts)
    log.info("research_assets", **report)
    return report


def snapshot_assets(payload_json: str) -> list[str]:
    """Pur. Actifs d'un calcul Revolut X : cles de `asset_names` et actifs de `market`."""
    try:
        payload = json.loads(payload_json or "{}")
    except ValueError:
        return []
    if not isinstance(payload, dict):
        return []
    assets: set[str] = set()
    names = payload.get("asset_names")
    if isinstance(names, dict):
        assets.update(str(k).upper() for k in names if k)
    for row in payload.get("market") or []:
        if isinstance(row, dict) and row.get("asset"):
            assets.add(str(row["asset"]).upper())
    return sorted(assets)
