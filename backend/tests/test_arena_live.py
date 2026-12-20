# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Etage 3 de l'arene (ADR-041), bout en bout contre un faux client Revolut X : interrupteur,
promotion hebdomadaire, ordres qui suivent le rejeu, executions, retrogradation, coupe-circuits,
poussiere, arret, poche isolee. Le rejeu de l'agent est pilote par le test (le simulateur est
couvert par les tests de l'etage 2)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.arena import live, paper
from app.arena.genome import canonical_json, genome_hash, parse_rule_genome
from app.arena.signals import SignalStore
from app.arena.store import STEP_MS, CandleStore
from app.core import notify
from app.models import (
    ArenaGenome,
    ArenaLiveBook,
    ArenaLiveOrder,
    ArenaLivePosition,
    ArenaLiveRun,
    ArenaPaperBook,
    ArenaStageEvent,
    Base,
    Order,
)
from app.risk.arena_live_limits import ArenaLiveLimits
from tests.arena_support import synthetic_store
from tests.test_autobot_live import FakeLive as _FakeLive

PAIRS = ("BTC/USDT", "ETH/USDT")
MIN = 60_000


def rsi(op: str, threshold: float) -> dict[str, Any]:
    return {"type": "predicate", "brick": {"brick": "rsi", "period": 14}, "op": op,
            "threshold": threshold}  # fmt: skip


GENOME = parse_rule_genome(
    {
        "kind": "rules",
        "pairs": list(PAIRS),
        "entry": rsi("lt", 40.0),
        "exit": rsi("gt", 60.0),
        "stop_loss": 0.01,
        "take_profit": 0.006,
        "max_hold_minutes": 90,
        "position_size": 0.4,
        "order_type": "limit",
    }
)


class FakeLive(_FakeLive):
    """Faux compte : les executions mettent a jour le cash et les avoirs."""

    def fill_all(self) -> None:
        before = {k: dict(v) for k, v in self.orders.items()}
        super().fill_all()
        for vid, o in self.orders.items():
            if before[vid]["status"] == "new" and o["status"] == "filled":
                body = o["body"]
                asset = body["symbol"].split("-")[0]
                qty = float(o["filled_quantity"])
                px = float(o["average_fill_price"])
                sign = 1 if body["side"].lower() == "buy" else -1
                self.holdings[asset] = self.holdings.get(asset, 0.0) + sign * qty
                self.cash -= sign * qty * px


@dataclass
class Replay:
    """Etat du rejeu impose par le test : paires tenues et instant d'entree."""

    holdings: dict[str, int] = field(default_factory=dict)
    max_drawdown: float = 0.0


@pytest.fixture(autouse=True)
def quiet() -> Iterator[None]:
    notify.set_notifier(notify.NullNotifier())
    yield
    notify.set_notifier(None)


@pytest.fixture
def store(tmp_path: Path) -> CandleStore:
    return synthetic_store(tmp_path / "arena", PAIRS, days=3)


@pytest.fixture
def signals(tmp_path: Path) -> SignalStore:
    return SignalStore(tmp_path / "arena")


@pytest.fixture
def now(store: CandleStore) -> datetime:
    last = store.last_ts("BTC/USDT")
    assert last is not None
    return datetime.fromtimestamp((last + 2 * STEP_MS) / 1000, UTC)


@pytest.fixture
def replay(monkeypatch: pytest.MonkeyPatch) -> Replay:
    state = Replay()

    def fake_run_agent(*_a: Any, **_k: Any) -> object:
        return object()

    def fake_book_state(_run: Any) -> Any:
        @dataclass
        class S:
            holdings: dict[str, dict[str, Any]]
            max_drawdown: float
            equity: float = 1000.0
            last_bar_ms: int = 0

        return S({p: {"entry_ts": t} for p, t in state.holdings.items()}, state.max_drawdown)

    monkeypatch.setattr(paper, "run_agent", fake_run_agent)
    monkeypatch.setattr(paper, "book_state", fake_book_state)
    return state


@pytest.fixture
def eng() -> Iterator[Engine]:
    e = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(e)
    yield e
    e.dispose()


@pytest.fixture
def session(eng: Engine) -> Iterator[Session]:
    with sessionmaker(bind=eng, expire_on_commit=False)() as s:
        yield s


def add_ready(session: Session, now: datetime, net_return: float = 0.05, label: str = "") -> int:
    g = ArenaGenome(
        genome_hash=genome_hash(GENOME) + label,
        genome_json=canonical_json(GENOME),
        status="ready_for_live",
        stage=2,
        label=label,
        models_json="[]",
    )
    session.add(g)
    session.flush()
    session.add(
        ArenaPaperBook(
            genome_id=g.id,
            opened_at=now - timedelta(days=6),
            status="running",
            initial_usd=1000.0,
            cash_usd=1000.0,
            equity_usd=1000.0 * (1 + net_return),
            metrics_json=json.dumps({"net_return": net_return}),
        )
    )
    session.flush()
    return g.id


def start_with_agent(session: Session, client: FakeLive, now: datetime) -> ArenaLiveBook:
    live.start_live_run(session, client, 200.0, now=now)
    gid = add_ready(session, now)
    promoted = live.promote_ready(session, now, client=client)
    assert promoted is not None and promoted.id == gid
    [book] = live.open_books(session, live.active_run(session))  # type: ignore[arg-type]
    return book


def cycle(
    session: Session, client: FakeLive, now: datetime, store: CandleStore, signals: SignalStore
) -> dict[str, Any]:
    return live.run_cycle(session, client, now, store=store, signals=signals)


def test_switch_off_by_default_nothing_happens(eng: Engine) -> None:
    calls: list[int] = []

    def client_factory() -> FakeLive:
        calls.append(1)
        return FakeLive()

    out = live.run_live(
        session_factory=sessionmaker(bind=eng, expire_on_commit=False),
        client_factory=client_factory,
    )
    assert out == {"status": "idle"}
    assert calls == []  # aucun appel a Revolut X sans run reel


def test_start_caps_budget_and_checks_cash(session: Session, now: datetime) -> None:
    with pytest.raises(ValueError, match="200"):
        live.start_live_run(session, FakeLive(), 250.0, now=now)
    with pytest.raises(ValueError, match="cash disponible"):
        live.start_live_run(session, FakeLive(usd_cash=50.0), 200.0, now=now)
    run = live.start_live_run(session, FakeLive(), 200.0, now=now)
    assert run.status == "running"
    assert run.budget_usd == pytest.approx(216.0)  # EUR/USD 1,08 du faux client
    with pytest.raises(ValueError, match="deja actif"):
        live.start_live_run(session, FakeLive(), 100.0, now=now)


def test_weekly_promotion_takes_the_best_ready_agent_once_a_week(
    session: Session, now: datetime
) -> None:
    client = FakeLive()
    assert live.promote_ready(session, now, client=client) is None  # sans run : rien
    live.start_live_run(session, client, 200.0, now=now)
    low = add_ready(session, now, 0.02, "a")
    best = add_ready(session, now, 0.08, "b")
    g = live.promote_ready(session, now, client=client)
    assert g is not None and g.id == best and g.stage == 3
    assert session.get(ArenaGenome, low).stage == 2  # type: ignore[union-attr]
    [book] = session.execute(select(ArenaLiveBook)).scalars().all()
    assert book.allocation_usd == pytest.approx(72.0) and book.cash_usd == pytest.approx(72.0)
    ev = session.execute(select(ArenaStageEvent).where(ArenaStageEvent.to_stage == 3)).scalar_one()
    assert ev.genome_id == best
    paper_book = session.execute(
        select(ArenaPaperBook).where(ArenaPaperBook.genome_id == best)
    ).scalar_one()
    assert paper_book.status == "closed"
    # une promotion par semaine au plus
    assert live.promote_ready(session, now + timedelta(days=6), client=client) is None
    g2 = live.promote_ready(session, now + timedelta(days=7), client=client)
    assert g2 is not None and g2.id == low


def test_cycle_buys_a_fresh_entry_then_sells_when_the_replay_exits(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    book = start_with_agent(session, client, now)
    now_ms = int(now.timestamp() * 1000)
    replay.holdings = {"BTC/USDT": now_ms - 3 * MIN}
    out = cycle(session, client, now, store, signals)
    assert out["orders"] == 1 and out["breakers"] == []
    [o] = session.execute(select(ArenaLiveOrder)).scalars().all()
    assert (o.action, o.pair, o.order_type, o.rule, o.sent) == (
        "buy",
        "BTC/USDT",
        "limit",
        "entry",
        True,
    )
    assert o.amount_usd == pytest.approx(0.4 * 72.0, abs=0.05)
    assert json.loads(o.inputs_json)["replay"]["entries"] == {"BTC/USDT": now_ms - 3 * MIN}
    assert book.cash_usd == pytest.approx(72.0 - o.amount_usd)
    assert session.execute(select(Order).where(Order.engine == "arena")).scalar_one()
    # meme signal au passage suivant : pas de doublon
    assert cycle(session, client, now + timedelta(minutes=1), store, signals)["orders"] == 0

    client.fill_all()
    cycle(session, client, now + timedelta(minutes=2), store, signals)
    pos = session.execute(select(ArenaLivePosition)).scalar_one()
    assert pos.pair == "BTC/USDT" and pos.entry_ts_ms == now_ms - 3 * MIN
    qty, cash = live.pocket_holdings(session)
    assert qty == {"BTC": pytest.approx(pos.qty)} and cash == pytest.approx(book.cash_usd)

    replay.holdings = {}
    out = cycle(session, client, now + timedelta(minutes=3), store, signals)
    sell = session.execute(
        select(ArenaLiveOrder).where(ArenaLiveOrder.action == "sell")
    ).scalar_one()
    assert (sell.order_type, sell.rule) == ("market", "exit")
    client.fill_all()
    cycle(session, client, now + timedelta(minutes=4), store, signals)
    assert session.execute(select(ArenaLivePosition)).first() is None
    assert book.cash_usd == pytest.approx(72.0, abs=0.2)
    assert sell.realized_pnl_usd is not None


def test_a_stale_replay_entry_is_not_chased(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    start_with_agent(session, client, now)
    replay.holdings = {"BTC/USDT": int(now.timestamp() * 1000) - 30 * MIN}
    assert cycle(session, client, now, store, signals)["orders"] == 0
    assert client.placed == []


def test_unfilled_limit_is_cancelled_after_its_ttl(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    book = start_with_agent(session, client, now)
    replay.holdings = {"ETH/USDT": int(now.timestamp() * 1000) - MIN}
    cycle(session, client, now, store, signals)
    replay.holdings = {}
    cycle(session, client, now + timedelta(minutes=16), store, signals)
    o = session.execute(select(ArenaLiveOrder)).scalar_one()
    assert o.closed and o.status == "cancelled"
    assert client.cancelled
    assert book.cash_usd == pytest.approx(72.0)  # reservation rendue


def test_loss_of_ten_percent_demotes_and_liquidates(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    book = start_with_agent(session, client, now)
    now_ms = int(now.timestamp() * 1000)
    replay.holdings = {"BTC/USDT": now_ms - MIN}
    cycle(session, client, now, store, signals)
    client.fill_all()
    cycle(session, client, now + timedelta(minutes=1), store, signals)
    client.mids["BTC/USD"] *= 0.5  # position de 40 % divisee par deux : -20 % du livre
    out = cycle(session, client, now + timedelta(minutes=2), store, signals)
    assert out["demoted"] == 1
    g = session.get(ArenaGenome, book.genome_id)
    assert g is not None and (g.stage, g.status) == (1, "retired")
    ev = session.execute(
        select(ArenaStageEvent).where(ArenaStageEvent.from_stage == 3)
    ).scalar_one()
    assert "perte reelle" in ev.reason
    sell = session.execute(
        select(ArenaLiveOrder).where(ArenaLiveOrder.action == "sell")
    ).scalar_one()
    assert sell.rule == "demotion" and sell.order_type == "market"
    assert book.status == "closing"
    client.fill_all()
    cycle(session, client, now + timedelta(minutes=3), store, signals)
    assert book.status == "closed"


def test_replay_drawdown_beyond_the_judge_demotes(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    book = start_with_agent(session, client, now)
    replay.max_drawdown = -0.5
    assert cycle(session, client, now, store, signals)["demoted"] == 1
    assert book.status == "closed"  # rien a vendre : clos tout de suite


def test_refusals_pause_the_run_and_stop_all_orders(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    start_with_agent(session, client, now)
    run = live.active_run(session)
    assert run is not None
    client.refuse = True
    now_ms = int(now.timestamp() * 1000)
    for k, pair in enumerate(("BTC/USDT", "ETH/USDT")):
        replay.holdings = {pair: now_ms + k * MIN}
        cycle(session, client, now + timedelta(minutes=k + 1), store, signals)
    assert run.consecutive_refusals == 2
    replay.holdings = {"BTC/USDT": now_ms + 2 * MIN}
    cycle(session, client, now + timedelta(minutes=3), store, signals)
    assert run.consecutive_refusals == 3
    out = cycle(session, client, now + timedelta(minutes=4), store, signals)
    assert "refusals" in out["breakers"] and run.status == "paused"
    n = session.execute(select(ArenaLiveOrder)).scalars().all()
    replay.holdings = {"ETH/USDT": now_ms + 4 * MIN}
    cycle(session, client, now + timedelta(minutes=5), store, signals)
    assert len(session.execute(select(ArenaLiveOrder)).scalars().all()) == len(n)
    live.set_paused(session, False)
    assert run.status == "running" and run.consecutive_refusals == 0


def test_kill_switch_blocks_buys(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    from app.risk.killswitch import activate

    client = FakeLive()
    start_with_agent(session, client, now)
    activate(session, "test")
    replay.holdings = {"BTC/USDT": int(now.timestamp() * 1000) - MIN}
    out = cycle(session, client, now, store, signals)
    assert "kill_switch" in out["breakers"] and out["orders"] == 0


def test_stale_candles_skip_the_cycle(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    start_with_agent(session, client, now)
    replay.holdings = {"BTC/USDT": int(now.timestamp() * 1000) + 30 * MIN}
    out = cycle(session, client, now + timedelta(minutes=30), store, signals)
    assert out.get("skipped") == "stale_data" and client.placed == []


def test_dust_below_minimum_leaves_the_book_without_retrying(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    book = start_with_agent(session, client, now)
    session.add(
        ArenaLivePosition(
            book_id=book.id, pair="ETH/USDT", asset="ETH", qty=1e-9, avg_cost_usd=3000.0,
            entry_ts_ms=1, opened_at=now,
        )
    )  # fmt: skip
    session.flush()
    cycle(session, client, now, store, signals)
    o = session.execute(select(ArenaLiveOrder)).scalar_one()
    assert (o.status, o.rule, o.sent) == ("blocked", "dust", False)
    assert session.execute(select(ArenaLivePosition)).first() is None
    cycle(session, client, now + timedelta(minutes=1), store, signals)
    assert len(session.execute(select(ArenaLiveOrder)).scalars().all()) == 1


def test_switch_off_cancels_orders_closes_books_and_returns_agents_to_paper(
    session: Session, now: datetime, store: CandleStore, signals: SignalStore, replay: Replay
) -> None:
    client = FakeLive()
    book = start_with_agent(session, client, now)
    replay.holdings = {"BTC/USDT": int(now.timestamp() * 1000) - MIN}
    cycle(session, client, now, store, signals)
    run = live.stop_live_run(session, client, now + timedelta(minutes=1))
    assert run is not None and run.status == "stopped"
    assert client.cancelled
    assert book.status == "closed" and book.cash_usd == pytest.approx(72.0)
    g = session.get(ArenaGenome, book.genome_id)
    assert g is not None and (g.stage, g.status) == (2, "alive")
    assert live.pocket_holdings(session) == ({}, 0.0)
    assert live.active_run(session) is None


def test_account_checks_deduct_the_other_pocket(session: Session, now: datetime) -> None:
    client = FakeLive(usd_cash=300.0)
    book = start_with_agent(session, client, now)
    run = live.active_run(session)
    assert run is not None
    ctx = live.market_context(client)
    assert live.account_checks(session, run, ctx, {}, 0.0) == (False, False)
    # AutoCryptoBot tient 250 $ du cash du compte : il ne reste pas les 72 $ de l'arene
    assert live.account_checks(session, run, ctx, {}, 250.0) == (False, True)
    session.add(
        ArenaLivePosition(
            book_id=book.id, pair="BTC/USDT", asset="BTC", qty=0.001, avg_cost_usd=60_000.0,
            entry_ts_ms=1, opened_at=now,
        )
    )  # fmt: skip
    session.flush()
    client.holdings["BTC"] = 0.0015
    ctx = live.market_context(client)
    assert live.account_checks(session, run, ctx, {}, 0.0)[0] is False
    assert live.account_checks(session, run, ctx, {"BTC": 0.001}, 0.0)[0] is True


def test_limits_are_the_documented_ones() -> None:
    lim = ArenaLiveLimits()
    assert (lim.max_agents, lim.promotion_interval_days, lim.demotion_loss_fraction) == (
        3,
        7,
        0.10,
    )
    assert ArenaLiveRun.__tablename__ == "arena_live_runs"
