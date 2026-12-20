# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Execution des collectes lourdes hors du processus de l'API (ADR-023).

`python -m app.research.cli assets` telecharge et analyse plusieurs dizaines de Mo de JSON
(DefiLlama, CoinGecko, DexScreener) : dans le processus uvicorn, ce travail tenait le verrou de
l'interpreteur et figeait l'API plusieurs minutes. Le planificateur lance donc ces collectes dans
un processus Python separe.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

from app.core.logging import get_logger

log = get_logger(__name__)

COMMANDS = ("assets", "news")


def run_assets() -> dict[str, Any]:
    from app.core.config import get_settings
    from app.core.db import session_scope
    from app.research.jobs import refresh_asset_data, snapshot_assets
    from app.revolutx.service import latest_snapshot

    with session_scope() as s:
        snap = latest_snapshot(s)
        assets = snapshot_assets(snap.payload_json) if snap is not None else []
    if not assets:
        return {"skipped": "aucun calcul Revolut X"}
    with session_scope() as s:
        report = refresh_asset_data(s, get_settings(), assets)
    return {"assets": len(assets), "saved": report.get("saved", {})}


def run_news() -> dict[str, Any]:
    from app.core.config import get_settings
    from app.core.db import session_scope
    from app.research.jobs import collect_news

    with session_scope() as s:
        report = collect_news(s, get_settings())
    return {"stored": report.get("stored", 0), "errors": report.get("errors", {})}


def run_in_subprocess(command: str, timeout_s: float = 1800.0) -> int:
    """Lance `python -m app.research.cli <command>` et attend sa fin. Code retour du processus."""
    if command not in COMMANDS:
        raise ValueError(f"commande inconnue : {command}")
    try:
        done = subprocess.run(
            [sys.executable, "-m", "app.research.cli", command],
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        log.warning("research_subprocess_timeout", command=command, timeout_s=timeout_s)
        return -1
    if done.returncode != 0:
        log.warning("research_subprocess_failed", command=command, code=done.returncode)
    return done.returncode


def main(argv: list[str]) -> int:
    from app.core.config import get_settings
    from app.core.db import init_db
    from app.core.logging import configure_logging
    from app.core.secrets import load_and_apply

    if len(argv) != 1 or argv[0] not in COMMANDS:
        log.error("research_cli_usage", usage="python -m app.research.cli assets|news")
        return 2
    configure_logging(get_settings().log_level)
    load_and_apply()
    init_db()
    report = run_assets() if argv[0] == "assets" else run_news()
    log.info("research_cli_done", command=argv[0], **report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
