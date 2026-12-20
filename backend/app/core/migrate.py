# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Migration legere SQLite : ajoute les colonnes manquantes des modeles (ADD COLUMN).

Suffisant pour un projet mono-instance en SQLite ; les changements destructifs (suppression,
renommage) exigent une migration manuelle documentee dans docs/decisions.md.
"""

from __future__ import annotations

from sqlalchemy import Engine, inspect, text

from app.core.logging import get_logger
from app.models import Base

log = get_logger(__name__)


def add_missing_columns(engine: Engine) -> list[str]:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    added: list[str] = []
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            present = {c["name"] for c in inspector.get_columns(table.name)}
            for col in table.columns:
                if col.name in present:
                    continue
                ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" '
                ddl += col.type.compile(dialect=engine.dialect)
                arg = getattr(col.default, "arg", None)
                if arg is not None and not callable(arg):
                    if isinstance(arg, str):
                        ddl += f" DEFAULT '{arg}'"
                    elif isinstance(arg, bool):
                        ddl += f" DEFAULT {int(arg)}"
                    elif isinstance(arg, int | float):
                        ddl += f" DEFAULT {arg}"
                conn.execute(text(ddl))
                added.append(f"{table.name}.{col.name}")
    if added:
        log.info("migrated_columns", added=added)
    return added
