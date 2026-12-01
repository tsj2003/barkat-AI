"""Shop book connections. SQLite file per dukaan, or one Postgres schema
per dukaan when DATABASE_URL is set.

Callers still use get_conn() / set_book(); they never choose a tenant id
from the browser. Redis is not used here — inventory stays on this book.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from app.db_engine import (
    open_postgres_schema,
    open_sqlite,
    schema_name_for_book,
    uses_postgres,
)
from app import settings as settings_mod

_lock = threading.RLock()
_conn: Any = None
_tenant: ContextVar[str | None] = ContextVar("bol_book", default=None)
_books: dict[str, Any] = {}
_tx_depth: ContextVar[int] = ContextVar("bol_tx_depth", default=0)


def in_tx() -> bool:
    """True while db.tx() owns the current connection. Nested commits are unsafe."""
    return _tx_depth.get() > 0


def _open(path: str, seed_catalog: bool):
    if uses_postgres():
        conn = open_postgres_schema(schema_name_for_book(path))
    else:
        conn = open_sqlite(path)
    from app.migrations import run as migrate
    migrate(conn, seed_catalog=seed_catalog)
    return conn


def get_conn():
    global _conn
    path = _tenant.get()
    if path is None:
        with _lock:
            if _conn is None:
                _conn = _open(settings_mod.settings.database_path, seed_catalog=True)
            return _conn
    with _lock:
        if path not in _books:
            _books[path] = _open(path, seed_catalog=False)
        return _books[path]


def set_book(path: str | None):
    """Doorkeeper middleware: point this request at one shop's book."""
    return _tenant.set(path)


def reset_book(token) -> None:
    _tenant.reset(token)


def reset() -> None:
    """Tests point settings at tmp files, then call this."""
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = None
    with _lock:
        for c in _books.values():
            c.close()
        _books.clear()


def drop_book(path: str) -> None:
    """Best-effort cleanup after a failed signup (Postgres schema or sqlite file)."""
    from pathlib import Path

    from app.db_engine import drop_postgres_schema

    if uses_postgres():
        try:
            drop_postgres_schema(schema_name_for_book(path))
        except Exception:  # noqa: BLE001
            pass
        return
    Path(path).unlink(missing_ok=True)


@contextmanager
def tx():
    """BEGIN IMMEDIATE write transaction. Do not nest; one unit of work = one tx."""
    conn = get_conn()
    token = _tx_depth.set(_tx_depth.get() + 1)
    try:
        with _lock:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    finally:
        _tx_depth.reset(token)
