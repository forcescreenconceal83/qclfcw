# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""CoinGecko (niveau "data", priorite 3, ADR-023) : capitalisation, rang, variation 30 j, GitHub.

- `/coins/markets?vs_currency=usd&symbols=...&price_change_percentage=30d` : public sans cle ;
  plusieurs jetons partagent un symbole, la plus forte capitalisation est retenue.
- `/coins/{id}?...&developer_data=true` : `developer_data.commit_count_4_weeks`. Constat du
  2026-09-13 : sans cle, le bloc `developer_data` est absent de la reponse ; le champ reste alors
  None. Les plateformes (contrats) sont aussi renvoyees, pour DexScreener.
Cadence : ~30 appels par minute (cle demo), un appel toutes les 2 s par defaut.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.research.http import (
    Throttle,
    as_dict,
    default_client,
    get_json,
    pct_to_fraction,
    to_float,
)

log = get_logger(__name__)

MIN_INTERVAL_S = 2.0
SYMBOLS_PER_CALL = 30


def _headers(settings: Settings) -> dict[str, str]:
    return {"x-cg-demo-api-key": settings.coingecko_api_key} if settings.coingecko_api_key else {}


def pick_markets(rows: Any, symbols: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Pur. Lignes `/coins/markets` vers ticker -> donnees ; collision : plus forte mcap."""
    wanted = {s.upper() for s in symbols} if symbols else None
    out: dict[str, dict[str, Any]] = {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        sym = str(r.get("symbol") or "").strip().upper()
        cid = str(r.get("id") or "")
        if not sym or not cid or (wanted is not None and sym not in wanted):
            continue
        mcap = to_float(r.get("market_cap"))
        prev = out.get(sym)
        if prev is not None and (prev.get("market_cap") or 0.0) >= (mcap or 0.0):
            continue
        rank = to_float(r.get("market_cap_rank"))
        change = r.get("price_change_percentage_30d_in_currency")
        if change is None:
            change = r.get("price_change_percentage_30d")
        out[sym] = {
            "id": cid,
            "name": str(r.get("name") or ""),
            "market_cap": mcap,
            "market_cap_rank": int(rank) if rank is not None else None,
            "price_change_30d": pct_to_fraction(change),
            "total_volume": to_float(r.get("total_volume")),
            "fully_diluted_valuation": to_float(r.get("fully_diluted_valuation")),
        }
    return out


def fetch_markets(
    symbols: list[str],
    settings: Settings | None = None,
    http: httpx.Client | None = None,
    throttle: Throttle | None = None,
) -> dict[str, dict[str, Any]]:
    """Marches CoinGecko des tickers demandes (lots de 30 ; un lot en echec est ignore)."""
    s = settings or get_settings()
    wanted = sorted({x.upper() for x in symbols if x})
    if not wanted:
        return {}
    client = http or default_client()
    pace = throttle or Throttle(MIN_INTERVAL_S)
    rows: list[Any] = []
    try:
        for i in range(0, len(wanted), SYMBOLS_PER_CALL):
            chunk = wanted[i : i + SYMBOLS_PER_CALL]
            pace.wait()
            try:
                data = get_json(
                    client,
                    f"{s.coingecko_api_url.rstrip('/')}/coins/markets",
                    params={
                        "vs_currency": "usd",
                        "symbols": ",".join(c.lower() for c in chunk),
                        "price_change_percentage": "30d",
                        "per_page": "250",
                    },
                    headers=_headers(s),
                )
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("coingecko_markets_failed", error=str(exc)[:160])
                continue
            if isinstance(data, list):
                rows.extend(data)
    finally:
        if http is None:
            client.close()
    return pick_markets(rows, wanted)


def parse_developer(coin: Any) -> dict[str, Any]:
    """Pur. Activite GitHub et contrats d'une fiche `/coins/{id}` (champs absents toleres)."""
    if not isinstance(coin, dict):
        return {}
    dev = as_dict(coin.get("developer_data"))
    commits = to_float(dev.get("commit_count_4_weeks"))
    platforms = as_dict(coin.get("platforms"))
    repos = as_dict(as_dict(coin.get("links")).get("repos_url"))
    return {
        "id": coin.get("id"),
        "commit_count_4_weeks": int(commits) if commits is not None else None,
        "developer_data_available": bool(dev),
        "platforms": {str(k): str(v) for k, v in platforms.items() if k and v},
        "github": [str(u) for u in (repos.get("github") or []) if u][:5],
    }


def fetch_developer(
    coin_id: str,
    settings: Settings | None = None,
    http: httpx.Client | None = None,
    throttle: Throttle | None = None,
) -> dict[str, Any]:
    """Fiche developpeur d'une devise CoinGecko ; {} en cas d'echec."""
    s = settings or get_settings()
    client = http or default_client()
    try:
        (throttle or Throttle(MIN_INTERVAL_S)).wait()
        coin = get_json(
            client,
            f"{s.coingecko_api_url.rstrip('/')}/coins/{coin_id}",
            params={
                "localization": "false",
                "tickers": "false",
                "market_data": "false",
                "community_data": "false",
                "developer_data": "true",
                "sparkline": "false",
            },
            headers=_headers(s),
        )
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("coingecko_developer_failed", coin=coin_id, error=str(exc)[:160])
        return {}
    finally:
        if http is None:
            client.close()
    return parse_developer(coin)
