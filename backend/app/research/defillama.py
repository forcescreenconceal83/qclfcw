# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""DefiLlama (niveau "data", priorite 3, ADR-023) : TVL, fees et unlocks par ticker.

Endpoints gratuits sans cle (verifies le 2026-09-13) :
- `https://api.llama.fi/protocols` : TVL, variations 1 j et 7 j, symbole, categorie, parent ;
- `https://api.llama.fi/lite/protocols2?b=2` : `tvlPrevMonth` par protocole et protocoles parents
  (gecko_id, mcap) ; sert a la variation 30 j, facultatif ;
- `https://api.llama.fi/overview/fees?...` : fees 30 j et 30 j precedents par protocole ;
- `https://defillama-datasets.llama.fi/emissionsIndex` : calendrier d'unlocks (jeu de donnees JSON
  public utilise par defillama.com/unlocks ; `api.llama.fi/emissions` exige une cle payante).

Plusieurs protocoles partagent un ticker (Aave V2, V3...) : ils sont regroupes par protocole
parent ; en cas de collision entre groupes differents, le groupe de plus forte TVL est retenu.
Les variations sont des fractions (0.1 = +10 %).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.logging import get_logger
from app.research.http import as_dict, default_client, get_json, to_float

log = get_logger(__name__)

PROTOCOLS_URL = "https://api.llama.fi/protocols"
LITE_PROTOCOLS_URL = "https://api.llama.fi/lite/protocols2?b=2"
FEES_URL = (
    "https://api.llama.fi/overview/fees"
    "?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true"
)
EMISSIONS_URL = "https://defillama-datasets.llama.fi/emissionsIndex"
UNLOCKS_AVAILABLE = True  # source gratuite trouvee (jeu de donnees public)
EXCLUDED_CATEGORIES = frozenset({"CEX"})  # reserves d'un exchange : pas la TVL d'un token
WEEK_S = 7 * 86400.0


def _symbol(value: Any) -> str:
    s = str(value or "").strip().upper()
    return "" if s in {"", "-", "NULL", "NONE"} or len(s) > 32 else s


def _group_key(p: dict[str, Any]) -> str:
    return str(p.get("parentProtocol") or f"id:{p.get('id')}")


def _get(http: httpx.Client | None, url: str, timeout: float = 90.0) -> Any:
    client = http or default_client(timeout)
    try:
        return get_json(client, url)
    finally:
        if http is None:
            client.close()


def fetch_protocols_raw(http: httpx.Client | None = None) -> list[dict[str, Any]]:
    data = _get(http, PROTOCOLS_URL)
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


def fetch_lite_protocols(http: httpx.Client | None = None) -> dict[str, Any] | None:
    try:
        data = _get(http, LITE_PROTOCOLS_URL)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("defillama_lite_failed", error=str(exc)[:200])
        return None
    return data if isinstance(data, dict) else None


def _chosen_groups(protocols: list[dict[str, Any]]) -> dict[str, tuple[str, list[dict[str, Any]]]]:
    """ticker -> (cle du groupe retenu, protocoles du groupe)."""
    by_symbol: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for p in protocols:
        sym = _symbol(p.get("symbol"))
        if not sym or str(p.get("category") or "") in EXCLUDED_CATEGORIES:
            continue
        by_symbol.setdefault(sym, {}).setdefault(_group_key(p), []).append(p)
    out: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    for sym, groups in by_symbol.items():
        key, members = max(
            groups.items(), key=lambda kv: sum(to_float(m.get("tvl")) or 0.0 for m in kv[1])
        )
        out[sym] = (key, members)
    return out


def _change(current: float, previous: float) -> float | None:
    return current / previous - 1.0 if previous > 0 else None


def aggregate_protocols(
    protocols: list[dict[str, Any]], lite: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    """Pur. TVL et variations par ticker a partir de `/protocols` (et `lite` si fourni)."""
    prev_month: dict[str, float] = {}
    parents: dict[str, dict[str, Any]] = {}
    if lite:
        for lp in lite.get("protocols") or []:
            if isinstance(lp, dict) and lp.get("defillamaId") is not None:
                v = to_float(lp.get("tvlPrevMonth"))
                if v is not None:
                    prev_month[str(lp["defillamaId"])] = v
        for pp in lite.get("parentProtocols") or []:
            if isinstance(pp, dict) and pp.get("id"):
                parents[str(pp["id"])] = pp
    out: dict[str, dict[str, Any]] = {}
    for sym, (key, members) in _chosen_groups(protocols).items():
        tvl = 0.0
        prev = {"1d": 0.0, "7d": 0.0, "30d": 0.0}
        cur = {"1d": 0.0, "7d": 0.0, "30d": 0.0}
        for m in members:
            t = to_float(m.get("tvl")) or 0.0
            tvl += t
            for horizon, field in (("1d", "change_1d"), ("7d", "change_7d")):
                c = to_float(m.get(field))
                if c is not None and c > -100.0:
                    cur[horizon] += t
                    prev[horizon] += t / (1.0 + c / 100.0)
            pm = prev_month.get(str(m.get("id")))
            if pm is not None:
                cur["30d"] += t
                prev["30d"] += pm
        largest = max(members, key=lambda m: to_float(m.get("tvl")) or 0.0)
        parent = parents.get(key, {})
        gecko_id = parent.get("gecko_id") or next(
            (m.get("gecko_id") for m in members if m.get("gecko_id")), None
        )
        mcaps = [v for v in (to_float(m.get("mcap")) for m in members) if v]
        mcap = to_float(parent.get("mcap")) or (max(mcaps) if mcaps else None)
        out[sym] = {
            "name": str(parent.get("name") or largest.get("name") or ""),
            "group": key,
            "protocol_ids": sorted(str(m.get("id")) for m in members),
            "protocols": sorted(str(m.get("name") or "") for m in members)[:10],
            "category": largest.get("category"),
            "gecko_id": gecko_id,
            "mcap": mcap,
            "tvl_usd": tvl,
            "tvl_change_1d": _change(cur["1d"], prev["1d"]),
            "tvl_change_7d": _change(cur["7d"], prev["7d"]),
            "tvl_change_30d": _change(cur["30d"], prev["30d"]) if lite else None,
        }
    return out


def fetch_protocols(
    http: httpx.Client | None = None,
    raw: list[dict[str, Any]] | None = None,
    lite: dict[str, Any] | None = None,
    with_lite: bool = True,
) -> dict[str, dict[str, Any]]:
    protocols = raw if raw is not None else fetch_protocols_raw(http)
    lite_data = lite if lite is not None else (fetch_lite_protocols(http) if with_lite else None)
    return aggregate_protocols(protocols, lite_data)


def aggregate_fees(fees_payload: Any, protocols: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Pur. Fees 30 j par ticker : protocoles de fees rattaches par `defillamaId` au groupe retenu
    pour le ticker. Les chaines (protocolType "chain") ne sont pas rattachees."""
    owner: dict[str, str] = {}
    gecko: dict[str, Any] = {}
    for sym, (_, members) in _chosen_groups(protocols).items():
        for m in members:
            owner[str(m.get("id"))] = sym
        gecko[sym] = next((m.get("gecko_id") for m in members if m.get("gecko_id")), None)
    rows = fees_payload.get("protocols") if isinstance(fees_payload, dict) else None
    sums: dict[str, dict[str, Any]] = {}
    for f in rows if isinstance(rows, list) else []:
        if not isinstance(f, dict) or str(f.get("protocolType") or "protocol") == "chain":
            continue
        ticker = owner.get(str(f.get("defillamaId") or f.get("id") or ""))
        t30 = to_float(f.get("total30d"))
        if ticker is None or t30 is None:
            continue
        acc = sums.setdefault(ticker, {"fees_30d_usd": 0.0, "prev": 0.0, "prev_ok": True, "n": []})
        acc["fees_30d_usd"] += t30
        p60 = to_float(f.get("total60dto30d"))
        if p60 is None:
            acc["prev_ok"] = False
        else:
            acc["prev"] += p60
        acc["n"].append(str(f.get("name") or ""))
    out: dict[str, dict[str, Any]] = {}
    for sym, acc in sums.items():
        prev = acc["prev"] if acc["prev_ok"] else 0.0
        out[sym] = {
            "fees_30d_usd": acc["fees_30d_usd"],
            "fees_prev_30d_usd": acc["prev"] if acc["prev_ok"] else None,
            "fees_change_30d": _change(acc["fees_30d_usd"], prev),
            "fee_protocols": sorted(acc["n"])[:10],
            "gecko_id": gecko.get(sym),
        }
    return out


def fetch_fees(
    http: httpx.Client | None = None, protocols_raw: list[dict[str, Any]] | None = None
) -> dict[str, dict[str, Any]]:
    protocols = protocols_raw if protocols_raw is not None else fetch_protocols_raw(http)
    return aggregate_fees(_get(http, FEES_URL), protocols)


def unlocked_between(events: Any, start: float, end: float) -> float:
    """Pur. Jetons debloques entre `start` et `end` (secondes) : cliffs de la fenetre plus
    integrale du debit lineaire hebdomadaire (somme cumulee de `netChangeInWeeklyRate`)."""
    points: list[tuple[float, float, float]] = []
    for e in events if isinstance(events, list) else []:
        if not isinstance(e, dict):
            continue
        ts = to_float(e.get("timestamp"))
        summary = as_dict(e.get("summary"))
        if ts is None:
            continue
        points.append(
            (
                ts,
                to_float(summary.get("totalTokensCliff")) or 0.0,
                to_float(summary.get("netChangeInWeeklyRate")) or 0.0,
            )
        )
    points.sort(key=lambda p: p[0])
    rate = sum(n for t, _, n in points if t <= start)
    cursor = start
    cliff = linear = 0.0
    for t, c, n in points:
        if t <= start:
            continue
        if t > end:
            break
        linear += rate * (t - cursor) / WEEK_S
        cursor = t
        rate += n
        cliff += c
    linear += rate * (end - cursor) / WEEK_S
    return max(cliff + linear, 0.0)


def aggregate_unlocks(
    payload: Any, now: datetime, horizon_days: int = 30
) -> dict[str, dict[str, Any]]:
    """Pur. Part de l'offre en circulation debloquee sous `horizon_days` jours, par ticker
    (fraction, 0.02 = 2 %). Ticker issu de `tokenPrice[0].symbol` ; collision : plus forte mcap."""
    rows = payload.get("data") if isinstance(payload, dict) else payload
    start = now.timestamp()
    end = start + horizon_days * 86400.0
    out: dict[str, dict[str, Any]] = {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        prices = r.get("tokenPrice")
        first = prices[0] if isinstance(prices, list) and prices else {}
        sym = _symbol(first.get("symbol") if isinstance(first, dict) else None)
        if not sym:
            continue
        mcap = to_float(r.get("mcap"))
        prev = out.get(sym)
        if prev is not None and (prev.get("mcap") or 0.0) >= (mcap or 0.0):
            continue
        circ = to_float(r.get("circSupply"))
        tokens = unlocked_between(r.get("unlockEvents"), start, end)
        out[sym] = {
            "name": str(r.get("name") or ""),
            "gecko_id": r.get("gecko_id"),
            "mcap": mcap,
            "circ_supply": circ,
            "unlock_next_30d_tokens": tokens,
            "unlock_next_30d_pct": tokens / circ if circ and circ > 0 else None,
        }
    return out


def fetch_unlocks(
    http: httpx.Client | None = None, now: datetime | None = None
) -> dict[str, dict[str, Any]]:
    return aggregate_unlocks(_get(http, EMISSIONS_URL, timeout=120.0), now or datetime.now(UTC))
