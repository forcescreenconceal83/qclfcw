# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Essai du runner papier de l'etage 2 (lot 10.10) dans une base SQLite designee, jamais la base
de la plateforme depuis l'hote (WAL partage avec le conteneur, voir la memoire du projet).

1. Promotion : les genomes passes par `--genomes` (ids), ou les `--promote` meilleurs scores de
   la derniere generation terminee encore a l'etage 1 (une lignee chacun), passent a l'etage 2
   avec une ligne `arena_stage` datee du debut du rejeu (motif : essai du lot 10.10).
2. Rejeu : le runner tourne minute par minute (`--step` minutes) sur les `--hours` dernieres
   heures de bougies reelles de data/arena/ohlcv (lecture seule), comme s'il tournait en direct
   a chacun de ces instants. Series externes : previsions calculees en direct seulement (les
   points recalcules apres coup sont ignores), sentiment, funding lu en lecture seule dans
   `--funding-db` (par defaut la base de la plateforme, `mode=ro`).
3. Revue (`--review`) : decision hebdomadaire forcee a la fin du rejeu (retrogradations et
   statut "pret pour le reel"), sans notification sauf `--notify`.

Aucun ordre reel, aucun appel LLM, aucune ecriture hors de la base --db.

Usage : uv run python scripts/arena_paper.py --db /chemin/run.db [--promote 3 | --genomes 1,2]
        [--hours 24] [--step 1] [--review] [--notify] [--funding-db FICHIER] [--out FICHIER]
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.arena import pipeline as pl
from app.arena.nightly import latest_done_generation, resolve_lineages
from app.arena.paper import run_paper
from app.arena.signals import SignalStore
from app.arena.simulate import BTC_PAIR
from app.arena.store import STEP_MS, CandleStore
from app.core.config import get_settings
from app.core.db import build_engine, init_db
from app.core.logging import configure_logging, get_logger
from app.models import (
    ArenaGenome,
    ArenaPaperBook,
    ArenaPaperFill,
    ArenaPaperOrder,
    ArenaResult,
    ArenaStageEvent,
)

log = get_logger("arena_paper_script")
HOUR_MS = 3_600_000


def pick_genomes(session: Session, n: int) -> list[int]:
    """Meilleurs scores de la derniere generation terminee, encore a l'etage 1, une lignee
    chacun."""
    gen = latest_done_generation(session)
    if gen is None:
        return []
    rows = session.execute(
        select(ArenaResult, ArenaGenome)
        .join(ArenaGenome, ArenaGenome.id == ArenaResult.genome_id)
        .where(
            ArenaResult.generation_id == gen.id,
            ArenaResult.score.is_not(None),
            ArenaGenome.stage == 1,
            ArenaGenome.is_witness.is_(False),
        )
        .order_by(ArenaResult.score.desc())
    ).all()
    lineages = resolve_lineages(session, [g for _, g in rows])
    out: list[int] = []
    seen: set[str] = set()
    for _, g in rows:
        lin = lineages[g.genome_hash]
        if lin in seen:
            continue
        seen.add(lin)
        out.append(g.id)
        if len(out) >= n:
            break
    return out


def promote(session: Session, ids: list[int], at_ms: int) -> list[int]:
    gen = latest_done_generation(session)
    done: list[int] = []
    for gid in ids:
        g = session.get(ArenaGenome, gid)
        if g is None or g.stage != 1:
            continue
        g.stage = 2
        g.status = "alive"
        session.add(
            ArenaStageEvent(
                ts=datetime.fromtimestamp(at_ms / 1000, UTC),
                genome_id=g.id,
                from_stage=1,
                to_stage=2,
                generation_id=gen.id if gen is not None else None,
                reason="promotion manuelle pour l'essai du lot 10.10",
            )
        )
        done.append(g.id)
    session.commit()
    return done


def funding_reader(db_file: Path) -> Any:
    """Lecture des taux de funding dans une base ouverte en lecture seule (`mode=ro`)."""
    from app.arena.externals import read_funding
    from app.arena.sentiment import readonly_session

    def read(pairs: Any, start_ms: int, end_ms: int) -> dict[str, Any]:
        session = readonly_session(db_file)
        try:
            return read_funding(session, pairs, start_ms, end_ms)
        finally:
            bind = session.get_bind()
            session.close()
            bind.dispose()  # type: ignore[union-attr]

    return read


def summary(session: Session) -> list[dict[str, Any]]:
    p = pl.load_stage2_params(session)
    max_dd = pl.judge_max_drawdown(session)
    out: list[dict[str, Any]] = []
    for book in session.execute(select(ArenaPaperBook).order_by(ArenaPaperBook.id)).scalars():
        g = session.get(ArenaGenome, book.genome_id)
        assert g is not None
        snap = pl.snapshot_of(g, book, pl.backtest_ref(session, g.id))
        el = pl.eligibility(snap, p, max_dd)
        m = json.loads(book.metrics_json or "{}")
        n_orders = session.execute(
            select(func.count())
            .select_from(ArenaPaperOrder)
            .where(ArenaPaperOrder.book_id == book.id)
        ).scalar_one()
        n_fills = session.execute(
            select(func.count())
            .select_from(ArenaPaperFill)
            .where(ArenaPaperFill.book_id == book.id)
        ).scalar_one()
        statuses: dict[str, int] = {
            str(st): int(n)
            for st, n in session.execute(
                select(ArenaPaperOrder.status, func.count())
                .where(ArenaPaperOrder.book_id == book.id)
                .group_by(ArenaPaperOrder.status)
            ).all()
        }
        out.append({
            "genome_id": g.id, "label": g.label, "stage": g.stage, "status": g.status,
            "book_id": book.id, "book_status": book.status, "equity": round(book.equity_usd, 4),
            "cash": round(book.cash_usd, 4), "fees": round(book.fees_usd, 4),
            "n_trades": book.n_trades, "orders": n_orders, "fills": n_fills,
            "order_statuses": statuses, "holdings": json.loads(book.holdings_json or "{}"),
            "days": round(snap.days, 3), "net_return": snap.net_return,
            "max_drawdown": snap.max_drawdown, "btc_hold": snap.btc_hold_return,
            "backtest": vars(snap.backtest), "processed_minutes": m.get("processed_minutes"),
            "eligible": el.eligible,
            "criteria": {c.code: (c.ok, c.detail) for c in el.criteria},
        })  # fmt: skip
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="fichier SQLite cible (pas data/platform.db)")
    parser.add_argument("--promote", type=int, default=3)
    parser.add_argument("--genomes", type=str, default="", help="ids separes par des virgules")
    parser.add_argument("--hours", type=float, default=24.0)
    parser.add_argument("--step", type=int, default=1, help="minutes entre deux passages")
    parser.add_argument("--review", action="store_true", help="revue hebdomadaire forcee")
    parser.add_argument("--notify", action="store_true")
    parser.add_argument("--funding-db", type=str, default="")
    parser.add_argument("--out", type=str, default="", help="resume JSON (fichier)")
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    target = Path(args.db).expanduser().resolve()
    if target == Path(settings.db_file).expanduser().resolve():
        log.error("arena_paper_refused", reason="base de la plateforme", db=str(target))
        raise SystemExit(2)
    engine = build_engine(target)
    init_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    root = settings.data_dir / "arena"
    store, signals = CandleStore(root), SignalStore(root)
    last = store.last_ts(BTC_PAIR)
    if last is None:
        raise SystemExit("pas de bougies BTC/USDT dans data/arena/ohlcv")
    end = last + 2 * STEP_MS  # la derniere bougie est cloturee a last + 1 min
    start = end - int(args.hours * HOUR_MS)
    with factory() as session:
        ids = (
            [int(x) for x in args.genomes.split(",") if x.strip()]
            if args.genomes
            else pick_genomes(session, args.promote)
        )
        promoted = promote(session, ids, start)
    log.info("arena_paper_script_promoted", genomes=ids, promoted=promoted, start_ms=start)
    funding_db = Path(args.funding_db or settings.db_file).expanduser().resolve()
    reader = funding_reader(funding_db) if funding_db.exists() else None
    t0 = time.perf_counter()
    ticks = 0
    slowest = 0.0
    for now in range(start + args.step * STEP_MS, end + 1, args.step * STEP_MS):
        t = time.perf_counter()
        rep = run_paper(
            now, session_factory=factory, store=store, signals=signals, notify=args.notify,
            funding=reader is not None, funding_reader=reader,
        )  # fmt: skip
        slowest = max(slowest, time.perf_counter() - t)
        ticks += 1
        if rep.get("errors"):
            log.error("arena_paper_script_tick_errors", now_ms=now, report=rep)
    elapsed = time.perf_counter() - t0
    review = None
    if args.review:
        review = pl.run_review(
            datetime.fromtimestamp(end / 1000, UTC), weekly=True, force=True,
            session_factory=factory, notify=args.notify,
        )  # fmt: skip
    # idempotence : rejouer le dernier instant ne doit rien ecrire
    again = run_paper(
        end, session_factory=factory, store=store, signals=signals, notify=False,
        funding=reader is not None, funding_reader=reader,
    )  # fmt: skip
    with factory() as session:
        result = {
            "ticks": ticks,
            "seconds": round(elapsed, 1),
            "mean_tick_s": round(elapsed / max(ticks, 1), 3),
            "slowest_tick_s": round(slowest, 3),
            "window": [
                datetime.fromtimestamp(start / 1000, UTC).isoformat(),
                datetime.fromtimestamp(end / 1000, UTC).isoformat(),
            ],
            "replay_again": again,
            "review": review,
            "agents": summary(session),
        }
    text = json.dumps(result, indent=2, default=str, ensure_ascii=False)
    if args.out:
        Path(args.out).expanduser().write_text(text, encoding="utf-8")
    log.info("arena_paper_script_done", db=str(target), out=args.out, result=text)


if __name__ == "__main__":
    main()
