# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Moteur AutoCryptoBot (ADR-028, ADR-030). Mode ombre : decisions sur les prix Revolut X, livre
virtuel, aucun ordre. Mode reel : ordres du livre "ia" via engines/autobot_live.py. Aucun appel
LLM ici (les vues IA sont lues en base).

Chaque cycle tient deux livres : "ia" (decisions du bot) et "sans_ia" (memes regles, IA neutre),
pour mesurer ce que l'IA apporte ou coute ; le livre "sans_ia" reste simule meme en reel.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.notify import Notification, page_url, publish
from app.models import (
    AssetSentiment,
    AutobotAiView,
    AutobotBook,
    AutobotDecision,
    AutobotOrder,
    AutobotPosition,
    AutobotRun,
    RevolutXSnapshot,
)
from app.risk.autobot_limits import AutobotLimits, BreakerInput, check_breakers, validate_budget
from app.strategies.autobot import (
    AssetView,
    AutobotParams,
    BotContext,
    BotSignal,
    Pocket,
    Position,
    apply_signals,
    decide,
)
from app.strategies.indicators import ema
from app.strategies.spot_advisor import SpotAdvisorParams, trend_signals

log = get_logger(__name__)

ENGINE_NAME = "autobot"
BOOKS = ("ia", "sans_ia")
ACTIVE = ("running", "paused")
HOUR_MS = 3_600_000
DAY_MS = 86_400_000
HOURLY_FAST, HOURLY_SLOW = 20, 50
STOP_RULES = frozenset({"hard_stop", "stop_loss"})
MIN_SHADOW_DAYS = 7  # etape 7.3 : verification technique avant tout passage en reel


class MarketClient(Protocol):
    def tickers(self, symbols: list[str] | None = None) -> list[dict[str, Any]]: ...

    def candles(
        self, symbol: str, interval: int, since: int, until: int
    ) -> list[dict[str, Any]]: ...


# ---------------------------------------------------------------------------
# Runs


def autobot_params(session: Session) -> tuple[AutobotParams, int]:
    from app.engines.registry import active_params
    from app.models import StrategyParams

    data = active_params(session, ENGINE_NAME, AutobotParams().model_dump())
    version = session.execute(
        select(func.max(StrategyParams.version)).where(
            StrategyParams.engine == ENGINE_NAME, StrategyParams.active.is_(True)
        )
    ).scalar()
    return AutobotParams(**data), int(version or 1)


def active_run(session: Session) -> AutobotRun | None:
    return session.execute(
        select(AutobotRun).where(AutobotRun.status.in_(ACTIVE)).order_by(AutobotRun.id.desc())
    ).scalar_one_or_none()


def latest_payload(session: Session) -> dict[str, Any]:
    snap = session.execute(
        select(RevolutXSnapshot)
        .where(RevolutXSnapshot.payload_json != "{}")
        .order_by(RevolutXSnapshot.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    data: dict[str, Any] = json.loads(snap.payload_json) if snap else {}
    return data


def start_run(session: Session, budget_eur: float, now: datetime | None = None) -> AutobotRun:
    """Nouveau run en mode ombre. Un seul run actif ; budget <= 200 EUR (plafond code)."""
    validate_budget(budget_eur)
    if active_run(session) is not None:
        raise ValueError("un run AutoCryptoBot est deja actif : l'arreter d'abord")
    eur_usd = float((latest_payload(session).get("rates_usd") or {}).get("EUR") or 0.0)
    if eur_usd <= 0:
        raise ValueError("taux EUR/USD inconnu : actualiser la page Revolut X d'abord")
    _, version = autobot_params(session)
    budget_usd = round(budget_eur * eur_usd, 2)
    run = AutobotRun(
        created_at=now or datetime.now(UTC),
        mode="shadow",
        status="running",
        budget_eur=budget_eur,
        budget_usd=budget_usd,
        eur_usd=eur_usd,
        params_version=version,
    )
    session.add(run)
    session.flush()
    for book in BOOKS:
        session.add(
            AutobotBook(run_id=run.id, book=book, cash_usd=budget_usd, equity_usd=budget_usd)
        )
    session.flush()
    publish(
        Notification(
            category="autobot",
            severity="info",
            title=f"OMBRE : AutoCryptoBot demarre ({budget_eur:.2f} EUR)",
            body="Mode ombre : decisions reelles, livre virtuel, aucun ordre envoye.",
            url=page_url("/autobot"),
        )
    )
    return run


def set_status(session: Session, run: AutobotRun, status: str, reason: str | None = None) -> None:
    run.status = status
    run.pause_reason = reason
    if status == "stopped":
        run.stopped_at = datetime.now(UTC)
    session.flush()


# ---------------------------------------------------------------------------
# Donnees de marche


def hourly_trend(raw: list[dict[str, Any]], now_ms: int) -> tuple[int | None, int | None]:
    """Tendance horaire (EMA 20 vs 50, bougies cloturees) et debut de la derniere cloturee."""
    closed = [c for c in raw if int(c["start"]) + HOUR_MS <= now_ms]
    closes = [float(c["close"]) for c in closed]
    if len(closes) < HOURLY_SLOW:
        return None, int(closed[-1]["start"]) if closed else None
    fast = ema(closes, HOURLY_FAST)[-1]
    slow = ema(closes, HOURLY_SLOW)[-1]
    if fast is None or slow is None:
        return None, int(closed[-1]["start"])
    return (1 if fast > slow else -1), int(closed[-1]["start"])


def _universe(session: Session, payload: dict[str, Any], held: set[str]) -> dict[str, bool]:
    """Actif -> opportunite ? Majeures de data/pairs.json, candidats filtres OK, positions."""
    from app.core.config import get_settings
    from app.engines.registry import load_universe

    out = {str(u["base"]): False for u in load_universe(get_settings())}
    for c in (payload.get("opportunities") or {}).get("candidates") or []:
        if c.get("filters_passed"):
            out.setdefault(str(c["asset"]), True)
    for a in held:
        out.setdefault(a, False)
    return out


def build_views(
    session: Session, client: MarketClient, now: datetime, payload: dict[str, Any], held: set[str]
) -> tuple[dict[str, AssetView], dict[str, Any]]:
    from app.agents.revolutx_news import latest_sentiments
    from app.revolutx import service

    now_ms = int(now.timestamp() * 1000)
    tickers = service.ticker_map(client.tickers())
    rates = service.usd_rates(tickers)
    candidates = {
        str(c["asset"]): c for c in (payload.get("opportunities") or {}).get("candidates") or []
    }
    views_ai = _latest_ai_views(session, now)
    sentiments: dict[str, AssetSentiment] = latest_sentiments(session, now)
    advisor = SpotAdvisorParams()
    views: dict[str, AssetView] = {}
    daily_ages: list[float] = []
    hourly_ages: list[float] = []
    for asset, is_opp in _universe(session, payload, held).items():
        q = service.asset_quote(asset, tickers, rates)
        if q is None:
            continue
        symbol, price, spread = q
        try:
            daily_bars = service.daily_candles(session, client, symbol, now_ms)  # type: ignore[arg-type]
            raw_hourly = client.candles(symbol, 60, now_ms - 72 * HOUR_MS, now_ms)
        except Exception as exc:  # noqa: BLE001 - un actif en erreur ne bloque pas le cycle
            log.warning("autobot_market_failed", asset=asset, error=str(exc)[:200])
            continue
        daily = trend_signals(daily_bars, advisor)
        if daily_bars:
            daily_ages.append((now_ms - (daily_bars[-1].ts + DAY_MS)) / HOUR_MS)
        h_trend, last_hour = hourly_trend(raw_hourly, now_ms)
        if last_hour is not None:
            hourly_ages.append((now_ms - (last_hour + HOUR_MS)) / HOUR_MS)
        ai = views_ai.get(asset)
        cand = candidates.get(asset) or {}
        sent = sentiments.get(asset)
        views[asset] = AssetView(
            asset=asset,
            price_usd=price,
            daily=daily,
            hourly_trend=h_trend,
            major=not is_opp,
            opportunity=is_opp,
            filters_passed=bool(cand.get("filters_passed")),
            quant_score=float(cand["quant_score"]) if cand.get("quant_score") is not None else None,
            conviction=ai.conviction if ai else None,
            conviction_age_h=(now - ai.ts).total_seconds() / 3600 if ai else None,
            sentiment=sent.score if sent else None,
            spread=spread,
        )
    meta = {
        "daily_age_h": min(daily_ages) if daily_ages else None,
        "hourly_age_h": min(hourly_ages) if hourly_ages else None,
        "n_assets": len(views),
    }
    return views, meta


def _latest_ai_views(session: Session, now: datetime) -> dict[str, AutobotAiView]:
    rows = session.execute(
        select(AutobotAiView)
        .where(AutobotAiView.ts >= now - timedelta(hours=48), AutobotAiView.ts <= now)
        .order_by(AutobotAiView.ts)
    ).scalars()
    return {r.asset: r for r in rows}


# ---------------------------------------------------------------------------
# Livres


def load_pocket(session: Session, run: AutobotRun, book: str) -> tuple[AutobotBook, Pocket]:
    row = session.get(AutobotBook, (run.id, book))
    if row is None:
        raise ValueError(f"livre {book} absent du run {run.id}")
    positions = {
        p.asset: Position(p.asset, p.qty, p.avg_cost_usd, p.tp_done)
        for p in session.execute(
            select(AutobotPosition).where(
                AutobotPosition.run_id == run.id, AutobotPosition.book == book
            )
        ).scalars()
    }
    return row, Pocket(cash_usd=row.cash_usd, positions=positions)


def _equity(pocket: Pocket, prices: dict[str, float]) -> float:
    return pocket.cash_usd + sum(
        p.qty * prices.get(a, p.avg_cost_usd) for a, p in pocket.positions.items()
    )


def save_pocket(
    session: Session, run: AutobotRun, book_row: AutobotBook, before: Pocket, after: Pocket
) -> None:
    book_row.cash_usd = after.cash_usd
    for asset in set(before.positions) - set(after.positions):
        row = session.get(AutobotPosition, (run.id, book_row.book, asset))
        if row is not None:
            session.delete(row)
    for asset, pos in after.positions.items():
        row = session.get(AutobotPosition, (run.id, book_row.book, asset))
        if row is None:
            session.add(
                AutobotPosition(
                    run_id=run.id,
                    book=book_row.book,
                    asset=asset,
                    qty=pos.qty,
                    avg_cost_usd=pos.avg_cost_usd,
                    tp_done=pos.tp_done,
                )
            )
        else:
            row.qty, row.avg_cost_usd, row.tp_done = pos.qty, pos.avg_cost_usd, pos.tp_done


def _record_orders(
    session: Session,
    run: AutobotRun,
    book: str,
    decision_id: int | None,
    signals: list[BotSignal],
    before: Pocket,
    now: datetime,
) -> None:
    for s in signals:
        realized = None
        if s.action == "sell" and s.asset in before.positions:
            cost = before.positions[s.asset].avg_cost_usd
            realized = s.qty * (s.price_usd - cost) - s.est_fee_usd - s.est_slippage_usd
        session.add(
            AutobotOrder(
                run_id=run.id,
                book=book,
                decision_id=decision_id,
                ts=now,
                mode="shadow",  # ordres simules (ombre ou livre contrefactuel)
                action=s.action,
                asset=s.asset,
                qty=s.qty,
                price_usd=s.price_usd,
                amount_usd=s.amount_usd,
                fee_usd=s.est_fee_usd,
                slippage_usd=s.est_slippage_usd,
                rule=s.rule,
                realized_pnl_usd=realized,
                inputs_json=json.dumps({"reasons": s.reasons, **s.inputs}, default=str),
            )
        )


def _orders_counts(session: Session, run: AutobotRun, now: datetime) -> tuple[int, int]:
    start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    today = session.execute(
        select(func.count(AutobotOrder.id)).where(
            AutobotOrder.run_id == run.id,
            AutobotOrder.book == "ia",
            AutobotOrder.ts >= start,
            AutobotOrder.status != "blocked",  # jamais envoye : hors anti-emballement (ADR-043)
        )
    ).scalar()
    recent = session.execute(
        select(AutobotOrder.asset, func.count(AutobotOrder.id))
        .where(
            AutobotOrder.run_id == run.id,
            AutobotOrder.book == "ia",
            AutobotOrder.ts >= now - timedelta(minutes=10),
            AutobotOrder.status != "blocked",
        )
        .group_by(AutobotOrder.asset)
    ).all()
    return int(today or 0), max((int(n) for _a, n in recent), default=0)


# ---------------------------------------------------------------------------
# Cycle


def run_cycle(
    session: Session,
    client: MarketClient,
    now: datetime | None = None,
    kind: str = "hourly",
    limits: AutobotLimits | None = None,
) -> dict[str, Any]:
    from app.engines import autobot_live as live_mod
    from app.risk.killswitch import entries_allowed

    now = now or datetime.now(UTC)
    run = active_run(session)
    if run is None:
        return {"skipped": "no_run"}
    live = run.mode == "live"
    tag = "REEL" if live else "OMBRE"
    limits = limits or AutobotLimits()
    params, _version = autobot_params(session)
    payload = latest_payload(session)
    ctx: dict[str, Any] | None = None
    live_client = cast("live_mod.LiveClient", client)
    if live:
        ctx = live_mod.market_context(live_client)
        live_mod.sync_live_orders(session, live_client, run, now, ctx["rates"])
    books = {b: load_pocket(session, run, b) for b in BOOKS}
    held = {a for _row, pocket in books.values() for a in pocket.positions}
    views, meta = build_views(session, client, now, payload, held)
    prices = {a: v.price_usd for a, v in views.items()}
    today = now.date().isoformat()

    def book_equity(book: str, pocket: Pocket) -> float:
        eq = _equity(pocket, prices)
        if live and book == "ia":
            eq += live_mod.pocket_reservations(session, run, prices)
        return eq

    equities: dict[str, float] = {}
    for book, (row, pocket) in books.items():
        eq = book_equity(book, pocket)
        if row.day != today:
            row.day, row.day_start_equity_usd = today, eq
        equities[book] = eq

    ia_row = books["ia"][0]
    orders_today, same_asset = _orders_counts(session, run, now)
    kill = not entries_allowed(session)
    mismatch, cash_missing = (
        live_mod.account_checks(session, run, ctx) if live and ctx else (False, False)
    )
    breakers = check_breakers(
        BreakerInput(
            budget_usd=run.budget_usd,
            equity_usd=equities["ia"],
            day_start_equity_usd=ia_row.day_start_equity_usd or equities["ia"],
            orders_today=orders_today,
            max_orders_same_asset_10min=same_asset,
            consecutive_refusals=run.consecutive_refusals if live else 0,
            kill_switch=kill,
            ledger_mismatch=mismatch,
            cash_missing=cash_missing,
            daily_candle_age_h=meta["daily_age_h"],
            hourly_candle_age_h=meta["hourly_age_h"],
        ),
        limits,
    )
    run.last_breakers_json = json.dumps([asdict(b) for b in breakers], ensure_ascii=False)
    actions = {b.action for b in breakers}
    for b in breakers:
        if b.action == "pause" and run.status == "running":
            set_status(session, run, "paused", b.reason)
            publish(
                Notification(
                    category="autobot",
                    severity="critical",
                    title=f"{tag} : AutoCryptoBot en pause",
                    body=b.reason,
                    url=page_url("/autobot"),
                )
            )
        if b.action == "no_buy_today" and run.no_buy_day != today:
            run.no_buy_day = today
            publish(
                Notification(
                    category="autobot",
                    severity="warning",
                    title=f"{tag} : plus d'achat aujourd'hui",
                    body=b.reason,
                    url=page_url("/autobot"),
                    dedup_key=f"autobot_day:{today}",
                )
            )

    decision = AutobotDecision(
        run_id=run.id,
        ts=now,
        kind=kind,
        equity_ia_usd=equities["ia"],
        equity_sans_ia_usd=equities["sans_ia"],
        skipped="skip_cycle" in actions,
    )
    session.add(decision)
    session.flush()
    report: dict[str, Any] = {
        "run": run.id,
        "mode": run.mode,
        "kind": kind,
        "breakers": [b.kind for b in breakers],
    }
    body: dict[str, Any] = {"meta": meta, "breakers": [asdict(b) for b in breakers], "books": {}}
    if decision.skipped:
        decision.payload_json = json.dumps(body, default=str)
        run.last_cycle_at = now
        report["skipped"] = "stale_data"
        return report

    buys_allowed = run.status == "running" and run.no_buy_day != today and "no_buy" not in actions
    total_signals = 0
    ia_signals: list[BotSignal] = []
    for book, (row, pocket) in books.items():
        seen = (
            live_mod.decision_pocket(session, run, pocket, prices)
            if live and book == "ia"
            else pocket
        )
        d = decide(views, seen, BotContext(buys_allowed=buys_allowed, use_ai=book == "ia"), params)
        signals = d.signals
        if kind == "stops":
            signals = [s for s in signals if s.rule in STOP_RULES]
        statuses: dict[str, str] = {}
        if live and book == "ia" and ctx is not None:
            placed = live_mod.place_live_signals(
                session, live_client, run, decision.id, signals, params, ctx, now, not kill
            )
            live_mod.sync_live_orders(session, live_client, run, now, ctx["rates"])
            sent = session.execute(
                select(AutobotOrder).where(AutobotOrder.decision_id == decision.id)
            ).scalars()
            statuses = {f"{o.action}:{o.asset}": o.status for o in sent}
            _refreshed_row, after = load_pocket(session, run, book)
            row.equity_usd = book_equity(book, after)
            n_book = len(placed)
        else:
            after = apply_signals(pocket, signals, prices, params)
            save_pocket(session, run, row, pocket, after)
            row.fees_usd += sum(s.est_fee_usd for s in signals)
            row.equity_usd = _equity(after, prices)
            _record_orders(session, run, book, decision.id, signals, pocket, now)
            n_book = len(signals)
        if book == "ia":
            total_signals = n_book
            ia_signals = signals
        body["books"][book] = {
            "equity_before": equities[book],
            "equity_after": row.equity_usd,
            "cash_after": row.cash_usd,
            "spec_share": d.spec_share,
            "targets": d.targets,
            "signals": [
                {
                    "action": s.action,
                    "asset": s.asset,
                    "amount_usd": s.amount_usd,
                    "rule": s.rule,
                    "reasons": s.reasons,
                    "fee_usd": s.est_fee_usd,
                    "status": statuses.get(f"{s.action}:{s.asset}"),
                }
                for s in signals
            ],
            "scores": {
                a: {
                    "quant": sc.quant,
                    "ai": sc.ai,
                    "combined": sc.combined,
                    "eligible": sc.eligible,
                }
                for a, sc in d.scores.items()
            }
            if book == "ia"
            else {},
        }
    decision.n_signals = total_signals
    decision.payload_json = json.dumps(body, default=str)
    run.last_cycle_at = now
    session.flush()
    if ia_signals and not live:  # en reel, chaque ordre notifie via son evenement risk
        publish(_orders_notification(ia_signals, run))
    report["signals"] = total_signals
    log.info("autobot_cycle", **report)
    return report


def _orders_notification(signals: list[BotSignal], run: AutobotRun) -> Notification:
    lines = [
        f"{'Achat' if s.action == 'buy' else 'Vente'} {s.asset} {s.amount_usd:.2f} $ ({s.rule})"
        for s in signals
    ]
    return Notification(
        category="autobot",
        severity="info",
        title=f"OMBRE : {len(signals)} ordre(s) simule(s)",
        body="\n".join(lines[:15]),
        url=page_url("/autobot?onglet=decisions"),
    )


def _liquidation_signals(
    pocket: Pocket, prices: dict[str, float], p: AutobotParams
) -> list[BotSignal]:
    return [
        BotSignal(
            action="sell",
            asset=a,
            amount_usd=round(pos.qty * prices[a], 2),
            qty=pos.qty,
            price_usd=prices[a],
            rule="liquidation",
            reasons=["arret demande par le proprietaire"],
            est_fee_usd=pos.qty * prices[a] * p.taker_fee,
            est_slippage_usd=pos.qty * prices[a] * p.default_slippage,
            fraction_of_position=1.0,
        )
        for a, pos in pocket.positions.items()
        if a in prices
    ]


def liquidate(
    session: Session, client: MarketClient, now: datetime | None = None
) -> dict[str, Any]:
    """Tout vendre et arreter le run : bouton du proprietaire. En reel, ventes au marche."""
    from app.engines import autobot_live as live_mod

    now = now or datetime.now(UTC)
    run = active_run(session)
    if run is None:
        return {"skipped": "no_run"}
    params, _ = autobot_params(session)
    payload = latest_payload(session)
    live = run.mode == "live"
    live_client = cast("live_mod.LiveClient", client)
    if live:
        live_mod.cancel_all(session, live_client, run, now)
    books = {b: load_pocket(session, run, b) for b in BOOKS}
    held = {a for _row, pocket in books.values() for a in pocket.positions}
    views, _meta = build_views(session, client, now, payload, held)
    prices = {a: v.price_usd for a, v in views.items()}
    for book, (row, pocket) in books.items():
        signals = _liquidation_signals(pocket, prices, params)
        if live and book == "ia":
            ctx = live_mod.market_context(live_client)
            live_mod.place_live_signals(
                session, live_client, run, None, signals, params, ctx, now, True
            )
            live_mod.sync_live_orders(session, live_client, run, now, ctx["rates"])
            continue
        after = apply_signals(pocket, signals, prices, params)
        save_pocket(session, run, row, pocket, after)
        row.fees_usd += sum(s.est_fee_usd for s in signals)
        row.equity_usd = _equity(after, prices)
        _record_orders(session, run, book, None, signals, pocket, now)
    set_status(session, run, "stopped", "arret avec liquidation par le proprietaire")
    return {"run": run.id, "stopped": True}


def start_live_run(
    session: Session, client: MarketClient, budget_eur: float, now: datetime | None = None
) -> AutobotRun:
    """Run reel (ADR-030) : budget <= 200 EUR et <= cash disponible ; remplace un run en ombre."""
    from app.engines import autobot_live as live_mod

    validate_budget(budget_eur)
    now = now or datetime.now(UTC)
    current = active_run(session)
    if current is not None and current.mode == "live":
        raise ValueError("un run AutoCryptoBot reel est deja actif")
    ctx = live_mod.market_context(cast("live_mod.LiveClient", client))
    eur_usd = float(ctx["rates"].get("EUR") or 0.0)
    if eur_usd <= 0:
        raise ValueError("taux EUR/USD indisponible sur Revolut X")
    budget_usd = round(budget_eur * eur_usd, 2)
    from app.arena.live import pocket_holdings as arena_pocket_holdings

    _, arena_cash = arena_pocket_holdings(session)  # poche de l'arene (ADR-041), hors budget
    free = ctx["cash_available_usd"] - arena_cash
    if free < budget_usd:
        raise ValueError(
            f"cash disponible {free:.2f} $ inferieur au budget "
            f"{budget_usd:.2f} $ : deposer ou reduire le budget"
        )
    if current is not None:
        set_status(session, current, "stopped", "remplace par un run reel")
    _, version = autobot_params(session)
    run = AutobotRun(
        created_at=now,
        mode="live",
        status="running",
        budget_eur=budget_eur,
        budget_usd=budget_usd,
        eur_usd=eur_usd,
        params_version=version,
    )
    session.add(run)
    session.flush()
    for book in BOOKS:
        session.add(
            AutobotBook(run_id=run.id, book=book, cash_usd=budget_usd, equity_usd=budget_usd)
        )
    session.flush()
    publish(
        Notification(
            category="autobot",
            severity="critical",
            title=f"REEL : AutoCryptoBot active ({budget_eur:.2f} EUR)",
            body="Ordres reels autonomes sur Revolut X, budget plafonne. Arret par l'interrupteur.",
            url=page_url("/autobot"),
        )
    )
    return run


def stop_live_run(
    session: Session, client: MarketClient, now: datetime | None = None
) -> AutobotRun | None:
    """Interrupteur coupe : ordres ouverts annules, run arrete, positions laissees sur le compte."""
    from app.engines import autobot_live as live_mod

    now = now or datetime.now(UTC)
    run = active_run(session)
    if run is None or run.mode != "live":
        return run
    live_mod.cancel_all(session, cast("live_mod.LiveClient", client), run, now)
    set_status(session, run, "stopped", "interrupteur live coupe par le proprietaire")
    publish(
        Notification(
            category="autobot",
            severity="critical",
            title="REEL : AutoCryptoBot arrete",
            body="Ordres ouverts annules ; positions laissees sur le compte Revolut X.",
            url=page_url("/autobot"),
        )
    )
    return run


def shadow_days(run: AutobotRun, now: datetime | None = None) -> float:
    now = now or datetime.now(UTC)
    return (now - run.created_at).total_seconds() / 86400
