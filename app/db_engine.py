"""SQLite vs PostgreSQL connection helpers.

Fiscal truth lives in the shop book (SQLite file today, Postgres schema
when DATABASE_URL is set). Redis is never a ledger. See docs/DATABASE.md.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Sequence

from app import settings as settings_mod

_DML = frozenset({
    "INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE", "ALTER", "DROP",
    "TRUNCATE", "GRANT", "REVOKE",
})
# Integer primary keys. Other inserts use a text id from Python, so asking
# Postgres for lastval() is three extra round trips to another region.
_SERIAL_ID_TABLES = frozenset({
    "utterances", "drafts", "instruments", "quotations",
    "day_closes", "stock_lots",
})
_INSERT_TABLE_RE = re.compile(
    r"(?is)^insert\s+(?:or\s+\w+\s+)?into\s+([a-z_][a-z0-9_]*)"
)

_NOW_RE = re.compile(
    r"datetime\s*\(\s*'now'\s*,\s*'localtime'\s*\)",
    re.IGNORECASE,
)
_PG_NOW = "to_char(NOW(), 'YYYY-MM-DD HH24:MI:SS')"
_OR_IGNORE_RE = re.compile(r"(?i)INSERT\s+OR\s+IGNORE\s+INTO")
_OR_REPLACE_RE = re.compile(r"(?i)INSERT\s+OR\s+REPLACE\s+INTO")
_BEGIN_IMM_RE = re.compile(r"(?i)^BEGIN\s+IMMEDIATE\b")
_IFNULL_RE = re.compile(r"(?i)\bIFNULL\s*\(")
_NOCASE_RE = re.compile(r"(?i)\s+COLLATE\s+NOCASE\b")
_QMARK_RE = re.compile(r"\?")


def uses_postgres() -> bool:
    """True when this process should open Postgres for accounts + shop books.

    Pytest stays on SQLite unless BOL_TEST_POSTGRES=1 so a developer
    DATABASE_URL in .env cannot break the existing suite.
    """
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("BOL_TEST_POSTGRES") != "1":
        return False
    mode = (getattr(settings_mod.settings, "bol_db", "auto") or "auto").strip().lower()
    url = (getattr(settings_mod.settings, "database_url", "") or "").strip()
    if mode == "sqlite":
        return False
    if mode == "postgres":
        if not url:
            raise RuntimeError("BOL_DB=postgres requires DATABASE_URL")
        return True
    return bool(url)


def database_url() -> str:
    return (getattr(settings_mod.settings, "database_url", "") or "").strip()


def schema_name_for_book(path: str) -> str:
    """Map a shop book identifier (still a sqlite-style path) to a PG schema."""
    raw = (path or "").strip()
    if raw.lower().startswith("pg:"):
        stem = raw[3:]
    else:
        stem = Path(raw).stem if raw else "legacy"
    stem = re.sub(r"[^a-z0-9_]+", "_", stem.lower()).strip("_") or "legacy"
    name = f"shop_{stem}"
    return name[:63]


class CompatRow:
    """sqlite3.Row-like: row['col'], row[0], dict(row), keys()."""

    def __init__(self, names: Sequence[str], values: Sequence[Any]):
        self._names = list(names)
        self._values = list(values)
        self._map = {n: v for n, v in zip(self._names, self._values)}

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._map[key]

    def __iter__(self):
        return iter(self._values)

    def keys(self):
        return list(self._names)

    def __len__(self):
        return len(self._values)

    def __contains__(self, key):
        if isinstance(key, int):
            return 0 <= key < len(self._values)
        return key in self._map


class PgCursor:
    def __init__(self, result, lastrowid: int | None):
        self._result = result
        self.lastrowid = lastrowid
        self.description = getattr(result, "description", None)
        # sqlite3.Cursor.rowcount. learn_alias reads this after INSERT.
        # Missing it became AttributeError → "andar galti" on every new SKU.
        rc = getattr(result, "rowcount", None) if result is not None else None
        self.rowcount = -1 if rc is None else int(rc)

    def _wrap(self, row):
        if row is None:
            return None
        names = [d[0] for d in (self.description or ())]
        if not names:
            names = [str(i) for i in range(len(row))]
        return CompatRow(names, row)

    def fetchone(self):
        if self._result is None:
            return None
        return self._wrap(self._result.fetchone())

    def fetchall(self):
        if self._result is None:
            return []
        return [self._wrap(r) for r in self._result.fetchall()]

    def __iter__(self):
        if self._result is None:
            return iter(())
        def _gen():
            for r in self._result:
                yield self._wrap(r)
        return _gen()


def adapt_sql(sql: str) -> str:
    """Rewrite SQLite-flavored SQL so Postgres can run the same callers."""
    s = sql.strip()
    if not s:
        return s
    s = _NOW_RE.sub(_PG_NOW, s)
    s = _IFNULL_RE.sub("COALESCE(", s)
    s = _NOCASE_RE.sub("", s)
    s = _BEGIN_IMM_RE.sub("BEGIN", s)
    had_ignore = bool(_OR_IGNORE_RE.search(s))
    s = _OR_IGNORE_RE.sub("INSERT INTO", s)
    s = _OR_REPLACE_RE.sub("INSERT INTO", s)
    if had_ignore and "ON CONFLICT" not in s.upper():
        s = s.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    s = _QMARK_RE.sub("%s", s)
    return s


def _split_sql(script: str) -> list[str]:
    out: list[str] = []
    buf: list[str] = []
    in_str = False
    i = 0
    n = len(script)
    while i < n:
        ch = script[i]
        if in_str:
            buf.append(ch)
            if ch == "'" and i + 1 < n and script[i + 1] == "'":
                buf.append(script[i + 1])
                i += 2
                continue
            if ch == "'":
                in_str = False
            i += 1
            continue
        if ch == "-" and i + 1 < n and script[i + 1] == "-":
            while i < n and script[i] != "\n":
                i += 1
            continue
        if ch == "'":
            in_str = True
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def _insert_table(sql: str) -> str:
    match = _INSERT_TABLE_RE.match(sql.strip())
    return match.group(1).lower() if match else ""


def _verb(sql: str) -> str:
    for tok in sql.strip().split():
        if tok.startswith("-"):
            continue
        return tok.upper().rstrip(";")
    return ""


class PgConn:
    """sqlite3.Connection duck-type over one Postgres connection + schema."""

    bol_dialect = "postgres"

    def __init__(self, raw, schema: str | None):
        self._raw = raw
        self._schema = schema
        self._tx = False
        self._lastrowid: int | None = None
        self.row_factory = None

    def execute(self, sql: str, params: Iterable[Any] | None = None):
        raw_sql = sql.strip()
        if not raw_sql:
            return PgCursor(None, None)
        verb = _verb(raw_sql)
        if verb == "PRAGMA":
            return self._pragma(raw_sql)
        adapted = adapt_sql(raw_sql)
        verb = _verb(adapted)
        if verb == "BEGIN":
            if not self._tx:
                self._raw.execute("BEGIN")
                self._tx = True
            return PgCursor(None, None)
        if verb == "COMMIT":
            self.commit()
            return PgCursor(None, None)
        if verb == "ROLLBACK":
            # ROLLBACK TO SAVEPOINT must not abort the whole unit of work.
            if "SAVEPOINT" in raw_sql.upper():
                self._raw.execute(adapted)
                return PgCursor(None, None)
            self.rollback()
            return PgCursor(None, None)
        if not self._tx and verb in _DML:
            self._raw.execute("BEGIN")
            self._tx = True
        args: tuple[Any, ...] | None
        if params is None:
            args = None
        elif isinstance(params, (list, tuple)):
            args = tuple(params)
        else:
            args = tuple(params)
        if args:
            result = self._raw.execute(adapted, args)
        else:
            result = self._raw.execute(adapted)
        last = None
        if verb == "INSERT" and _insert_table(adapted) in _SERIAL_ID_TABLES:
            last = self._fetch_lastval()
            self._lastrowid = last
        return PgCursor(result, last)

    def _fetch_lastval(self) -> int | None:
        # lastval() errors abort the PG transaction; isolate with a savepoint.
        self._raw.execute("SAVEPOINT bol_lastval")
        try:
            row = self._raw.execute("SELECT lastval()").fetchone()
            self._raw.execute("RELEASE SAVEPOINT bol_lastval")
            return int(row[0]) if row and row[0] is not None else None
        except Exception:  # noqa: BLE001 — no identity in this session
            try:
                self._raw.execute("ROLLBACK TO SAVEPOINT bol_lastval")
            except Exception:
                pass
            return None

    def _pragma(self, sql: str) -> PgCursor:
        m = re.match(r"(?i)PRAGMA\s+user_version\s*=\s*(\d+)", sql.strip())
        if m:
            self.execute(
                "INSERT INTO schema_meta (key, value) VALUES ('user_version', ?)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (m.group(1),),
            )
            return PgCursor(None, None)
        if re.match(r"(?i)PRAGMA\s+user_version\s*$", sql.strip()):
            row = self.execute(
                "SELECT value FROM schema_meta WHERE key = 'user_version'"
            ).fetchone()
            ver = int(row[0]) if row else 0
            return PgCursor(_SingleResult(["user_version"], [(ver,)]), None)
        return PgCursor(_SingleResult(["ok"], [(0,)]), None)

    def executescript(self, script: str) -> None:
        self.commit()
        for stmt in _split_sql(script):
            if _verb(stmt) == "PRAGMA" and "user_version" not in stmt.lower():
                continue
            if re.match(r"(?i)CREATE\s+VIRTUAL\s+TABLE", stmt):
                continue
            self.execute(stmt)

    def commit(self) -> None:
        if self._tx:
            self._raw.execute("COMMIT")
            self._tx = False

    def rollback(self) -> None:
        if self._tx:
            self._raw.execute("ROLLBACK")
            self._tx = False

    def close(self) -> None:
        try:
            self.rollback()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._raw.close()
        except Exception:  # noqa: BLE001
            pass

    @property
    def lastrowid(self) -> int | None:
        return self._lastrowid


class _SingleResult:
    def __init__(self, names: list[str], rows: list[tuple]):
        self.description = [(n,) for n in names]
        self._rows = list(rows)
        self._i = 0

    def fetchone(self):
        if self._i >= len(self._rows):
            return None
        row = self._rows[self._i]
        self._i += 1
        return row

    def fetchall(self):
        rest = self._rows[self._i:]
        self._i = len(self._rows)
        return rest

    def __iter__(self):
        return iter(self.fetchall())


def table_exists(conn, name: str) -> bool:
    dialect = getattr(conn, "bol_dialect", "sqlite")
    if dialect == "postgres":
        row = conn.execute(
            "SELECT 1 FROM information_schema.tables"
            " WHERE table_schema = current_schema() AND table_name = ?",
            (name.lower(),),
        ).fetchone()
        return row is not None
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def _psycopg_connect(url: str | None = None):
    import psycopg

    url = (url or database_url()).strip()
    if not url:
        raise RuntimeError("DATABASE_URL is empty")
    raw = psycopg.connect(url, autocommit=True)
    raw.execute("SET TIME ZONE 'Asia/Kolkata'")
    return raw


def open_postgres_schema(schema: str) -> PgConn:
    from psycopg import sql as pgsql

    raw = _psycopg_connect()
    ident = pgsql.Identifier(schema)
    raw.execute(pgsql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(ident))
    raw.execute(pgsql.SQL("SET search_path TO {}, public").format(ident))
    return PgConn(raw, schema)


def drop_postgres_schema(schema: str, url: str | None = None) -> None:
    from psycopg import sql as pgsql

    raw = _psycopg_connect(url)
    try:
        raw.execute(
            pgsql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                pgsql.Identifier(schema)
            )
        )
    finally:
        raw.close()


def open_sqlite(path: str) -> sqlite3.Connection:
    parent = Path(path).parent
    if str(parent) not in ("", "."):
        parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn
