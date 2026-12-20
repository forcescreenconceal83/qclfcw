# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Runner papier de l'etage 2 (lot 10.10) : coherence avec le simulateur fin sur une fenetre
rejouee, idempotence, reprise apres interruption, ordres limite post-only, inputs stockes,
previsions en direct, retrogradation immediate sur drawdown, notifications."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.arena import paper
from app.arena.externals import ForecastSource
from app.arena.genome import RuleGenome, canonical_json, genome_hash, parse_rule_genome
from app.arena.market import load_market_window
from app.arena.nightly import SlicedContext
from app.arena.signals import SignalSeries, SignalStore
from app.arena.simulate import SimParams, simulate
from app.arena.store import STEP_MS, CandleStore
from app.models import (
    ArenaGenome,
    ArenaPaperBook,
    ArenaPaperFill,
    ArenaPaperOrder,
    ArenaStageEvent,
    Base,
    StrategyParams,
)
from tests.arena_support import day0_ms, synthetic_store

PAIRS = ("BTC/USDT", "ETH/USDT")
DAY_MS = 86_400_000
PROMOTED_MS = day0_ms() + 2 * DAY_MS  # promotion a l'etage 2 : 2 jours d'echauffement avant
WARMUP_MS = 2 * DAY_MS


def rsi(period: int, op: str, threshold: float) -> dict[str, Any]:
    return {
        "type": "predicate",
        "brick": {"brick": "rsi", "period": period},
        "op": op,
        "threshold": threshold,
    }


def limit_genome(**kw: Any) -> RuleGenome:
    base: dict[str, Any] = {
        "kind": "rules",
        "pairs": list(PAIRS),
        "entry": rsi(14, "lt", 40.0),
        "exit": rsi(14, "gt", 60.0),
        "stop_loss": 0.01,
        "take_profit": 0.006,
        "max_hold_minutes": 90,
        "position_size": 0.4,
        "order_type": "limit",
        "limit_offset_bps": 2.0,
        "limit_ttl_minutes": 4,
    }
    return parse_rule_genome(base | kw)


def market_genome() -> RuleGenome:
    return limit_genome(
        pairs=["BTC/USDT"], order_type="market", entry=rsi(7, "lt", 35.0), position_size=0.5
    )


@pytest.fixture
def store(tmp_path: Path) -> CandleStore:
    return synthetic_store(tmp_path / "arena", PAIRS, days=4)


@pytest.fixture
def signals(tmp_path: Path) -> SignalStore:
    return SignalStore(tmp_path / "arena")


def new_engine() -> Engine:
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(eng)
    return eng


@pytest.fixture
def db() -> Iterator[Engine]:
    eng = new_engine()
    yield eng
    eng.dispose()


def factory(eng: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=eng, expire_on_commit=False)


def add_stage2(eng: Engine, genome: RuleGenome, label: str = "") -> int:
    with factory(eng)() as s:
        row = ArenaGenome(
            genome_hash=genome_hash(genome),
            genome_json=canonical_json(genome),
            status="alive",
            stage=2,
            label=label,
        )
        s.add(row)
        s.flush()
        s.add(
            ArenaStageEvent(
                ts=paper._dt(PROMOTED_MS), genome_id=row.id, from_stage=1, to_stage=2,
                reason="promu",
            )
        )  # fmt: skip
        s.commit()
        return row.id


def tick(eng: Engine, store: CandleStore, signals: SignalStore, now_ms: int) -> dict[str, Any]:
    return paper.run_paper(
        now_ms,
        session_factory=factory(eng),
        store=store,
        signals=signals,
        notify=False,
        funding=False,
    )


def orders_of(eng: Engine) -> list[tuple[Any, ...]]:
    with factory(eng)() as s:
        rows = s.execute(select(ArenaPaperOrder).order_by(ArenaPaperOrder.client_order_id))
        return [
            (o.client_order_id, o.status, o.side, o.order_type, round(o.qty, 9),
             o.limit_price, o.reason, o.filled_qty)
            for o in rows.scalars()
        ]  # fmt: skip


def fills_of(eng: Engine) -> list[tuple[Any, ...]]:
    with factory(eng)() as s:
        rows = s.execute(
            select(ArenaPaperFill, ArenaPaperOrder.client_order_id)
            .join(ArenaPaperOrder, ArenaPaperOrder.id == ArenaPaperFill.order_id)
            .order_by(ArenaPaperOrder.client_order_id)
        ).all()
        return [
            (coid, f.side, f.liquidity, f.price, round(f.qty, 9), f.fee_usd,
             None if f.realized_pnl_usd is None else round(f.realized_pnl_usd, 9))
            for f, coid in rows
        ]  # fmt: skip


def book_of(eng: Engine, genome_id: int) -> ArenaPaperBook:
    with factory(eng)() as s:
        book = s.execute(
            select(ArenaPaperBook).where(ArenaPaperBook.genome_id == genome_id)
        ).scalar_one()
        return book


def reference(store: CandleStore, genome: RuleGenome, end_ms: int) -> Any:
    """Simulateur fin en une passe sur la meme fenetre, construit comme la passe fine."""
    market = load_market_window(store, genome.pairs, PROMOTED_MS - WARMUP_MS, end_ms)
    s = int(np.searchsorted(market.ts, PROMOTED_MS))
    test = market.slice(s, len(market))
    ctxs = {p: SlicedContext(p, market, s, 256) for p in genome.pairs}
    return simulate(
        genome, test, SimParams(initial_capital=1000.0, max_equity_points=len(test) + 1),
        contexts=ctxs,
    )  # fmt: skip


# --- coherence avec le simulateur fin ------------------------------------------------------------


def test_paper_replays_exactly_the_fine_simulator(
    db: Engine, store: CandleStore, signals: SignalStore
) -> None:
    g = limit_genome()
    gid = add_stage2(db, g)
    end = PROMOTED_MS + 8 * 3_600_000
    for now in range(PROMOTED_MS + 5 * STEP_MS, end + 1, 3 * STEP_MS):  # toutes les 3 minutes
        rep = tick(db, store, signals, now)
        assert rep["errors"] == 0
    ref = reference(store, g, end - STEP_MS + 1)
    closed = [t for t in ref.trades if t.exit_reason != "end"]
    assert len(closed) >= 10, "fenetre trop calme pour un test utile"
    book = book_of(db, gid)
    assert book.n_trades == len(closed)

    fills = fills_of(db)
    sells = [f for f in fills if f[1] == "sell"]
    assert len(sells) == len(closed)
    for f, t in zip(
        sells, sorted(closed, key=lambda t: (t.pair.replace("/", ""), t.decision_ts)), strict=True
    ):
        assert f[3] == pytest.approx(t.exit_price, rel=1e-12)
        assert f[4] == pytest.approx(t.qty, rel=1e-9)
        assert f[6] == pytest.approx(t.pnl, rel=1e-9, abs=1e-9)
    # tresorerie : celle du simulateur, hors sortie forcee de fin de fenetre
    open_legs = [t for t in ref.trades if t.exit_reason == "end"]
    taker = SimParams().taker_fee
    cash = ref.final_equity - sum(t.qty * t.exit_price * (1 - taker) for t in open_legs)
    assert book.cash_usd == pytest.approx(cash, rel=1e-9)
    holdings = json.loads(book.holdings_json)
    assert sorted(holdings) == sorted(t.pair for t in open_legs)
    # ordres limite non executes : memes nombres que le simulateur
    with factory(db)() as s:
        statuses = [o.status for o in s.execute(select(ArenaPaperOrder)).scalars()]
    assert statuses.count("rejected") == ref.n_rejected
    n_unfilled_entries = statuses.count("cancelled") + statuses.count("open")
    assert n_unfilled_entries + statuses.count("rejected") <= ref.n_unfilled
    m = json.loads(book.metrics_json)
    assert m["n_orders"] == ref.n_orders and m["n_unfilled"] == ref.n_unfilled


def test_resume_after_interruption_matches_minute_by_minute(
    store: CandleStore, signals: SignalStore
) -> None:
    end = PROMOTED_MS + 6 * 3_600_000
    every = new_engine()
    gap = new_engine()
    for eng in (every, gap):
        add_stage2(eng, limit_genome())
        add_stage2(eng, market_genome())
    for now in range(PROMOTED_MS + STEP_MS, end + 1, STEP_MS):  # chaque minute
        tick(every, store, signals, now)
    # passage a +10 min, puis interruption de presque 6 heures, puis reprise
    tick(gap, store, signals, PROMOTED_MS + 10 * STEP_MS)
    rep = tick(gap, store, signals, end)
    assert rep["new_minutes"] > 300
    assert orders_of(every) == orders_of(gap)
    assert fills_of(every) == fills_of(gap)
    for gid in (1, 2):
        a, b = book_of(every, gid), book_of(gap, gid)
        assert (a.cash_usd, a.equity_usd, a.n_trades, a.fees_usd) == pytest.approx(
            (b.cash_usd, b.equity_usd, b.n_trades, b.fees_usd)
        )


def test_tick_is_idempotent(db: Engine, store: CandleStore, signals: SignalStore) -> None:
    gid = add_stage2(db, limit_genome())
    now = PROMOTED_MS + 4 * 3_600_000
    tick(db, store, signals, now)
    before = (orders_of(db), fills_of(db), book_of(db, gid).equity_usd)
    rep = tick(db, store, signals, now)
    assert rep["orders"] == 0 and rep["fills"] == 0 and rep["new_minutes"] == 0
    assert (orders_of(db), fills_of(db), book_of(db, gid).equity_usd) == before
    with factory(db)() as s:
        assert len(list(s.execute(select(ArenaPaperBook)).scalars())) == 1


# --- livre, ordres, inputs ------------------------------------------------------------------------


def test_book_orders_fills_and_inputs(db: Engine, store: CandleStore, signals: SignalStore) -> None:
    gid = add_stage2(db, limit_genome())
    tick(db, store, signals, PROMOTED_MS + 6 * 3_600_000)
    book = book_of(db, gid)
    assert book.initial_usd == 1000.0 and book.status == "running"
    m = json.loads(book.metrics_json)
    assert m["anchor_ms"] == PROMOTED_MS
    assert m["days"] == pytest.approx(0.25, abs=0.01)
    assert len(m["equity"]["ts"]) == len(m["equity"]["v"]) > 10
    assert m["equity"]["v"][-1] == pytest.approx(book.equity_usd, abs=1e-3)
    assert book.equity_usd == pytest.approx(
        book.cash_usd + sum(h["value_usd"] for h in json.loads(book.holdings_json).values())
    )
    assert m["net_return"] == pytest.approx(book.equity_usd / 1000.0 - 1.0)
    assert m["btc_hold_return"] is not None
    with factory(db)() as s:
        orders = list(s.execute(select(ArenaPaperOrder)).scalars())
        fills = list(s.execute(select(ArenaPaperFill)).scalars())
    by_order: dict[int, int] = {}
    for f in fills:
        by_order[f.order_id] = by_order.get(f.order_id, 0) + 1
        assert f.liquidity in ("maker", "taker")
        if f.liquidity == "maker":
            assert f.fee_usd == 0.0 and f.slippage_usd == 0.0
        else:
            assert f.fee_usd == pytest.approx(f.qty * f.price * 0.0009)
            assert f.slippage_usd > 0
    for o in orders:
        inputs = json.loads(o.inputs_json)
        assert inputs["pair"] == o.pair and inputs["genome_hash"]
        if o.side == "buy":
            assert "entry_bricks" in inputs and "rsi(period=14)" in inputs["entry_bricks"]
            assert o.post_only and o.order_type == "limit" and o.limit_price is not None
        assert by_order.get(o.id, 0) == (1 if o.status == "filled" else 0)
        assert o.status in ("filled", "cancelled", "rejected", "open")
    assert {o.status for o in orders} >= {"filled", "cancelled"}
    # un ordre limite non execute n'a ete traverse a aucune bougie de son delai
    cancelled = [o for o in orders if o.status == "cancelled"]
    window = load_market_window(store, ["BTC/USDT", "ETH/USDT"], PROMOTED_MS, PROMOTED_MS + DAY_MS)
    for o in cancelled[:20]:
        start = paper._ms(o.ts)
        a = int(np.searchsorted(window.ts, start))
        lows = window.bars[o.pair].low[a : a + 4]
        assert o.limit_price is not None and (lows >= o.limit_price).all()


def test_book_starts_at_most_catchup_hours_before_opening(
    db: Engine, store: CandleStore, signals: SignalStore
) -> None:
    gid = add_stage2(db, limit_genome())
    now = PROMOTED_MS + 36 * 3_600_000  # premier passage 36 h apres la promotion
    tick(db, store, signals, now)
    m = json.loads(book_of(db, gid).metrics_json)
    assert m["anchor_ms"] == now - 24 * 3_600_000
    assert m["promoted_at_ms"] == PROMOTED_MS


# --- previsions en direct ----------------------------------------------------------------------


def test_live_forecasts_keep_only_live_points() -> None:
    t0 = PROMOTED_MS
    q = 15 * STEP_MS
    ts = np.array([t0, t0 + q, t0 + 2 * q, t0 + 3 * q], dtype=np.int64)
    asof = ts + np.array([30_000, 5 * STEP_MS, 3 * 3_600_000, 14 * STEP_MS], dtype=np.int64)
    sig = SignalSeries(ts, np.array([0.1, 0.2, 0.3, 0.4]), asof)
    src = ForecastSource("chronos-bolt-tiny", t0 - 1)
    s = paper.live_forecast_external(sig, src, 15 * STEP_MS)
    assert s is not None
    assert s.values.tolist() == [0.1, 0.2, 0.4]  # le point recalcule 3 h apres est ecarte
    assert s.effective_ts().tolist() == asof[[0, 1, 3]].tolist()  # utilisable a son calcul
    assert s.max_age_ms == 30 * STEP_MS
    # avant la fin d'entrainement : rien ; LightGBM (walk_forward) : pas de prevision en direct
    assert paper.live_forecast_external(sig, ForecastSource("m", t0 + 10 * q), q) is None
    lgbm = ForecastSource("lgbm", None, walk_forward=True)
    assert paper.live_forecast_external(sig, lgbm, q) is None


# --- retrogradation immediate, notifications ----------------------------------------------------


def test_drawdown_demotes_immediately_and_notifies(
    db: Engine, store: CandleStore, signals: SignalStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core import notify

    sent: list[Any] = []
    monkeypatch.setattr(notify, "publish", lambda n: sent.append(n))
    with factory(db)() as s:  # drawdown maximal du juge minuscule : la premiere perte suffit
        s.add(
            StrategyParams(
                engine="arena",
                version=1,
                active=True,
                params_json=json.dumps({"judge": {"max_drawdown": 0.0005}}),
            )
        )
        s.commit()  # fmt: skip
    gid = add_stage2(db, market_genome(), label="RSI BTC")
    rep = paper.run_paper(
        PROMOTED_MS + 6 * 3_600_000, session_factory=factory(db), store=store, signals=signals,
        funding=False,
    )  # fmt: skip
    assert rep["demoted"] == 1
    with factory(db)() as s:
        row = s.get(ArenaGenome, gid)
        assert row is not None and row.stage == 1 and row.status == "retired"
        ev = s.execute(select(ArenaStageEvent).where(ArenaStageEvent.from_stage == 2)).scalar_one()
        assert ev.to_stage == 1 and "drawdown papier" in ev.reason
        book = s.execute(select(ArenaPaperBook)).scalar_one()
        assert (
            book.status == "closed" and json.loads(book.metrics_json)["closed_reason"] == "drawdown"
        )
    titles = [n.title for n in sent]
    assert any("promu à l'étage 2" in t for t in titles)
    assert any("redescend à l'étage 1" in t for t in titles)
    assert all(n.category == "arena" and n.dedup_key for n in sent)
    # passage suivant : plus d'agent a l'etage 2, aucune nouvelle notification
    n_sent = len(sent)
    rep = paper.run_paper(
        PROMOTED_MS + 7 * 3_600_000, session_factory=factory(db), store=store, signals=signals,
        funding=False,
    )  # fmt: skip
    assert rep["agents"] == 0 and len(sent) == n_sent


def test_nightly_never_repromotes_a_demoted_agent(db: Engine) -> None:
    from app.arena.nightly import NightlyConfig, persist_generation
    from app.models import ArenaGeneration
    from tests.test_arena_nightly import _fabricated

    cands, ev = _fabricated(4, {0: ("promote", 0.9), 1: ("promote", 0.8)})
    with factory(db)() as s:
        demoted = ArenaGenome(
            genome_hash=cands[0].genome_hash, genome_json=canonical_json(cands[0].genome),
            status="retired", stage=1,
        )  # fmt: skip
        s.add(demoted)
        s.flush()
        s.add(ArenaStageEvent(genome_id=demoted.id, from_stage=2, to_stage=1, reason="drawdown"))
        gen = ArenaGeneration(run_date="2026-06-09")
        s.add(gen)
        s.flush()
        report = persist_generation(s, gen, cands, ev, NightlyConfig())
        s.commit()
        assert demoted.stage == 1  # promote au juge, mais deja retrograde
        assert report["promoted_to_stage2"] == 1
        other = s.execute(
            select(ArenaGenome).where(ArenaGenome.genome_hash == cands[1].genome_hash)
        ).scalar_one()
        assert other.stage == 2


def test_stage2_entry_notified_once(
    db: Engine, store: CandleStore, signals: SignalStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core import notify

    sent: list[Any] = []
    monkeypatch.setattr(notify, "publish", lambda n: sent.append(n))
    add_stage2(db, limit_genome())
    for k in range(3):
        paper.run_paper(
            PROMOTED_MS + (k + 1) * 600_000, session_factory=factory(db), store=store,
            signals=signals, funding=False,
        )  # fmt: skip
    entries = [n for n in sent if "promu à l'étage 2" in n.title]
    assert len(entries) == 1
    assert entries[0].dedup_key.startswith("arena:stage2:")


def test_no_agent_no_work(db: Engine, store: CandleStore, signals: SignalStore) -> None:
    rep = tick(db, store, signals, PROMOTED_MS)
    assert rep == {"status": "done", "agents": 0, "seconds": rep["seconds"]}


# --- job -----------------------------------------------------------------------------------------


def test_scheduler_job_sleeps_without_numpy(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import scheduler

    monkeypatch.setitem(sys.modules, "app.arena.paper", None)  # import impossible
    scheduler.job_arena_paper()  # ne leve pas : veille avec un avertissement


def test_scheduler_job_delegates(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import scheduler

    calls: list[dict[str, Any]] = []

    def fake(**k: Any) -> dict[str, Any]:
        calls.append(k)
        return {"status": "done"}

    monkeypatch.setattr(paper, "run_paper", fake)
    scheduler.job_arena_paper()
    assert calls == [{}]
    jobs = {j.id: j for j in scheduler.build_scheduler().get_jobs()}
    assert "arena_paper" in jobs


def test_order_log_does_not_change_the_simulation(store: CandleStore) -> None:
    g = limit_genome()
    end = PROMOTED_MS + 6 * 3_600_000
    market = load_market_window(store, g.pairs, PROMOTED_MS, end)
    base = simulate(g, market, SimParams())
    logged = simulate(g, market, SimParams(record_orders=True))
    assert base.unfilled_entries == []
    assert logged.trades == base.trades and logged.final_equity == base.final_equity
    assert logged.n_unfilled == base.n_unfilled
    entries = logged.unfilled_entries
    assert len(entries) <= base.n_unfilled and {u.status for u in entries} >= {"expired"}
    assert sum(u.status == "rejected" for u in entries) == base.n_rejected
