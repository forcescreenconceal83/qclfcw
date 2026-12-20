# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Telechargement des poids du zoo de modeles de l'arene depuis Hugging Face (ADR-031).

Kronos-mini et Kronos-small avec leurs tokenizers, Chronos-Bolt tiny et base, Chronos-2,
CryptoBERT. Revisions figees dans app/arena/models/weights.py. Les poids vont dans
<data_dir>/arena/models/<dossier>/, hors git. Idempotent : un modele deja present est saute,
sauf avec --force.

Aucune ecriture SQLite : peut tourner sur l'hote pendant que la pile Docker tourne.

Usage : uv run python scripts/arena_models_pull.py [--data-dir /chemin/vers/data]
        [--only kronos-mini,chronos-bolt-tiny] [--force]
La variable d'environnement ARENA_DATA_DIR remplace aussi le data_dir des settings.
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

from app.arena.models.weights import WEIGHTS, is_downloaded, local_path, models_root
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

log = get_logger("arena_models_pull")


def dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-dir",
        type=str,
        default=os.environ.get("ARENA_DATA_DIR", ""),
        help="dossier data/ (defaut : data_dir des settings)",
    )
    parser.add_argument(
        "--only", type=str, default="", help="dossiers locaux, separes par virgules"
    )
    parser.add_argument("--force", action="store_true", help="retelecharger meme si present")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    data_dir = Path(args.data_dir) if args.data_dir else settings.data_dir
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    from huggingface_hub import snapshot_download

    root = models_root(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    log.info("arena_models_pull_start", root=str(root), models=len(WEIGHTS))
    for spec in WEIGHTS:
        if only and spec.local_name not in only:
            continue
        dest = local_path(data_dir, spec)
        if is_downloaded(data_dir, spec) and not args.force:
            log.info("arena_models_pull_skip", repo=spec.repo_id, path=str(dest))
            continue
        t0 = time.time()
        try:
            snapshot_download(
                repo_id=spec.repo_id,
                revision=spec.revision,
                local_dir=dest,
                allow_patterns=list(spec.allow_patterns) or None,
            )
        except Exception as exc:  # noqa: BLE001
            # un depot en echec n'arrete pas les autres ; la relance reprend
            log.error("arena_models_pull_failed", repo=spec.repo_id, error=str(exc)[:300])
            continue
        log.info(
            "arena_models_pull_done",
            repo=spec.repo_id,
            revision=spec.revision,
            path=str(dest),
            mb=round(dir_size(dest) / 1e6, 1),
            seconds=round(time.time() - t0, 1),
        )
    log.info("arena_models_pull_end", total_mb=round(dir_size(root) / 1e6, 1))


if __name__ == "__main__":
    main()
