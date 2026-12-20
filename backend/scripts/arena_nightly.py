# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Run nocturne de l'arene lance a la main, dans une base SQLite designee (jamais la base de la
plateforme depuis l'hote : WAL partage avec le conteneur, voir la memoire du projet).

Lit les bougies minute de data/arena/ohlcv (lecture seule) et ecrit genomes, generation,
resultats et promotions dans la base passee par --db (tables creees si besoin).

L'AI-Engine (lot 10.9) passe apres la generation, comme dans l'application : en mode degrade
(gabarit, aucune proposition) sauf si `--llm` charge les cles LLM du stockage chiffre
(`data/secrets.json.enc`, ADR-013 ; seules les cles LLM sont lues) ou si l'environnement en
fournit une. Le cout est journalise dans `llm_calls` de la base --db, et le budget quotidien
s'applique a cette base. `--no-ai-engine` le desactive.

Series externes (lot 10.8) : previsions et sentiment stockes dans data/arena/signals, funding
Bybit lu dans `--funding-db` (par defaut la base de la plateforme) en lecture seule (`mode=ro`,
aucune ecriture possible). `--no-externals` les desactive, `--no-funding` le funding seul.
LightGBM est reentraine avant la composition (previsions ecrites dans data/arena/signals/lgbm,
fin d'entrainement dans arena_models de la base --db) ; `--no-lgbm` saute cette etape.

Usage : uv run python scripts/arena_nightly.py --db /chemin/arena-run.db [--size 1000]
        [--top 500] [--date AAAA-MM-JJ] [--notify] [--llm | --no-ai-engine]
        [--funding-db FICHIER] [--no-funding] [--no-externals] [--no-lgbm]
Suivi : logs JSON sur la sortie standard (evenements arena_nightly_*, arena_engine_*).
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.orm import sessionmaker

from app.arena.nightly import NightlyConfig, run_nightly
from app.core.config import get_settings
from app.core.db import build_engine, init_db
from app.core.logging import configure_logging, get_logger

log = get_logger("arena_nightly_script")

LLM_KEYS = frozenset(
    {"llm_provider", "anthropic_api_key", "llm_model", "openai_api_key", "openai_model",
     "llm_daily_budget_usd"}
)  # fmt: skip


def apply_llm_keys() -> list[str]:
    """Cles LLM du stockage chiffre appliquees aux Settings du script (rien d'autre)."""
    from app.core.secrets import apply_overrides, get_store

    values = {k: v for k, v in get_store().load().items() if k in LLM_KEYS}
    return apply_overrides(get_settings(), values)


def funding_reader(db_file: Path) -> Any:
    """Lecture des taux de funding dans une base ouverte en lecture seule."""
    from app.arena.externals import read_funding
    from app.arena.sentiment import readonly_session

    def read(pairs: Sequence[str], start_ms: int, end_ms: int) -> dict[str, Any]:
        session = readonly_session(db_file)
        try:
            return read_funding(session, pairs, start_ms, end_ms)
        finally:
            bind = session.get_bind()
            session.close()
            bind.dispose()  # type: ignore[union-attr]

    return read


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="fichier SQLite cible (pas data/platform.db)")
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--top", type=int, default=500)
    parser.add_argument("--date", type=str, default="", help="date du run, defaut aujourd'hui")
    parser.add_argument("--notify", action="store_true", help="envoie le resume Discord")
    parser.add_argument("--llm", action="store_true", help="cles LLM du stockage chiffre")
    parser.add_argument("--no-ai-engine", action="store_true", help="sans AI-Engine")
    parser.add_argument("--funding-db", type=str, default="", help="base du funding (lecture)")
    parser.add_argument("--no-funding", action="store_true", help="sans funding")
    parser.add_argument("--no-externals", action="store_true", help="sans series externes")
    parser.add_argument("--no-lgbm", action="store_true", help="sans reentrainement LightGBM")
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    target = Path(args.db).expanduser().resolve()
    if target == Path(settings.db_file).expanduser().resolve():
        log.error("arena_nightly_refused", reason="base de la plateforme", db=str(target))
        raise SystemExit(2)
    engine = build_engine(target)
    init_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    run_date = date.fromisoformat(args.date) if args.date else None
    if args.llm and not args.no_ai_engine:
        applied = apply_llm_keys()
        log.info("arena_nightly_llm_keys", keys=sorted(k for k in applied if "key" not in k))
    funding_db = Path(args.funding_db or settings.db_file).expanduser().resolve()
    reader = funding_reader(funding_db) if funding_db.exists() else None
    config = NightlyConfig(
        size=args.size,
        top_n=args.top,
        ai_engine=not args.no_ai_engine,
        externals=not args.no_externals,
        funding=not args.no_funding and reader is not None,
        lgbm=not args.no_lgbm,
    )
    report = run_nightly(
        run_date,
        session_factory=factory,
        config=config,
        notify=args.notify,
        funding_reader=reader,
    )
    log.info("arena_nightly_script_done", db=str(target), report=json.dumps(report))


if __name__ == "__main__":
    main()
