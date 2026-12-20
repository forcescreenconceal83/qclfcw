# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Orchestration Revolut X : synchronisation des ordres, etat du marche, conseils, snapshots.

Les I/O sont ici ; les decisions restent dans `app/strategies/spot_advisor.py` (regle 6) et le
PnL dans `app/revolutx/pnl.py`. Aucun ordre n'est jamais envoye (ADR-018).
"""

from __future__ import annotations

import csv
import json
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.models import BacktestRun, Candidate, StrategyParams
from app.models.revolutx import (
    RevolutXCandle,
    RevolutXCandleRange,
    RevolutXOrder,
    RevolutXSnapshot,
    RevolutXSyncState,
    RevolutXTransaction,
)
from app.revolutx.client import TX_WINDOW_MS, WEEK_MS, RevolutXClient, RevolutXError
from app.revolutx.pnl import (
    USD_LIKE,
    FilledOrder,
    Lot,
    compute_stats,
    daily_trading_profit,
    fiat_transfers,
    replay,
    staking_rewards,
    transfers_summary,
)
from app.strategies.spot_advisor import (
    AdvisorContext,
    AssetState,
    Candle,
    Holding,
    SpotAdvisorParams,
    Wallet,
    recommend,
    trend_signals,
)

log = get_logger(__name__)

DAY_MS = 86_400_000
EARLIEST_MS = int(datetime(2024, 1, 1, tzinfo=UTC).timestamp() * 1000)
TX_EARLIEST_MS = int(datetime(2024, 5, 7, tzinfo=UTC).timestamp() * 1000)
CANDLE_DAYS = 220
PAYLOAD_RETENTION_DAYS = 14
BACKTEST_ENGINE = "revolutx_advisor"
PARAMS_ENGINE = "revolutx"

USD_STABLES = {"USDC", "USDT", "DAI", "PYUSD", "USDE", "FDUSD", "RLUSD", "USD1", "TUSD", "USDP"}
EUR_STABLES = {"EURC", "EURR", "EURI"}
FIATS = {"USD", "EUR", "GBP", "CHF", "PLN", "RON", "HUF", "CZK", "SEK", "NOK", "DKK"}
CASH = USD_STABLES | EUR_STABLES | FIATS
QUOTE_PREFERENCE = ("USD", "USDC", "USDT", "EUR", "GBP")
SATELLITE_APPROVED = ("approved", "entered")


class RevolutXApi(Protocol):
    def balances(self) -> list[dict[str, Any]]: ...

    def pairs(self) -> dict[str, dict[str, Any]]: ...

    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]: ...

    def candles(
        self, symbol: str, interval: int, since: int, until: int
    ) -> list[dict[str, Any]]: ...

    def iter_historical_orders(
        self, start_date: int, end_date: int
    ) -> Iterable[dict[str, Any]]: ...

    def order(self, venue_order_id: str) -> dict[str, Any]: ...

    def iter_transactions(self, start_date: int, end_date: int) -> Iterable[dict[str, Any]]: ...


FundingFn = Callable[[list[str]], dict[str, float]]
ResearchFn = Callable[[Session, list[str], datetime], dict[str, Any]]
OPPORTUNITY_PARAMS_ENGINE = "revolutx_opportunities"
OPPORTUNITY_CANDIDATES = 40


def is_configured(settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    return bool(s.revolutx_api_key and s.revolutx_private_key)


def build_client(settings: Settings | None = None) -> RevolutXClient:
    s = settings or get_settings()
    return RevolutXClient(s.revolutx_api_key, s.revolutx_private_key, s.revolutx_api_url)


def _f(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out


def _ms_to_dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def now_ms() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------------------
# Synchronisation des ordres


def sync_state(session: Session) -> RevolutXSyncState:
    st = session.get(RevolutXSyncState, 1)
    if st is None:
        st = RevolutXSyncState(id=1, backfill_done=False)
        session.add(st)
        session.flush()
    return st


def parse_order(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Champs utiles d'un ordre de l'API ; None si rien n'a ete execute."""
    filled = _f(raw.get("filled_quantity")) or 0.0
    if filled <= 0 or not raw.get("id") or not raw.get("symbol"):
        return None
    symbol = str(raw["symbol"]).replace("-", "/")
    base, _, quote = symbol.partition("/")
    amount = _f(raw.get("filled_amount"))
    price = _f(raw.get("average_fill_price"))
    if not price and amount:
        price = amount / filled
    if not price:
        price = _f(raw.get("price"))
    if not price or price <= 0:
        return None
    created = int(raw.get("created_date") or raw.get("updated_date") or 0)
    updated = int(raw.get("updated_date") or created)
    return {
        "id": str(raw["id"]),
        "symbol": symbol,
        "base": base,
        "quote": quote,
        "side": str(raw.get("side", "")).lower(),
        "order_type": str(raw.get("type", "")),
        "status": str(raw.get("status", "")),
        "qty": filled,
        "price": price,
        "amount_quote": amount,
        "created_at": _ms_to_dt(created),
        "executed_at": _ms_to_dt(updated),
        "raw_json": json.dumps(raw),
    }


def upsert_orders(session: Session, raws: Iterable[dict[str, Any]]) -> int:
    n = 0
    for raw in raws:
        parsed = parse_order(raw)
        if parsed is None:
            continue
        row = session.get(RevolutXOrder, parsed["id"])
        if row is None:
            session.add(RevolutXOrder(**parsed, fee_checked=False))
        else:
            changed = row.qty != parsed["qty"] or row.status != parsed["status"]
            for k, v in parsed.items():
                setattr(row, k, v)
            if changed:
                row.fee_checked = False
        n += 1
    session.flush()
    return n


def sync_orders(
    session: Session,
    client: RevolutXApi,
    *,
    now: int | None = None,
    backfill_weeks: int | None = 0,
    pause: float = 0.45,
    sleep: Callable[[float], None] = time.sleep,
    commit: bool = False,
) -> dict[str, Any]:
    """Ordres recents (fenetres d'une semaine) puis remontee dans le passe.

    `backfill_weeks` : 0 = pas de remontee, None = jusqu'au bout. `pause` entre fenetres pour
    rester sous 1000 jetons / minute (1 jeton par jour demande).
    """
    end_ms = now if now is not None else now_ms()
    st = sync_state(session)
    report: dict[str, Any] = {"orders": 0, "windows": 0, "backfill_weeks": 0}
    start = (st.synced_until_ms - DAY_MS) if st.synced_until_ms else end_ms - WEEK_MS
    if st.backfill_from_ms is None:
        st.backfill_from_ms = start
    while start < end_ms:
        stop = min(end_ms, start + WEEK_MS)
        report["orders"] += upsert_orders(session, client.iter_historical_orders(start, stop))
        report["windows"] += 1
        start = stop
        if start < end_ms:
            sleep(pause)
    st.synced_until_ms = end_ms
    weeks = 0
    while not st.backfill_done and (backfill_weeks is None or weeks < backfill_weeks):
        stop = st.backfill_from_ms or end_ms
        if stop <= EARLIEST_MS:
            st.backfill_done = True
            break
        begin = max(EARLIEST_MS, stop - WEEK_MS)
        sleep(pause)
        report["orders"] += upsert_orders(session, client.iter_historical_orders(begin, stop))
        st.backfill_from_ms = begin
        weeks += 1
        if begin <= EARLIEST_MS:
            st.backfill_done = True
        if commit:
            session.commit()
    report["backfill_weeks"] = weeks
    st.last_sync_at = datetime.now(UTC)
    st.last_error = None
    session.flush()
    return report


def fetch_fees(
    session: Session,
    client: RevolutXApi,
    limit: int | None = 50,
    pause: float = 0.07,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Frais reels (`total_fee`) des ordres executes, lus une fois par ordre."""
    q = (
        select(RevolutXOrder)
        .where(RevolutXOrder.fee_checked.is_(False))
        .order_by(RevolutXOrder.executed_at.desc())
    )
    if limit is not None:
        q = q.limit(limit)
    n = 0
    for row in session.execute(q).scalars():
        detail = client.order(row.id)
        row.fee = _f(detail.get("total_fee"))
        row.fee_currency = detail.get("fee_currency") or (row.quote if row.fee else None)
        row.fee_checked = True
        n += 1
        sleep(pause)
    session.flush()
    return n


def upsert_transactions(session: Session, raws: Iterable[dict[str, Any]]) -> int:
    n = 0
    for raw in raws:
        if not raw.get("id"):
            continue
        src = raw.get("source") or {}
        dst = raw.get("destination") or {}
        values = {
            "type": str(raw.get("type", "")),
            "status": str(raw.get("status", "")),
            "created_at": _ms_to_dt(int(raw.get("created_date") or 0)),
            "source_currency": src.get("currency"),
            "source_amount": _f(src.get("amount")),
            "destination_currency": dst.get("currency"),
            "destination_amount": _f(dst.get("amount")),
            "raw_json": json.dumps(raw),
        }
        row = session.get(RevolutXTransaction, str(raw["id"]))
        if row is None:
            session.add(RevolutXTransaction(id=str(raw["id"]), **values))
        else:
            for k, v in values.items():
                setattr(row, k, v)
        n += 1
    session.flush()
    return n


def sync_transactions(
    session: Session,
    client: RevolutXApi,
    *,
    now: int | None = None,
    backfill_windows: int | None = 0,
    pause: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
    commit: bool = False,
) -> dict[str, Any]:
    """Transactions par fenetres de 30 jours (limite API), recentes puis remontee du passe.

    `pause` entre fenetres : 30 jetons par fenetre, reste sous 1000 jetons / minute.
    """
    end_ms = now if now is not None else now_ms()
    st = sync_state(session)
    report: dict[str, Any] = {"transactions": 0, "windows": 0, "backfill_windows": 0}
    start = (st.tx_synced_until_ms - DAY_MS) if st.tx_synced_until_ms else end_ms - TX_WINDOW_MS
    if st.tx_backfill_from_ms is None:
        st.tx_backfill_from_ms = start
    while start < end_ms:
        stop = min(end_ms, start + TX_WINDOW_MS)
        txs = client.iter_transactions(start, stop)
        report["transactions"] += upsert_transactions(session, txs)
        report["windows"] += 1
        start = stop
        if start < end_ms:
            sleep(pause)
    st.tx_synced_until_ms = end_ms
    windows = 0
    while not st.tx_backfill_done and (backfill_windows is None or windows < backfill_windows):
        stop = st.tx_backfill_from_ms or end_ms
        if stop <= TX_EARLIEST_MS:
            st.tx_backfill_done = True
            break
        begin = max(TX_EARLIEST_MS, stop - TX_WINDOW_MS)
        sleep(pause)
        report["transactions"] += upsert_transactions(
            session, client.iter_transactions(begin, stop)
        )
        st.tx_backfill_from_ms = begin
        windows += 1
        if begin <= TX_EARLIEST_MS:
            st.tx_backfill_done = True
        if commit:
            session.commit()
    report["backfill_windows"] = windows
    session.flush()
    return report


def transaction_dicts(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(RevolutXTransaction).order_by(RevolutXTransaction.created_at)
    ).scalars()
    return [json.loads(r.raw_json) for r in rows]


def filled_orders(session: Session) -> list[FilledOrder]:
    rows = session.execute(select(RevolutXOrder).order_by(RevolutXOrder.executed_at)).scalars()
    return [
        FilledOrder(
            id=r.id,
            ts=int(r.executed_at.timestamp() * 1000),
            base=r.base,
            quote=r.quote,
            side=r.side,
            qty=r.qty,
            price=r.price,
            fee=r.fee or 0.0,
            fee_currency=r.fee_currency,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Marche


def ticker_map(tickers: list[dict[str, Any]]) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    for t in tickers:
        sym = str(t.get("symbol", "")).replace("-", "/")
        if not sym:
            continue
        bid, ask = _f(t.get("bid")), _f(t.get("ask"))
        mid = _f(t.get("mid")) or ((bid + ask) / 2 if bid and ask else None)
        out[sym] = {
            "bid": bid,
            "ask": ask,
            "mid": mid or _f(t.get("last_price")),
            "last": _f(t.get("last_price")),
            "quote_volume_24h": _f(t.get("quote_volume_24h")),
            "volume_24h": _f(t.get("volume_24h")),
        }
    return out


def usd_rates(tickers: dict[str, dict[str, float | None]]) -> dict[str, float]:
    """Valeur en USD d'une unite de chaque devise de cotation ou de cash."""

    def mid(sym: str) -> float | None:
        t = tickers.get(sym)
        return t["mid"] if t and t["mid"] and t["mid"] > 0 else None

    rates: dict[str, float] = {"USD": 1.0}
    for s in USD_STABLES:
        rates[s] = mid(f"{s}/USD") or 1.0
    for fiat in FIATS - {"USD"}:
        direct = mid(f"{fiat}/USD")
        inverse = mid(f"USD/{fiat}") or mid(f"USDC/{fiat}") or mid(f"USDT/{fiat}")
        cross = None
        for base in ("BTC", "ETH"):
            a, b = mid(f"{base}/USD"), mid(f"{base}/{fiat}")
            if a and b:
                cross = a / b
                break
        rate = direct or (1 / inverse if inverse else None) or cross
        if rate:
            rates[fiat] = rate
    for s in EUR_STABLES:
        if "EUR" in rates:
            rates[s] = rates["EUR"]
    return rates


def asset_quote(
    asset: str, tickers: dict[str, dict[str, float | None]], rates: dict[str, float]
) -> tuple[str, float, float | None] | None:
    """(symbole, prix USD, spread relatif) de la meilleure paire cotee pour cet actif."""
    for q in QUOTE_PREFERENCE:
        sym = f"{asset}/{q}"
        t = tickers.get(sym)
        if not t or not t["mid"] or q not in rates:
            continue
        spread = None
        if t["bid"] and t["ask"] and t["mid"]:
            spread = max(0.0, (t["ask"] - t["bid"]) / t["mid"])
        return sym, t["mid"] * rates[q], spread
    return None


def _store_candles(session: Session, symbol: str, raw: list[dict[str, Any]], now: int) -> None:
    for c in raw:
        start = int(c["start"])
        if start + DAY_MS > now:  # jour en cours, non cloture
            continue
        o, h, lo, cl = (_f(c.get(k)) for k in ("open", "high", "low", "close"))
        if not (o and h and lo and cl):
            continue
        session.merge(
            RevolutXCandle(
                symbol=symbol,
                ts=start,
                open=o,
                high=h,
                low=lo,
                close=cl,
                volume=_f(c.get("volume")),
            )
        )


def daily_candles(
    session: Session,
    client: RevolutXApi,
    symbol: str,
    now: int,
    since: int | None = None,
) -> list[Candle]:
    """Bougies journalieres cloturees depuis `since` (defaut : 220 jours), stockees en base.

    Seules les journees jamais demandees sont telechargees (passe plus ancien, jours clotures
    depuis la derniere lecture).
    """
    last_closed = (now // DAY_MS) * DAY_MS - DAY_MS
    since = (since // DAY_MS * DAY_MS) if since is not None else last_closed - CANDLE_DAYS * DAY_MS
    rng = session.get(RevolutXCandleRange, symbol)
    latest = session.execute(
        select(RevolutXCandle.ts)
        .where(RevolutXCandle.symbol == symbol)
        .order_by(RevolutXCandle.ts.desc())
        .limit(1)
    ).scalar()
    if rng is None or since < rng.fetched_from_ms:
        stop = rng.fetched_from_ms if rng is not None else now
        _store_candles(session, symbol, client.candles(symbol, 1440, since, stop), now)
        if rng is None:
            session.add(RevolutXCandleRange(symbol=symbol, fetched_from_ms=since))
            latest = last_closed
        else:
            rng.fetched_from_ms = since
    if latest is None or latest < last_closed:
        begin = (latest + DAY_MS) if latest is not None else since
        _store_candles(session, symbol, client.candles(symbol, 1440, begin, now), now)
    # bougies stockees avant l'ajout du volume : relecture unique des 31 derniers jours
    recent_start = last_closed - 30 * DAY_MS
    missing_volume = session.execute(
        select(RevolutXCandle.ts)
        .where(
            RevolutXCandle.symbol == symbol,
            RevolutXCandle.ts >= recent_start,
            RevolutXCandle.volume.is_(None),
        )
        .limit(1)
    ).scalar()
    if missing_volume is not None:
        _store_candles(session, symbol, client.candles(symbol, 1440, recent_start, now), now)
    session.flush()
    rows = session.execute(
        select(RevolutXCandle)
        .where(RevolutXCandle.symbol == symbol, RevolutXCandle.ts >= since)
        .order_by(RevolutXCandle.ts)
    ).scalars()
    return [Candle(ts=r.ts, open=r.open, high=r.high, low=r.low, close=r.close) for r in rows]


def recent_sentiment(settings: Settings, today: date, max_age_days: int = 3) -> dict[str, float]:
    """Dernier score de l'agent de veille par actif (paires BTC/USDT -> BTC)."""
    path = settings.data_dir / "sentiment.csv"
    if not path.exists():
        return {}
    latest: dict[str, tuple[str, float]] = {}
    cutoff = (today - timedelta(days=max_age_days)).isoformat()
    with path.open() as fh:
        for row in csv.DictReader(fh):
            day, pair, score = row.get("date", ""), row.get("pair", ""), _f(row.get("score"))
            if score is None or day < cutoff:
                continue
            asset = pair.split("/")[0].upper()
            if asset not in latest or day >= latest[asset][0]:
                latest[asset] = (day, score)
    return {a: v[1] for a, v in latest.items()}


_funding_cache: dict[str, tuple[float, float | None]] = {}


def bybit_funding(assets: list[str]) -> dict[str, float]:
    """Funding annualise moyen 7 j (donnees publiques du core) pour les actifs de son univers."""
    from app.engines.registry import _market_data, load_universe
    from app.strategies.funding_arb import mean_annualized

    universe = {u["base"]: u for u in load_universe(get_settings())}
    out: dict[str, float] = {}
    now = time.time()
    for a in assets:
        u = universe.get(a)
        if u is None:
            continue
        cached = _funding_cache.get(a)
        if cached and now - cached[0] < 3600:
            if cached[1] is not None:
                out[a] = cached[1]
            continue
        value: float | None = None
        try:
            hist = _market_data().funding_history(u["perp"], days=8)
            value = mean_annualized(hist.rates, hist.interval_hours, 7)
        except Exception as exc:  # noqa: BLE001
            log.warning("revolutx_funding_failed", asset=a, error=str(exc)[:200])
        _funding_cache[a] = (now, value)
        if value is not None:
            out[a] = value
    return out


_fear_greed_cache: tuple[float, int | None] = (0.0, None)


def latest_fear_greed() -> int | None:
    """Dernier Crypto Fear & Greed Index (alternative.me), cache 1 h. None si indisponible."""
    global _fear_greed_cache
    now = time.time()
    if now - _fear_greed_cache[0] < 3600:
        return _fear_greed_cache[1]
    value: int | None = None
    try:
        import httpx

        resp = httpx.get("https://api.alternative.me/fng/?limit=1&format=json", timeout=10.0)
        resp.raise_for_status()
        value = int(resp.json()["data"][0]["value"])
    except Exception as exc:  # noqa: BLE001
        log.warning("fear_greed_unavailable", error=str(exc)[:200])
    _fear_greed_cache = (now, value)
    return value


def fear_greed_label(value: int | None) -> str | None:
    """Libelle de l'indice (bornes alternative.me)."""
    if value is None:
        return None
    if value <= 24:
        return "peur extreme"
    if value <= 44:
        return "peur"
    if value <= 55:
        return "neutre"
    if value <= 74:
        return "avidite"
    return "avidite extreme"


_names_cache: tuple[float, dict[str, str]] = (0.0, {})


def currency_names(client: Any) -> dict[str, str]:
    """Nom complet des devises (Bitcoin, Solana...) pour rattacher les news, cache 24 h."""
    global _names_cache
    now = time.time()
    if _names_cache[1] and now - _names_cache[0] < 86_400:
        return _names_cache[1]
    fetch = getattr(client, "currencies", None)
    if fetch is None:
        return {}
    try:
        raw = fetch()
    except RevolutXError as exc:
        log.warning("revolutx_currencies_failed", error=exc.message[:200])
        return _names_cache[1]
    names = {str(k).upper(): str(v.get("name") or "") for k, v in raw.items()}
    _names_cache = (now, names)
    return names


def _news_out(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "score": row.score,
        "confidence": row.confidence,
        "n_news": row.n_news,
        "rationale": row.rationale,
        "facts": json.loads(row.facts_json or "[]"),
        "ts": row.ts.isoformat(),
    }


def advisor_params(session: Session) -> tuple[SpotAdvisorParams, int]:
    from app.engines.registry import active_params

    data = active_params(session, PARAMS_ENGINE, SpotAdvisorParams().model_dump())
    version = session.execute(
        select(StrategyParams.version)
        .where(StrategyParams.engine == PARAMS_ENGINE, StrategyParams.active.is_(True))
        .order_by(StrategyParams.version.desc())
    ).scalar()
    return SpotAdvisorParams(**data), int(version or 1)


def latest_backtest(session: Session) -> dict[str, Any] | None:
    row = (
        session.execute(
            select(BacktestRun)
            .where(BacktestRun.engine == BACKTEST_ENGINE)
            .order_by(BacktestRun.created_at.desc())
        )
        .scalars()
        .first()
    )
    if row is None:
        return None
    return {
        "run_id": row.run_id,
        "created_at": row.created_at.isoformat(),
        "metrics": json.loads(row.metrics_json or "{}"),
    }


# ---------------------------------------------------------------------------
# Snapshot


def compute_snapshot(
    session: Session,
    client: RevolutXApi,
    settings: Settings | None = None,
    *,
    now: int | None = None,
    funding_fn: FundingFn | None = None,
    sentiment: dict[str, float] | None = None,
    fear_greed_fn: Callable[[], int | None] | None = None,
    research_fn: ResearchFn | None = None,
) -> RevolutXSnapshot:
    from app.risk.killswitch import entries_allowed

    s = settings or get_settings()
    ts_ms = now if now is not None else now_ms()
    today = _ms_to_dt(ts_ms).date()
    params, version = advisor_params(session)
    warnings: list[str] = []

    balances = client.balances()
    pairs = client.pairs()
    tickers = ticker_map(client.tickers())
    rates = usd_rates(tickers)
    active_pairs = {
        k.replace("-", "/") for k, v in pairs.items() if str(v.get("status", "active")) == "active"
    }

    cash_rows: list[dict[str, Any]] = []
    cash_total = cash_avail = 0.0
    qty_by_asset: dict[str, tuple[float, float, float]] = {}
    for b in balances:
        cur = str(b.get("currency", "")).upper()
        total = _f(b.get("total")) or 0.0
        avail = _f(b.get("available")) or 0.0
        staked = _f(b.get("staked")) or 0.0
        if total + staked <= 0:
            continue
        if cur in CASH:
            rate = rates.get(cur)
            if rate is None:
                warnings.append(f"Pas de taux USD pour {cur} : solde ignore")
                continue
            cash_total += total * rate
            cash_avail += avail * rate
            cash_rows.append({"currency": cur, "qty": total, "value_usd": total * rate})
        else:
            qty_by_asset[cur] = (total + staked, avail, staked)

    # poche AutoCryptoBot reelle (ADR-030) : retiree du wallet analyse par le conseiller
    from app.engines.autobot_live import live_pocket_holdings

    pocket_qty, pocket_cash = live_pocket_holdings(session)
    # poche reelle de l'etage 3 de l'arene (ADR-041) : exclue de la meme facon
    from app.arena.live import pocket_holdings as arena_pocket_holdings

    arena_qty, arena_cash = arena_pocket_holdings(session)
    for asset, arena_q in arena_qty.items():
        pocket_qty[asset] = pocket_qty.get(asset, 0.0) + arena_q
    pocket_cash += arena_cash
    for asset, pocket_q in pocket_qty.items():
        if asset in qty_by_asset:
            total, avail, staked = qty_by_asset[asset]
            qty_by_asset[asset] = (
                max(total - pocket_q, 0.0),
                max(avail - pocket_q, 0.0),
                staked,
            )
            if qty_by_asset[asset][0] <= 1e-12:
                del qty_by_asset[asset]
    if pocket_cash > 0:
        cash_total = max(cash_total - pocket_cash, 0.0)
        cash_avail = max(cash_avail - pocket_cash, 0.0)
        owners = "AutoCryptoBot et AI Arena" if arena_qty or arena_cash > 0 else "AutoCryptoBot"
        warnings.append(
            f"Poche {owners} exclue des conseils : {pocket_cash:.2f} $ de cash et "
            f"{len(pocket_qty)} actif(s)"
        )

    orders = filled_orders(session)
    trades, lots = replay(orders, rates)
    unfee = session.execute(
        select(RevolutXOrder.id).where(RevolutXOrder.fee_checked.is_(False))
    ).all()
    if unfee:
        warnings.append(f"{len(unfee)} ordre(s) dont les frais reels ne sont pas encore lus")

    quotes: dict[str, tuple[str, float, float | None]] = {}
    for asset in qty_by_asset:
        q = asset_quote(asset, tickers, rates)
        if q is None:
            warnings.append(f"{asset} : aucune paire cotee sur Revolut X, valeur ignoree")
            continue
        quotes[asset] = q

    # Univers : actifs detenus + plus gros volumes + candidats satellite approuves
    volumes: dict[str, float] = {}
    for sym, t in tickers.items():
        base, _, quote = sym.partition("/")
        if base in CASH or quote not in rates or sym not in active_pairs:
            continue
        vol = (t["quote_volume_24h"] or 0.0) * rates[quote]
        volumes[base] = max(volumes.get(base, 0.0), vol)
    top = [a for a, _ in sorted(volumes.items(), key=lambda kv: -kv[1])[: params.universe_size]]
    satellite_tokens = {
        str(t).upper()
        for t in session.execute(
            select(Candidate.token).where(Candidate.status.in_(SATELLITE_APPROVED))
        ).scalars()
    }
    universe = list(dict.fromkeys([*quotes, *top, *sorted(satellite_tokens & set(volumes))]))
    for asset in universe:
        if asset not in quotes:
            q = asset_quote(asset, tickers, rates)
            if q is not None:
                quotes[asset] = q

    from app.engines.registry import load_universe

    majors = {u["base"] for u in load_universe(s)}
    from app.agents.revolutx_news import latest_sentiments

    names = currency_names(client)
    news_scores = latest_sentiments(session, _ms_to_dt(ts_ms))
    if sentiment is not None:
        sentiments = dict(sentiment)
    else:
        # score LLM des news par actif (ADR-022) prioritaire sur l'export quotidien de veille
        sentiments = {**recent_sentiment(s, today), **{a: r.score for a, r in news_scores.items()}}
    try:
        fundings = (funding_fn or bybit_funding)([a for a in universe if a in quotes])
    except Exception as exc:  # noqa: BLE001
        log.warning("revolutx_funding_unavailable", error=str(exc)[:200])
        fundings = {}

    assets: dict[str, AssetState] = {}
    for asset in universe:
        q = quotes.get(asset)
        if q is None:
            continue
        sym, price, spread = q
        try:
            candles = daily_candles(session, client, sym, ts_ms)
        except RevolutXError as exc:
            warnings.append(f"{asset} : bougies indisponibles ({exc.message[:80]})")
            candles = []
        assets[asset] = AssetState(
            asset=asset,
            price_usd=price,
            trend=trend_signals(candles, params),
            tradable=sym in active_pairs,
            spread=spread,
            sentiment=sentiments.get(asset),
            funding_annualized=fundings.get(asset),
            satellite_approved=asset in satellite_tokens,
            major=asset in majors,
            volume_24h_usd=volumes.get(asset),
        )

    holdings: dict[str, Holding] = {}
    for asset, (qty, avail, _staked) in qty_by_asset.items():
        if asset not in assets:
            continue
        lot: Lot | None = lots.get(asset)
        avg = lot.avg_cost_usd if lot else None
        holdings[asset] = Holding(
            asset=asset,
            qty=qty,
            available_qty=avail,
            cost_basis_usd=avg,
            known_qty=min(qty, lot.qty) if lot and avg is not None else 0.0,
        )

    total_value_est = cash_total + sum(
        h.qty * assets[a].price_usd for a, h in holdings.items() if a in assets
    )
    opp = opportunity_step(
        session,
        client,
        now=ts_ms,
        tickers=tickers,
        rates=rates,
        active_pairs=active_pairs,
        volumes=volumes,
        majors=majors,
        holdings=holdings,
        assets=assets,
        total_value=total_value_est,
        sentiments=sentiments,
        trend_params=params,
        research_fn=research_fn,
        warnings=warnings,
    )

    fear_greed = (fear_greed_fn or latest_fear_greed)()
    btc_trend = assets["BTC"].trend if "BTC" in assets else None
    ctx = AdvisorContext(
        entries_allowed=entries_allowed(session),
        btc_regime=btc_trend.regime if btc_trend else None,
        fear_greed=fear_greed if params.fear_greed_filter else None,
    )
    advice = recommend(assets, Wallet(holdings, cash_avail, cash_total), ctx, params)
    prices = {a: st.price_usd for a, st in assets.items()}
    stats = compute_stats(
        trades,
        lots,
        {a: h.qty for a, h in holdings.items()},
        prices,
        since_ts=ts_ms - 30 * DAY_MS,
    )

    wallet_rows: list[dict[str, Any]] = []
    for asset, h in holdings.items():
        asm = advice.assessments[asset]
        per: dict[str, Any] = next((r for r in stats["per_asset"] if r["asset"] == asset), {})
        wallet_rows.append(
            {
                "asset": asset,
                "symbol": quotes[asset][0],
                "qty": h.qty,
                "available_qty": h.available_qty,
                "staked_qty": qty_by_asset[asset][2],
                "price_usd": asm.price_usd,
                "value_usd": asm.value_usd,
                "weight": asm.current_weight,
                "avg_cost_usd": h.cost_basis_usd,
                "qty_unknown_cost": h.qty - h.known_qty,
                "unrealized_pnl_usd": per.get("unrealized_pnl_usd"),
                "unrealized_return": asm.unrealized_return,
                "score": asm.score,
                "stance": asm.stance,
                "target_weight": asm.target_weight,
                "components": asm.components,
                "vetoes": asm.vetoes,
                "reasons": asm.reasons,
            }
        )
    wallet_rows.sort(key=lambda r: -float(r["value_usd"]))

    market_rows: list[dict[str, Any]] = [
        {
            "asset": a,
            "symbol": quotes[a][0],
            "price_usd": asm.price_usd,
            "change_1d": _change_vs_close(assets[a], tickers.get(quotes[a][0])),
            "volume_24h_usd": volumes.get(a),
            "score": asm.score,
            "stance": asm.stance,
            "target_weight": asm.target_weight,
            "components": asm.components,
            "vetoes": asm.vetoes,
            "reasons": asm.reasons,
            "funding_annualized": assets[a].funding_annualized,
            "sentiment": assets[a].sentiment,
            "news": _news_out(news_scores.get(a)),
            "satellite_approved": assets[a].satellite_approved,
            "major": assets[a].major,
            "held": a in holdings,
        }
        for a, asm in advice.assessments.items()
    ]
    market_rows.sort(key=lambda r: -(float(r["score"]) if r["score"] is not None else -2.0))

    unpriced_balances = [a for a in qty_by_asset if a not in holdings]
    payload = {
        "generated_at": _ms_to_dt(ts_ms).isoformat(),
        "advice_only": True,
        "summary": advice.summary,
        "recommendations": [asdict(r) for r in advice.recommendations],
        "wallet": wallet_rows,
        "cash": sorted(cash_rows, key=lambda r: -float(r["value_usd"])),
        "market": market_rows,
        "stats": stats,
        "rates_usd": rates,
        "engines": _engines_context(
            ctx, fundings, sentiments, satellite_tokens, assets, session, news_scores
        ),
        "market_context": {
            "fear_greed": fear_greed,
            "fear_greed_label": fear_greed_label(fear_greed),
            "sentiment_mode": params.sentiment_mode,
        },
        "asset_names": {
            a: names.get(a, a) for a in [*assets, *(c["asset"] for c in opp["candidates"])]
        },
        "opportunities": opportunities_payload(session, s, opp, advice.recommendations),
        "backtest": _backtest_brief(session),
        "params": params.model_dump(),
        "params_version": version,
        "warnings": warnings,
        "unpriced_balances": unpriced_balances,
        "sync": _sync_out(sync_state(session)),
    }
    try:
        payload["profit"] = profit_block(
            session,
            client,
            orders,
            tickers,
            rates,
            total_value=float(advice.summary["total_value_usd"]),
            now=ts_ms,
        )
    except RevolutXError as exc:
        warnings.append(f"Courbe de profit indisponible ({exc.message[:80]})")
        payload["profit"] = None
    snap = RevolutXSnapshot(
        ts=_ms_to_dt(ts_ms),
        total_value_usd=float(advice.summary["total_value_usd"]),
        cash_usd=cash_total,
        invested_usd=float(advice.summary["invested_usd"]),
        realized_pnl_usd=stats["realized_pnl_usd"],
        unrealized_pnl_usd=stats["unrealized_pnl_usd"],
        n_recommendations=len(advice.recommendations),
        params_version=version,
        payload_json=json.dumps(payload, default=str),
    )
    session.add(snap)
    _prune_payloads(session, _ms_to_dt(ts_ms))
    session.flush()
    from app.revolutx.alerts import publish_snapshot_changes

    publish_snapshot_changes(session, snap)
    log.info(
        "revolutx_snapshot",
        value=round(snap.total_value_usd, 2),
        recommendations=snap.n_recommendations,
        universe=len(assets),
    )
    return snap


def daily_volumes(session: Session, symbol: str, since: int) -> list[tuple[int, float | None]]:
    """(debut du jour, volume en devise de base) des bougies stockees depuis `since`."""
    rows = session.execute(
        select(RevolutXCandle.ts, RevolutXCandle.volume)
        .where(RevolutXCandle.symbol == symbol, RevolutXCandle.ts >= since)
        .order_by(RevolutXCandle.ts)
    ).all()
    return [(int(r[0]), r[1]) for r in rows]


def fx_series(
    session: Session, client: RevolutXApi, currency: str, since: int, now: int
) -> dict[int, float]:
    """USD pour 1 unite de `currency`, jour par jour, par le croisement BTC-USD / BTC-devise."""
    usd = {c.ts: c.close for c in daily_candles(session, client, "BTC/USD", now, since)}
    other = {c.ts: c.close for c in daily_candles(session, client, f"BTC/{currency}", now, since)}
    return {d: usd[d] / other[d] for d in usd.keys() & other.keys() if other[d] > 0}


def profit_block(
    session: Session,
    client: RevolutXApi,
    orders: list[FilledOrder],
    tickers: dict[str, dict[str, float | None]],
    rates: dict[str, float],
    *,
    total_value: float,
    now: int,
) -> dict[str, Any]:
    """Courbe de profit de trading, argent reel transfere et decomposition (ADR-019)."""
    txs = transaction_dicts(session)
    transfers = fiat_transfers(txs)
    rewards = staking_rewards(txs)
    first_ts = min([o.ts for o in orders] + [t.ts for t in transfers], default=now)
    since = first_ts // DAY_MS * DAY_MS - DAY_MS
    currencies = {o.quote for o in orders} | {t.currency for t in transfers}
    fx = {c: fx_series(session, client, c, since, now) for c in sorted(currencies - USD_LIKE)}

    closes_usd: dict[str, dict[int, float]] = {}
    live: dict[str, float] = {}
    for asset in sorted({o.base for o in orders}):
        q = asset_quote(asset, tickers, rates)
        if q is None:
            continue
        sym, price, _spread = q
        live[asset] = price
        quote = sym.split("/")[1]
        conv = fx.get(quote, {})
        closes_usd[asset] = {
            c.ts: c.close * (1.0 if quote in USD_LIKE else conv.get(c.ts, rates.get(quote, 0.0)))
            for c in daily_candles(session, client, sym, now, since)
        }
    series = (
        daily_trading_profit(
            orders,
            closes_usd,
            fx,
            start_day=min(o.ts for o in orders),
            end_day=now,
            live_prices_usd=live,
        )
        if orders
        else []
    )
    summary = transfers_summary(transfers, fx, rates)
    reward_rows = []
    staking_value = 0.0
    for asset, qty in sorted(rewards.items()):
        q = asset_quote(asset, tickers, rates)
        value = qty * q[1] if q else None
        staking_value += value or 0.0
        reward_rows.append({"asset": asset, "qty": qty, "value_usd": value})
    trading = series[-1].cumulative_usd if series else 0.0
    money_in = float(summary["net_usd"])
    profit = total_value - money_in
    return {
        "kpi": {
            "money_in_usd": money_in,
            "money_in_usd_now": summary["net_usd_now"],
            "money_in_by_currency": summary["by_currency"],
            "deposits_usd": summary["deposits_usd"],
            "withdrawals_usd": summary["withdrawals_usd"],
            "spot_value_usd": total_value,
            "profit_usd": profit,
            "trading_profit_usd": trading,
            "staking_value_usd": staking_value,
            "other_usd": profit - trading - staking_value,
        },
        "series": [
            {
                "date": _ms_to_dt(d.day).date().isoformat(),
                "profit_usd": d.profit_usd,
                "cumulative_usd": d.cumulative_usd,
                "realized_usd": d.realized_usd,
                "fees_usd": d.fees_usd,
                "book_value_usd": d.book_value_usd,
            }
            for d in series
        ],
        "transfers": [
            {
                "id": t.id,
                "ts": _ms_to_dt(t.ts).isoformat(),
                "currency": t.currency,
                "amount": t.amount,
            }
            for t in reversed(transfers)
        ],
        "rewards": reward_rows,
        "missing_rates": summary["missing_rates"],
    }


def _change_vs_close(st: AssetState, t: dict[str, float | None] | None) -> float | None:
    """Variation du prix courant par rapport a la derniere cloture journaliere."""
    if st.trend is None or t is None or not t["mid"] or st.trend.close <= 0:
        return None
    return t["mid"] / st.trend.close - 1.0


def _engines_context(
    ctx: AdvisorContext,
    fundings: dict[str, float],
    sentiments: dict[str, float],
    satellite_tokens: set[str],
    assets: dict[str, AssetState],
    session: Session,
    news_scores: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    tradable_sat = sorted(t for t in satellite_tokens if t in assets)
    bt = latest_backtest(session)
    verdict = (bt or {}).get("metrics", {}).get("verdict") if bt else None
    return [
        {
            "id": "spot_advisor",
            "status": "ok",
            "detail": f"{len(assets)} actifs evalues sur bougies journalieres Revolut X",
        },
        {
            "id": "freqtrade",
            "status": "info",
            "detail": "TrendEmaCross et TrendDonchian transposees en journalier "
            "(rejetees hors echantillon en horaire, ADR-012)",
        },
        {
            "id": "core",
            "status": "ok" if fundings else "info",
            "detail": f"funding 7 j Bybit lu pour {len(fundings)} actif(s)",
        },
        {
            "id": "veille",
            "status": "ok" if sentiments else "info",
            "detail": f"{len(sentiments)} score(s) de sentiment de moins de 3 jours",
        },
        {
            "id": "news",
            "status": "ok" if news_scores else "info",
            "detail": f"{len(news_scores or {})} actif(s) note(s) par le LLM sur les news de 48 h "
            "(entree prudente uniquement, ADR-022)",
        },
        {
            "id": "satellite",
            "status": "ok" if tradable_sat else "info",
            "detail": f"{len(satellite_tokens)} candidat(s) approuve(s), "
            f"{len(tradable_sat)} tradable(s) sur Revolut X",
        },
        {
            "id": "risk",
            "status": "ok" if ctx.entries_allowed else "blocked",
            "detail": "kill switch inactif"
            if ctx.entries_allowed
            else "kill switch actif : achats bloques",
        },
        {
            "id": "backtest",
            "status": "ok" if verdict == "positive" else ("info" if bt is None else "warning"),
            "detail": "aucun backtest du conseiller (make backtest-revolutx)"
            if bt is None
            else f"verdict : {verdict}",
        },
    ]


def _backtest_brief(session: Session) -> dict[str, Any] | None:
    bt = latest_backtest(session)
    if bt is None:
        return None
    m = bt["metrics"]
    keys = ("start", "end", "total_return", "annualized_return", "sharpe", "max_drawdown")
    return {
        "run_id": bt["run_id"],
        "verdict": m.get("verdict"),
        **{k: m.get(k) for k in keys},
        "benchmarks": m.get("benchmarks") or {},
        "periods": m.get("periods") or [],
    }


def _sync_out(st: RevolutXSyncState) -> dict[str, Any]:
    return {
        "backfill_done": st.backfill_done and st.tx_backfill_done,
        "backfill_from": _ms_to_dt(st.backfill_from_ms).isoformat()
        if st.backfill_from_ms
        else None,
        "synced_until": _ms_to_dt(st.synced_until_ms).isoformat() if st.synced_until_ms else None,
        "last_sync_at": st.last_sync_at.isoformat() if st.last_sync_at else None,
        "last_error": st.last_error,
    }


def _prune_payloads(session: Session, now: datetime) -> None:
    cutoff = now - timedelta(days=PAYLOAD_RETENTION_DAYS)
    for row in session.execute(
        select(RevolutXSnapshot).where(
            RevolutXSnapshot.ts < cutoff, RevolutXSnapshot.payload_json != "{}"
        )
    ).scalars():
        row.payload_json = "{}"


def latest_snapshot(session: Session) -> RevolutXSnapshot | None:
    return (
        session.execute(
            select(RevolutXSnapshot)
            .where(RevolutXSnapshot.payload_json != "{}")
            .order_by(RevolutXSnapshot.ts.desc(), RevolutXSnapshot.id.desc())
        )
        .scalars()
        .first()
    )


def trade_rows(session: Session, rates: dict[str, float], limit: int = 500) -> list[dict[str, Any]]:
    """Historique des ordres executes avec PnL realise, du plus recent au plus ancien."""
    rows = {r.id: r for r in session.execute(select(RevolutXOrder)).scalars()}
    trades, _ = replay(filled_orders(session), rates)
    out: list[dict[str, Any]] = []
    for t in reversed(trades):
        r = rows.get(t.order.id)
        out.append(
            {
                "id": t.order.id,
                "ts": _ms_to_dt(t.order.ts).isoformat(),
                "symbol": f"{t.order.base}/{t.order.quote}",
                "asset": t.order.base,
                "side": t.order.side,
                "order_type": r.order_type if r else "",
                "qty": t.order.qty,
                "price": t.order.price,
                "quote": t.order.quote,
                "value_usd": None if t.skipped else t.value_usd,
                "fee_usd": None if t.skipped else t.fee_usd,
                "fee_known": bool(r and r.fee_checked),
                "realized_pnl_usd": t.realized_pnl_usd,
                "return_pct": t.return_pct,
                "cost_basis_usd": t.cost_basis_usd,
                "unmatched_qty": t.unmatched_qty,
            }
        )
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Rafraichissement (API, job) et remontee d'historique en arriere-plan

_backfill_lock = threading.Lock()


def refresh(
    session: Session,
    settings: Settings | None = None,
    client: RevolutXApi | None = None,
    *,
    backfill_weeks: int | None = 0,
    fee_limit: int | None = 50,
    funding_fn: FundingFn | None = None,
) -> RevolutXSnapshot:
    s = settings or get_settings()
    own = client is None
    api: RevolutXApi = client or build_client(s)
    try:
        from app.revolutx.alerts import record_sync_result

        st = sync_state(session)
        try:
            sync_orders(session, api, backfill_weeks=backfill_weeks)
            sync_transactions(session, api, backfill_windows=0)
            fetch_fees(session, api, limit=fee_limit)
            record_sync_result(None)
        except RevolutXError as exc:
            st.last_error = str(exc)[:500]
            log.warning("revolutx_sync_failed", error=st.last_error)
            record_sync_result(st.last_error)
        return compute_snapshot(session, api, s, funding_fn=funding_fn)
    finally:
        if own and isinstance(api, RevolutXClient):
            api.close()


def backfill_running() -> bool:
    return _backfill_lock.locked()


def run_full_sync() -> dict[str, Any]:
    """Remontee complete de l'historique puis nouveau snapshot. Un seul passage a la fois."""
    from app.core.db import session_scope

    if not is_configured() or not _backfill_lock.acquire(blocking=False):
        return {"skipped": True}
    try:
        client = build_client()
        try:
            with session_scope() as s:
                report = sync_orders(s, client, backfill_weeks=None, commit=True)
                s.commit()
                report["transactions"] = sync_transactions(
                    s, client, backfill_windows=None, commit=True
                )["transactions"]
                s.commit()
                report["fees"] = fetch_fees(s, client, limit=None)
                s.commit()
                compute_snapshot(s, client)
            return report
        finally:
            client.close()
    except Exception as exc:  # noqa: BLE001
        from app.revolutx.alerts import record_sync_result

        log.warning("revolutx_full_sync_failed", error=str(exc)[:300])
        with session_scope() as s:
            sync_state(s).last_error = str(exc)[:500]
        record_sync_result(str(exc))
        return {"error": str(exc)[:300]}
    finally:
        _backfill_lock.release()


def start_full_sync_thread() -> bool:
    if backfill_running():
        return False
    threading.Thread(target=run_full_sync, name="revolutx-sync", daemon=True).start()
    return True


def news_scoring_pass(session: Session) -> dict[str, Any]:
    """Score LLM des news pour les actifs du dernier calcul (6 h minimum entre deux appels)."""
    from app.agents.revolutx_news import score_assets

    snap = latest_snapshot(session)
    if snap is None:
        return {"scored": 0, "assets_with_news": 0, "skipped": True}
    names = json.loads(snap.payload_json).get("asset_names") or {}
    if not names:
        return {"scored": 0, "assets_with_news": 0, "skipped": True}
    return score_assets(session, names)


# ---------------------------------------------------------------------------
# Opportunites speculatives (ADR-023)


def asset_research(session: Session, assets: list[str], now: datetime) -> dict[str, Any]:
    """Donnees de recherche fusionnees par actif (collecteurs `app/research`)."""
    from app.research.store import latest_asset_research

    return dict(latest_asset_research(session, assets, now))


def opportunity_params(session: Session) -> Any:
    from app.engines.registry import active_params
    from app.strategies.opportunities import OpportunityParams

    data = active_params(session, OPPORTUNITY_PARAMS_ENGINE, OpportunityParams().model_dump())
    return OpportunityParams(**data)


def _momentum(candles: list[Candle], days: int = 30) -> float | None:
    if len(candles) <= days or candles[-days - 1].close <= 0:
        return None
    return candles[-1].close / candles[-days - 1].close - 1.0


def _volume_ratio(session: Session, symbol: str, now: int) -> float | None:
    last_closed = (now // DAY_MS) * DAY_MS - DAY_MS
    vols = [v for _, v in daily_volumes(session, symbol, last_closed - 29 * DAY_MS)]
    if len(vols) < 20 or any(v is None for v in vols):
        return None
    clean = [float(v) for v in vols if v is not None]
    avg30 = sum(clean) / len(clean)
    avg7 = sum(clean[-7:]) / len(clean[-7:])
    return avg7 / avg30 if avg30 > 0 else None


def opportunity_step(
    session: Session,
    client: RevolutXApi,
    *,
    now: int,
    tickers: dict[str, dict[str, float | None]],
    rates: dict[str, float],
    active_pairs: set[str],
    volumes: dict[str, float],
    majors: set[str],
    holdings: dict[str, Holding],
    assets: dict[str, AssetState],
    total_value: float,
    sentiments: dict[str, float],
    trend_params: SpotAdvisorParams,
    research_fn: ResearchFn | None,
    warnings: list[str],
) -> dict[str, Any]:
    """Evalue les actifs peu connus et marque les opportunites retenues dans `assets`."""
    from dataclasses import replace

    from app.agents.opportunity_study import latest_studies, to_ai_study
    from app.strategies.opportunities import OpportunityInput, assess_opportunities

    params = opportunity_params(session)
    ranked = sorted(
        (
            a
            for a, v in volumes.items()
            if a not in CASH and a not in majors and v >= params.min_volume_usd
        ),
        key=lambda a: -volumes[a],
    )[:OPPORTUNITY_CANDIDATES]
    btc_candles: list[Candle] = []
    if "BTC/USD" in tickers:
        try:
            btc_candles = daily_candles(session, client, "BTC/USD", now)
        except RevolutXError:
            btc_candles = []
    btc_momentum = _momentum(btc_candles)
    dt_now = _ms_to_dt(now)
    try:
        research = (research_fn or asset_research)(session, ranked, dt_now) if ranked else {}
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Recherche de marche indisponible ({str(exc)[:80]})")
        research = {}
    studies = latest_studies(session, dt_now)
    inputs: list[OpportunityInput] = []
    quotes: dict[str, tuple[str, float, float | None]] = {}
    trends: dict[str, Any] = {}
    for asset in ranked:
        q = asset_quote(asset, tickers, rates)
        if q is None:
            continue
        sym = q[0]
        try:
            candles = daily_candles(session, client, sym, now)
        except RevolutXError:
            continue
        quotes[asset] = q
        trend = trend_signals(candles, trend_params)
        trends[asset] = trend
        study = studies.get(asset)
        inputs.append(
            OpportunityInput(
                asset=asset,
                major=False,
                volume_24h_usd=volumes.get(asset),
                history_days=len(candles),
                trend=trend,
                momentum_30d=_momentum(candles),
                btc_momentum_30d=btc_momentum,
                volume_ratio_7_30=_volume_ratio(session, sym, now),
                research=research.get(asset),
                news_sentiment=sentiments.get(asset),
                ai=to_ai_study(study) if study is not None else None,
            )
        )
    held_alt = (
        sum(
            h.qty * assets[a].price_usd
            for a, h in holdings.items()
            if a in assets and not assets[a].major
        )
        / total_value
        if total_value > 0
        else 0.0
    )
    results = assess_opportunities(inputs, params, held_alt)
    for r in results:
        if not r.selected or r.asset not in quotes:
            continue
        sym, price, spread = quotes[r.asset]
        if r.asset in assets:
            assets[r.asset] = replace(
                assets[r.asset], opportunity=True, opportunity_score=r.total_score
            )
        else:
            assets[r.asset] = AssetState(
                asset=r.asset,
                price_usd=price,
                trend=trends.get(r.asset),
                tradable=sym in active_pairs,
                spread=spread,
                sentiment=sentiments.get(r.asset),
                major=False,
                volume_24h_usd=volumes.get(r.asset),
                opportunity=True,
                opportunity_score=r.total_score,
            )
    return {
        "results": results,
        "research": research,
        "quotes": quotes,
        "studies": studies,
        "held_alt_weight": held_alt,
        "volumes": {a: volumes.get(a) for a in ranked},
        "params": params,
        "candidates": [{"asset": r.asset} for r in results],
    }


def opportunities_payload(
    session: Session, settings: Settings, opp: dict[str, Any], recommendations: list[Any]
) -> dict[str, Any]:
    params = opp["params"]
    recommended = {r.asset for r in recommendations if r.rule == "opportunity_buy"}
    rows = []
    results = opp["results"]
    keep = [r for r in results if r.selected] + [r for r in results if not r.selected]
    for r in keep[:15]:
        res = opp["research"].get(r.asset)
        q = opp["quotes"].get(r.asset)
        study = opp["studies"].get(r.asset)
        rows.append(
            {
                "asset": r.asset,
                "name": (res.name if res is not None and res.name else r.asset),
                "symbol": q[0] if q else None,
                "price_usd": q[1] if q else None,
                "volume_24h_usd": opp["volumes"].get(r.asset),
                "market_cap_usd": res.market_cap_usd if res is not None else None,
                "market_cap_rank": res.market_cap_rank if res is not None else None,
                "selected": r.selected,
                "recommended": r.asset in recommended,
                "filters_passed": r.filters_passed,
                "checks": [asdict(c) for c in r.checks],
                "quant_score": r.quant_score,
                "quant_components": r.quant_components,
                "ai_score": r.ai_score,
                "total_score": r.total_score,
                "reasons": list(r.reasons),
                "warnings": list(r.warnings),
                "catalysts": [
                    {"fact": f, "source": src, "tier": tier} for f, src, tier in r.catalysts
                ],
                "risks": list(r.risks),
                "thesis": r.thesis,
                "studied_at": study.ts.isoformat() if study is not None else None,
            }
        )
    return {
        "candidates": rows,
        "pocket": {
            "held_alt_weight": opp["held_alt_weight"],
            "pocket_max": params.pocket_max,
            "weight": params.weight,
            "max_picks": params.max_picks,
        },
        "params": params.model_dump(),
        "sources": sources_status(session, settings, opp["research"]),
    }


def sources_status(
    session: Session, settings: Settings, research: dict[str, Any]
) -> list[dict[str, Any]]:
    """Etat des sources par niveau de confiance (ADR-023)."""
    from app.agents.opportunity_study import source_tier
    from app.models import News

    since = datetime.now(UTC) - timedelta(days=30)
    counts: dict[str, int] = {}
    recent: dict[str, int] = {}
    day_ago = datetime.now(UTC) - timedelta(hours=48)
    for n in session.execute(select(News).where(News.published_at >= since)).scalars():
        tier = source_tier(n.source, getattr(n, "tier", None))
        counts[tier] = counts.get(tier, 0) + 1
        if n.published_at >= day_ago:
            recent[tier] = recent.get(tier, 0) + 1

    def status(n: int) -> str:
        return "ok" if n > 0 else "info"

    with_tvl = sum(
        1 for r in research.values() if r.tvl_usd is not None or r.fees_30d_usd is not None
    )
    with_cap = sum(1 for r in research.values() if r.market_cap_usd is not None)
    with_unlock = sum(1 for r in research.values() if r.unlock_known)
    with_dex = sum(1 for r in research.values() if r.dex_liquidity_usd is not None)
    return [
        {
            "id": "exchanges",
            "label": "Annonces Binance, OKX, Bybit, Coinbase, Kraken",
            "tier": "exchange",
            "status": status(counts.get("exchange", 0)),
            "detail": f"{counts.get('exchange', 0)} annonce(s) sur 30 j",
        },
        {
            "id": "cryptopanic",
            "label": "CryptoPanic (votes bullish / bearish)",
            "tier": "aggregator",
            "status": "missing_key"
            if not settings.cryptopanic_api_key
            else status(recent.get("aggregator", 0)),
            "detail": "saisir la cle gratuite dans Configuration"
            if not settings.cryptopanic_api_key
            else f"{recent.get('aggregator', 0)} news sur 48 h",
        },
        {
            "id": "defillama",
            "label": "DefiLlama (TVL, revenus, unlocks)",
            "tier": "data",
            "status": status(with_tvl + with_unlock),
            "detail": f"TVL ou revenus pour {with_tvl} candidat(s), unlocks pour {with_unlock}",
        },
        {
            "id": "coingecko",
            "label": "CoinGecko (capitalisation, rang, GitHub)",
            "tier": "data",
            "status": status(with_cap),
            "detail": f"{with_cap} candidat(s) couverts",
        },
        {
            "id": "dexscreener",
            "label": "DexScreener (liquidite)",
            "tier": "data",
            "status": status(with_dex),
            "detail": f"{with_dex} candidat(s) couverts",
        },
        {
            "id": "media",
            "label": "CoinDesk, The Block, Cointelegraph, Decrypt...",
            "tier": "media",
            "status": status(recent.get("media", 0)),
            "detail": f"{recent.get('media', 0)} news sur 48 h",
        },
        {
            "id": "newsletters",
            "label": "Newsletters (Daily Gwei, Bankless, Milk Road...)",
            "tier": "newsletter",
            "status": status(counts.get("newsletter", 0)),
            "detail": f"{counts.get('newsletter', 0)} numero(s) sur 30 j",
        },
        {
            "id": "whales",
            "label": "Arkham, Nansen (whales)",
            "tier": "data",
            "status": "unavailable",
            "detail": "API payantes, non branchees",
        },
        {
            "id": "social",
            "label": "X, Telegram, YouTube",
            "tier": "social",
            "status": "unavailable",
            "detail": "non ingeres : bruit, sentiment uniquement jamais un fait",
        },
    ]


def opportunity_study_pass(session: Session, now: datetime | None = None) -> dict[str, Any]:
    """Etude IA des meilleurs candidats du dernier calcul (12 h minimum entre deux etudes)."""
    from app.agents.opportunity_study import study_opportunities

    snap = latest_snapshot(session)
    if snap is None:
        return {"studied": 0, "candidates": 0, "skipped": True}
    payload = json.loads(snap.payload_json)
    opp = payload.get("opportunities") or {}
    min_quant = float((opp.get("params") or {}).get("min_quant_score", 50.0))
    rows = [
        c
        for c in opp.get("candidates") or []
        if c.get("filters_passed") and float(c.get("quant_score") or 0) >= min_quant
    ]
    rows.sort(key=lambda c: -float(c.get("quant_score") or 0))
    assets = [c["asset"] for c in rows]
    now = now or datetime.now(UTC)
    research = asset_research(session, assets, now) if assets else {}
    candidates = [
        {
            "asset": c["asset"],
            "name": c.get("name") or c["asset"],
            "research": research.get(c["asset"]),
            "quant": {
                "quant_score": c.get("quant_score"),
                "components": c.get("quant_components"),
                "checks": c.get("checks"),
            },
        }
        for c in rows
    ]
    return study_opportunities(session, candidates, now=now)
