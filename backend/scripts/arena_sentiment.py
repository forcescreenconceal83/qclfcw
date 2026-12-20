# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Sentiment CryptoBERT de tout l'historique de la table news (ADR-031, P10).

Lit la base en lecture seule (mode=ro, aucune ecriture possible) et ecrit uniquement des
fichiers numpy dans <data_dir>/arena/signals/cryptobert/ : peut tourner sur l'hote pendant que
la pile Docker tourne. Reprend la ou il s'est arrete (articles deja scores sautes).

Usage : uv run python scripts/arena_sentiment.py [--data-dir /chemin/vers/data] [--db fichier]
La variable d'environnement ARENA_DATA_DIR remplace aussi le data_dir des settings ; la base par
defaut est <data_dir>/platform.db.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from app.arena.models.registry import load_sentiment_model, model_info
from app.arena.sentiment import load_news, readonly_session, score_news
from app.arena.signals import SignalStore
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

log = get_logger("arena_sentiment")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-dir",
        type=str,
        default=os.environ.get("ARENA_DATA_DIR", ""),
        help="dossier data/ (defaut : data_dir des settings)",
    )
    parser.add_argument("--db", type=str, default="", help="base SQLite (lecture seule)")
    parser.add_argument("--threads", type=int, default=0, help="threads torch (0 : defaut)")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    data_dir = Path(args.data_dir) if args.data_dir else settings.data_dir
    db_file = Path(args.db) if args.db else data_dir / "platform.db"
    if args.threads > 0:
        import torch

        torch.set_num_threads(args.threads)

    with readonly_session(db_file) as session:
        news = load_news(session)
    log.info("arena_sentiment_start", articles=len(news), db=str(db_file))
    model = load_sentiment_model(model_info("cryptobert"), data_dir)
    run = score_news(model, news, SignalStore(data_dir / "arena"))
    log.info(
        "arena_sentiment_done",
        articles=run.articles,
        scored=run.scored,
        seconds=round(run.seconds, 1),
        per_article_ms=round(run.per_article_ms, 2),
        written=run.written,
    )


if __name__ == "__main__":
    main()
