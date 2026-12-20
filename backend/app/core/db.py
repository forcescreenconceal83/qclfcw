# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Moteur SQLite en mode WAL et fabrique de sessions."""

from __future__ import annotations

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _apply_pragmas(dbapi_connection: object, _record: object) -> None:
    cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def build_engine(db_file: Path | str) -> Engine:
    """Construit un engine SQLite WAL pour le chemin donne (ou ':memory:')."""
    if str(db_file) == ":memory:":
        url = "sqlite+pysqlite:///:memory:"
    else:
        path = Path(db_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite+pysqlite:///{path}"
    engine = create_engine(url, future=True, connect_args={"check_same_thread": False})
    if str(db_file) != ":memory:":
        event.listen(engine, "connect", _apply_pragmas)
    return engine


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = build_engine(get_settings().db_file)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _session_factory


def set_engine(engine: Engine) -> None:
    """Permet aux tests d'injecter un engine (memoire)."""
    global _engine, _session_factory
    _engine = engine
    _session_factory = sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine: Engine | None = None) -> None:
    from app.core.migrate import add_missing_columns
    from app.models import Base

    eng = engine or get_engine()
    Base.metadata.create_all(eng)
    add_missing_columns(eng)


@contextmanager
def session_scope() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """Dependance FastAPI."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
