"""SQLite on disk. The counter never needs a cloud to think."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager

from app.settings import settings

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None


def get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        conn = sqlite3.connect(
            settings.database_path, check_same_thread=False, timeout=10.0
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        _conn = conn
    return _conn


def reset() -> None:
    """Tests point settings.database_path at a tmp file, then call this."""
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = None


@contextmanager
def tx():
    """BEGIN IMMEDIATE write transaction. Do not nest; one unit of work = one tx."""
    conn = get_conn()
    with _lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
