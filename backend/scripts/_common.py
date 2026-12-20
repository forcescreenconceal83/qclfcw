# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Utilitaires partages par les scripts one-shot."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import get_settings

PAIRS_FILE = get_settings().data_dir / "pairs.json"


def save_pairs(pairs: list[dict[str, Any]]) -> None:
    PAIRS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PAIRS_FILE.write_text(json.dumps(pairs, indent=2))


def load_pairs() -> list[dict[str, Any]]:
    if not PAIRS_FILE.exists():
        raise SystemExit(f"{PAIRS_FILE} absent : lancer scripts/backfill_funding.py d'abord")
    data: list[dict[str, Any]] = json.loads(Path(PAIRS_FILE).read_text())
    return data
