# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Regles de promotion de l'etage 2 (lot 10.10) : 5 jours et 100 trades, test de degradation,
retrogradation immediate, decision hebdomadaire, statut "pret pour le reel" sans ordre reel,
idempotence. Fonctions pures (`arena/pipeline.py`)."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from app.arena import pipeline as pl

P = pl.Stage2Params()
MAX_DD = 0.15
MONDAY = datetime(2026, 11, 2, 3, 0, tzinfo=UTC)  # lundi
TUESDAY = datetime(2026, 11, 3, 3, 0, tzinfo=UTC)
# backtest : +30 % en 270 jours de fenetres de test, Sharpe 2
BT = pl.BacktestRef(net_return=0.30, days=270.0, sharpe=2.0, generation_id=7)


def snap(**kw: object) -> pl.PaperSnapshot:
    base: dict[str, object] = {
        "genome_id": 1,
        "status": pl.STATUS_ALIVE,
        "days": 6.0,
        "n_trades": 140,
        "net_return": 0.01,
        "max_drawdown": -0.03,
        "sharpe": 1.5,
        "btc_hold_return": -0.02,
        "backtest": BT,
    }
    return pl.PaperSnapshot(**(base | kw))  # type: ignore[arg-type]


def expected(days: float) -> float:
    return float(1.30 ** (days / 270.0) - 1.0)


def codes(el: pl.Eligibility) -> dict[str, bool]:
    return {c.code: c.ok for c in el.criteria}


# --- 5 jours et 100 trades ----------------------------------------------------------------------


def test_eligible_agent_meets_every_criterion() -> None:
    el = pl.eligibility(snap(), P, MAX_DD)
    assert el.eligible
    assert all(codes(el).values())
    assert [c.code for c in el.criteria] == [
        "days", "trades", "degradation", "drawdown", "net_gain", "witnesses",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("days", "trades", "ok_days", "ok_trades"),
    [
        (4.99, 140, False, True),
        (5.0, 140, True, True),
        (12.0, 99, True, False),
        (12.0, 100, True, True),
        (2.0, 20, False, False),
    ],
)
def test_five_days_and_hundred_trades(
    days: float, trades: int, ok_days: bool, ok_trades: bool
) -> None:
    # rendement ajuste pour que la degradation reste reussie quelle que soit la duree
    el = pl.eligibility(snap(days=days, n_trades=trades, net_return=expected(days)), P, MAX_DD)
    c = codes(el)
    assert c["days"] is ok_days and c["trades"] is ok_trades
    assert el.eligible is (ok_days and ok_trades)


def test_criteria_details_are_readable() -> None:
    el = pl.eligibility(snap(days=3.25, n_trades=42), P, MAX_DD)
    by = {c.code: c for c in el.criteria}
    assert by["days"].detail == "3,2 jours sur 5,0"
    assert by["trades"].detail == "42 trades sur 100"
    assert by["days"].target == 5.0 and by["trades"].target == 100.0


# --- test de degradation ------------------------------------------------------------------------


def test_degradation_scales_backtest_to_paper_duration() -> None:
    days = 6.0
    exp = expected(days)  # environ +0,58 % en 6 jours
    ok = pl.degradation_test(snap(days=days, net_return=0.5 * exp + 1e-6), P)
    assert ok.passed and ok.metric == "return"
    assert ok.expected == pytest.approx(exp)
    assert ok.ratio == pytest.approx(0.5, abs=1e-3)
    ko = pl.degradation_test(snap(days=days, net_return=0.5 * exp - 1e-5), P)
    assert not ko.passed
    assert "gardé" in ko.detail and "attendus" in ko.detail


def test_degradation_fails_on_loss_or_unknown_backtest() -> None:
    assert not pl.degradation_test(snap(net_return=-0.001), P).passed
    unknown = pl.BacktestRef(net_return=None, days=None, sharpe=None)
    d = pl.degradation_test(snap(backtest=unknown), P)
    assert not d.passed and d.ratio is None and "inconnu" in d.detail
    flat = pl.BacktestRef(net_return=-0.02, days=270.0, sharpe=-0.1)
    assert not pl.degradation_test(snap(backtest=flat), P).passed


def test_degradation_on_sharpe_variant() -> None:
    p = pl.Stage2Params(degradation_metric="sharpe")
    assert pl.degradation_test(snap(sharpe=1.0), p).passed  # 1,0 / 2,0 = moitie
    assert not pl.degradation_test(snap(sharpe=0.99), p).passed
    assert not pl.degradation_test(snap(sharpe=None), p).passed
    d = pl.degradation_test(snap(sharpe=1.5), p)
    assert d.ratio == pytest.approx(0.75)


def test_failed_degradation_blocks_eligibility() -> None:
    el = pl.eligibility(snap(net_return=0.0005), P, MAX_DD)
    c = codes(el)
    assert not c["degradation"] and c["days"] and c["trades"]
    assert not el.eligible


def test_scaled_return() -> None:
    assert pl.scaled_return(0.21, 2.0, 1.0) == pytest.approx(0.1)
    assert math.isnan(pl.scaled_return(0.1, 0.0, 5.0))


# --- criteres du juge sur la periode papier ----------------------------------------------------


def test_judge_criteria_on_paper_period() -> None:
    assert not codes(pl.eligibility(snap(max_drawdown=-0.16), P, MAX_DD))["drawdown"]
    assert codes(pl.eligibility(snap(max_drawdown=-0.15), P, MAX_DD))["drawdown"]
    c = codes(pl.eligibility(snap(net_return=-0.01), P, MAX_DD))
    assert not c["net_gain"] and not c["witnesses"]
    # sous BTC conserve sur la meme periode
    c = codes(pl.eligibility(snap(btc_hold_return=0.05), P, MAX_DD))
    assert c["net_gain"] and not c["witnesses"]


# --- retrogradation immediate ------------------------------------------------------------------


def test_demotion_on_drawdown_is_immediate() -> None:
    # des la premiere heure, sans attendre 5 jours ni la revue hebdomadaire
    s = snap(days=0.05, n_trades=3, max_drawdown=-0.151)
    d = pl.demotion(s, P, MAX_DD)
    assert d is not None and d[0] == pl.DEMOTE_DRAWDOWN
    assert "au-delà de la limite du juge" in d[1]
    for now in (MONDAY, TUESDAY):
        out = pl.weekly_decisions(now, [s], P, MAX_DD)
        assert [(x.action, x.code) for x in out] == [(pl.ACTION_DEMOTE, pl.DEMOTE_DRAWDOWN)]
    assert pl.daily_decisions([s], P, MAX_DD)[0].code == pl.DEMOTE_DRAWDOWN


def test_demotion_applies_to_ready_agents_too() -> None:
    s = snap(status=pl.STATUS_READY, max_drawdown=-0.2)
    assert pl.daily_decisions([s], P, MAX_DD)[0].action == pl.ACTION_DEMOTE


def test_clear_failure_needs_complete_sample() -> None:
    losing = snap(net_return=-0.004, btc_hold_return=0.01)
    d = pl.demotion(losing, P, MAX_DD)
    assert d is not None and d[0] == pl.DEMOTE_FAILURE
    # echantillon incomplet : pas encore un echec net
    assert pl.demotion(snap(net_return=-0.004, days=3.0), P, MAX_DD) is None
    assert pl.demotion(snap(net_return=-0.004, n_trades=80), P, MAX_DD) is None


def test_loss_smaller_than_market_is_not_a_failure() -> None:
    """ADR-035 : perdre 2 % quand BTC conserve perd 10 % n'est pas un echec net."""
    beats = snap(net_return=-0.02, btc_hold_return=-0.10)
    assert pl.demotion(beats, P, MAX_DD) is None
    worse = snap(net_return=-0.12, btc_hold_return=-0.10, max_drawdown=-0.05)
    d = pl.demotion(worse, P, MAX_DD)
    assert d is not None and d[0] == pl.DEMOTE_FAILURE and "BTC" in d[1]
    assert pl.demotion(snap(net_return=-0.02, btc_hold_return=None), P, MAX_DD) is not None
    absolute = P.model_copy(update={"failure_relative_to_market": False})
    assert pl.demotion(beats, absolute, MAX_DD) is not None
    # le passage au reel exige toujours un gain net positif
    assert not pl.eligibility(beats, P, MAX_DD).eligible


def test_required_trades_follow_the_agent_rhythm() -> None:
    """ADR-036 : 80 % des trades que l'agent ferait a son rythme backtest, 10 au moins, 100 au
    plus ; sans backtest connu ou en mode fixe, 100."""
    slow = pl.BacktestRef(net_return=0.30, days=270.0, sharpe=2.0, n_trades=81)  # 0,3 par jour
    assert pl.required_trades(snap(backtest=slow, days=6.0), P) == 10  # plancher
    assert pl.required_trades(snap(backtest=slow, days=60.0), P) == 15  # 0,3 x 60 x 0,8 = 14,4
    busy = pl.BacktestRef(net_return=0.30, days=270.0, sharpe=2.0, n_trades=270 * 40)
    assert pl.required_trades(snap(backtest=busy, days=6.0), P) == 100  # plafond
    assert pl.required_trades(snap(backtest=BT, days=6.0), P) == 100  # rythme inconnu
    fixed = P.model_copy(update={"min_trades_relative": False})
    assert pl.required_trades(snap(backtest=slow, days=6.0), fixed) == 100
    # un agent lent, 6 jours et 12 trades, gagnant : le critere des trades est tenu
    ok = snap(backtest=slow, n_trades=12, net_return=0.01, btc_hold_return=-0.02)
    trades = next(c for c in pl.eligibility(ok, P, MAX_DD).criteria if c.code == "trades")
    assert trades.ok and trades.target == 10.0
    # et l'echec net s'evalue sur cet echantillon
    lost = snap(backtest=slow, n_trades=12, net_return=-0.03, btc_hold_return=0.01)
    d = pl.demotion(lost, P, MAX_DD)
    assert d is not None and d[0] == pl.DEMOTE_FAILURE


def test_stage2_expires_without_eligibility() -> None:
    # 45 jours depuis ADR-036 (28 avant) : un agent lent a le temps de faire ses 10 trades
    assert pl.demotion(snap(days=44.0, n_trades=30), P, MAX_DD) is None
    old = snap(days=45.0, n_trades=30)
    d = pl.demotion(old, P, MAX_DD)
    assert d is not None and d[0] == pl.DEMOTE_EXPIRED
    assert pl.demotion(replace(old, status=pl.STATUS_READY), P, MAX_DD) is None


# --- decision hebdomadaire ---------------------------------------------------------------------


def test_no_promotion_outside_the_scheduled_day() -> None:
    s = snap()
    assert pl.weekly_decisions(TUESDAY, [s], P, MAX_DD) == []
    for day in range(3, 9):  # du mardi 3 au dimanche 8 novembre
        now = datetime(2026, 11, day, 3, 0, tzinfo=UTC)
        assert pl.weekly_decisions(now, [s], P, MAX_DD) == []
    out = pl.weekly_decisions(MONDAY, [s], P, MAX_DD)
    assert [(x.action, x.genome_id) for x in out] == [(pl.ACTION_READY, 1)]
    # forcage explicite (script, essai) : decision hors du jour prevu
    assert pl.weekly_decisions(TUESDAY, [s], P, MAX_DD, force=True)[0].action == pl.ACTION_READY


def test_promotion_day_is_configurable_and_next_review() -> None:
    assert pl.is_promotion_day(MONDAY, P)
    assert not pl.is_promotion_day(TUESDAY, P)
    p = pl.Stage2Params(promotion_weekday=1)
    assert pl.is_promotion_day(TUESDAY, p)
    assert pl.next_promotion_at(TUESDAY, P) == datetime(2026, 11, 9, 3, 0, tzinfo=UTC)
    assert pl.next_promotion_at(MONDAY, P) == datetime(2026, 11, 9, 3, 0, tzinfo=UTC)
    before = datetime(2026, 11, 2, 2, 59, tzinfo=UTC)
    assert pl.next_promotion_at(before, P) == MONDAY


# --- pret pour le reel, sans ordre ---------------------------------------------------------------


def test_ready_for_live_without_any_order() -> None:
    out = pl.weekly_decisions(MONDAY, [snap()], P, MAX_DD)
    assert len(out) == 1
    d = out[0]
    assert d.action == pl.ACTION_READY and d.code == "eligible"
    assert "prêt pour le réel" in d.reason
    assert "interrupteur Live AI Arena" in d.reason
    # la decision ne porte qu'un statut : aucune action d'ordre ni d'etage 3
    assert {x.action for x in out} <= {pl.ACTION_DEMOTE, pl.ACTION_READY, pl.ACTION_UNREADY}
    assert not hasattr(d, "order") and not hasattr(d, "to_stage")


def test_ready_agent_loses_status_when_no_longer_eligible() -> None:
    s = snap(status=pl.STATUS_READY, btc_hold_return=0.08)
    out = pl.weekly_decisions(MONDAY, [s], P, MAX_DD)
    assert [(x.action, x.code) for x in out] == [(pl.ACTION_UNREADY, "not_eligible")]
    assert "au-dessus des témoins" in out[0].reason
    # hors du jour prevu, le statut ne bouge pas
    assert pl.weekly_decisions(TUESDAY, [s], P, MAX_DD) == []


# --- idempotence -------------------------------------------------------------------------------


def test_decisions_are_idempotent() -> None:
    snaps = [
        snap(genome_id=1),
        snap(genome_id=2, status=pl.STATUS_READY),
        snap(genome_id=3, max_drawdown=-0.3),
        snap(genome_id=4, days=2.0, n_trades=10),
    ]
    first = pl.weekly_decisions(MONDAY, snaps, P, MAX_DD)
    assert first == pl.weekly_decisions(MONDAY, snaps, P, MAX_DD)
    assert [(d.genome_id, d.action) for d in first] == [
        (3, pl.ACTION_DEMOTE), (1, pl.ACTION_READY),
    ]  # fmt: skip
    # apres application (1 pret, 3 parti), rejouer la meme revue ne change plus rien
    applied = [replace(snaps[0], status=pl.STATUS_READY), snaps[1], snaps[3]]
    assert pl.weekly_decisions(MONDAY, applied, P, MAX_DD) == []


def test_params_defaults_follow_owner_decisions() -> None:
    assert P.min_days == 5.0 and P.min_trades == 100
    assert P.degradation_min == 0.5 and P.promotion_weekday == 0
    assert P.promotion_hour_utc == 3 and P.initial_usd == 1000.0
    loaded = pl.Stage2Params.model_validate({"min_trades": 150, "unknown": 1})
    assert loaded.min_trades == 150 and loaded.min_days == 5.0


# --- I/O : revues quotidienne et hebdomadaire (base en memoire) -----------------------------------

DAY = 86_400_000


def _setup_agent(
    s: Any, gid_hash: str, book_metrics: dict[str, Any], n_trades: int, status: str = "alive"
) -> int:
    from app.models import (
        ArenaGeneration,
        ArenaGenome,
        ArenaPaperBook,
        ArenaResult,
        ArenaStageEvent,
    )

    gen = ArenaGeneration(
        run_date="2026-10-20", status="done",
        windows_json=json.dumps({"folds": [{"test": [0, 135 * DAY]}, {"test": [0, 135 * DAY]}]}),
    )  # fmt: skip
    g = ArenaGenome(genome_hash=gid_hash, genome_json="{}", status=status, stage=2, label="x")
    s.add_all([gen, g])
    s.flush()
    s.add(ArenaResult(generation_id=gen.id, genome_id=g.id, sim_pass="fine", net_return=0.30,
                      metrics_json=json.dumps({"sharpe": 2.0})))  # fmt: skip
    s.add(ArenaStageEvent(genome_id=g.id, from_stage=1, to_stage=2, generation_id=gen.id))
    s.add(ArenaPaperBook(genome_id=g.id, initial_usd=1000.0, cash_usd=1000.0, equity_usd=1010.0,
                         n_trades=n_trades, metrics_json=json.dumps(book_metrics)))  # fmt: skip
    s.flush()
    return int(g.id)


@pytest.fixture
def review_db(engine: Any, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, list[Any]]:
    from sqlalchemy.orm import sessionmaker

    from app.core import notify

    sent: list[Any] = []
    monkeypatch.setattr(notify, "publish", lambda n: sent.append(n))
    return sessionmaker(bind=engine, expire_on_commit=False), sent


def test_review_io_backtest_ref_and_weekly_cycle(review_db: tuple[Any, list[Any]]) -> None:
    from sqlalchemy import select

    from app.models import ArenaGenome, ArenaPaperBook, ArenaStageEvent

    factory, sent = review_db
    good = {"days": 6.0, "net_return": 0.01, "max_drawdown": -0.02, "sharpe": 1.4,
            "btc_hold_return": -0.01}  # fmt: skip
    losing = {"days": 6.5, "net_return": -0.02, "max_drawdown": -0.05, "btc_hold_return": 0.0}
    young = {"days": 1.0, "net_return": 0.002, "max_drawdown": -0.01}
    with factory() as s:
        a = _setup_agent(s, "a", good, 140)
        b = _setup_agent(s, "b", losing, 150)
        c = _setup_agent(s, "c", young, 12)
        bt = pl.backtest_ref(s, a)
        assert bt.net_return == 0.30 and bt.days == pytest.approx(270.0) and bt.sharpe == 2.0
        s.commit()

    # mardi : retrogradation de l'echec net, aucune promotion
    rep = pl.run_review(TUESDAY, weekly=True, session_factory=factory)
    assert rep["promotion_day"] is False and rep["demoted"] == 1 and rep["ready"] == 0
    # lundi : l'agent eligible passe "pret pour le reel", sans quitter l'etage 2
    rep = pl.run_review(MONDAY, weekly=True, session_factory=factory)
    assert rep["promotion_day"] is True and rep["ready"] == 1 and rep["demoted"] == 0
    # rejouer la meme revue ne change rien et ne renotifie pas
    n = len(sent)
    rep = pl.run_review(MONDAY, weekly=True, session_factory=factory)
    assert rep["ready"] == rep["demoted"] == rep["unready"] == 0 and len(sent) == n
    with factory() as s:
        ga, gb, gc = (s.get(ArenaGenome, i) for i in (a, b, c))
        assert ga is not None and gb is not None and gc is not None
        assert (ga.stage, ga.status) == (2, "ready_for_live")
        assert (gb.stage, gb.status) == (1, "retired")
        assert (gc.stage, gc.status) == (2, "alive")
        ev = s.execute(
            select(ArenaStageEvent).where(
                ArenaStageEvent.genome_id == b, ArenaStageEvent.to_stage == 1
            )
        ).scalar_one()
        assert ev.from_stage == 2 and "échec net" in ev.reason
        book_b = s.execute(select(ArenaPaperBook).where(ArenaPaperBook.genome_id == b)).scalar_one()
        assert book_b.status == "closed"
        book_a = s.execute(select(ArenaPaperBook).where(ArenaPaperBook.genome_id == a)).scalar_one()
        assert "ready_at" in json.loads(book_a.metrics_json)
        # aucune table ni ligne d'etage 3
        assert not s.execute(select(ArenaGenome).where(ArenaGenome.stage == 3)).first()
    titles = [x.title for x in sent]
    assert sum("prêt pour le réel" in t for t in titles) == 1
    assert sum("redescend à l'étage 1" in t for t in titles) == 1
    ready = next(x for x in sent if "prêt pour le réel" in x.title)
    assert "interrupteur Live AI Arena" in ready.body and ready.category == "arena"


def test_daily_review_demotes_only(review_db: tuple[Any, list[Any]]) -> None:
    from app.models import ArenaGenome

    factory, _ = review_db
    with factory() as s:
        a = _setup_agent(s, "a", {"days": 6.0, "net_return": 0.01, "max_drawdown": -0.02}, 140)
        d = _setup_agent(s, "d", {"days": 2.0, "net_return": -0.2, "max_drawdown": -0.2}, 40)
        s.commit()
    rep = pl.run_review(MONDAY, weekly=False, session_factory=factory)
    assert rep["kind"] == "daily" and rep["demoted"] == 1 and rep["ready"] == 0
    with factory() as s:
        ga, gd = s.get(ArenaGenome, a), s.get(ArenaGenome, d)
        assert ga is not None and ga.status == "alive" and ga.stage == 2
        assert gd is not None and gd.stage == 1


def test_review_jobs_are_scheduled() -> None:
    from app.core import scheduler

    jobs = {j.id: j for j in scheduler.build_scheduler().get_jobs()}
    weekly = str(jobs["arena_promotion"].trigger)
    assert "day_of_week='mon'" in weekly and "hour='3'" in weekly and "minute='0'" in weekly
    assert "hour='3'" in str(jobs["arena_demotions"].trigger)


def test_stage2_params_from_strategy_params(session: Any) -> None:
    from app.models import StrategyParams

    assert pl.load_stage2_params(session) == pl.Stage2Params()
    raw = json.dumps({"stage2": {"min_trades": 120}})
    session.add(StrategyParams(engine="arena", version=3, active=True, params_json=raw))
    session.commit()
    assert pl.load_stage2_params(session).min_trades == 120
