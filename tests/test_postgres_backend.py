"""Postgres backend smoke: skip unless DATABASE_URL or local docker is up.

SQLite remains the default for the rest of the suite (see conftest +
BOL_TEST_POSTGRES). Inventory still uses stock_moves on the shop book.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from app.db_engine import uses_postgres


def _probe_url() -> str | None:
    # Only explicit test URL or local compose — never a random DATABASE_URL.
    url = (os.environ.get("BOL_TEST_DATABASE_URL") or "").strip()
    candidates = [
        u for u in (
            url,
            "postgresql://bol:bol@127.0.0.1:5433/bol",
            "postgresql://bol:bol@127.0.0.1:5432/bol",
        ) if u
    ]
    try:
        import psycopg
    except ImportError:
        return None
    for cand in candidates:
        try:
            conn = psycopg.connect(cand, autocommit=True, connect_timeout=2)
            conn.execute("SELECT 1")
            conn.close()
            return cand
        except Exception:  # noqa: BLE001
            continue
    return None


PG_URL = _probe_url()
pytestmark = pytest.mark.skipif(
    PG_URL is None, reason="Postgres not available (set BOL_TEST_DATABASE_URL or docker compose up)"
)


@pytest.fixture(autouse=True)
def shop():
    """Do not use the suite-wide SQLite shop fixture on this module."""
    yield


@pytest.fixture()
def pg_settings(tmp_path, monkeypatch):
    os.environ["BOL_TEST_POSTGRES"] = "1"
    monkeypatch.setenv("BOL_TEST_POSTGRES", "1")
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    monkeypatch.setenv("BOL_DB", "postgres")

    from app import accounts, db
    from app.settings import Settings
    import app.settings as settings_mod

    stem = "t" + uuid.uuid4().hex[:10]
    new = Settings(
        database_url=PG_URL,
        bol_db="postgres",
        database_path=str(tmp_path / f"{stem}.db"),
        accounts_db_path=str(tmp_path / f"{stem}-acc.db"),
        shops_dir=str(tmp_path / "shops"),
        extractor_llm="none",
    )
    monkeypatch.setattr(settings_mod, "settings", new)
    db.reset()
    accounts.reset()
    yield new
    db.reset()
    accounts.reset()
    os.environ.pop("BOL_TEST_POSTGRES", None)
    from app.db_engine import drop_postgres_schema, schema_name_for_book

    drop_postgres_schema(schema_name_for_book(str(tmp_path / f"{stem}.db")), url=PG_URL)


def test_postgres_opens_and_stock_move(pg_settings):
    assert uses_postgres()
    from app import db, stock
    from app.migrations import run as migrate

    conn = db.get_conn()
    migrate(conn, seed_catalog=True)
    row = conn.execute("SELECT id FROM skus LIMIT 1").fetchone()
    assert row is not None
    sku = row["id"]
    with db.tx() as c:
        stock.move(c, sku, 3, "opening")
    assert stock.qty_of(db.get_conn(), sku) == 3.0
    move = db.get_conn().execute(
        "SELECT qty, reason, godown_id FROM stock_moves WHERE sku_id = ?",
        (sku,),
    ).fetchone()
    assert move["reason"] == "opening"
    assert move["godown_id"] == "main"
    assert float(move["qty"]) == 3.0


def test_postgres_accounts_login_session(pg_settings, tmp_path):
    from app import accounts
    from app.repositories.sqlite_identity import accounts_connection, sqlite_repos
    from app.repositories import DeviceSessionRecord, UserRecord

    phone = "9810" + f"{uuid.uuid4().int % 1_000_000:06d}"
    out = accounts.signup(phone, "1234", "PG Test Shop")
    assert out["token"]
    assert out["shop"]["slug"]
    me = accounts.verify(out["token"])
    assert me is not None
    assert me["sub"] == phone

    conn = accounts_connection()
    repos = sqlite_repos(conn)
    user = repos.users.create(UserRecord(id="", name="OTP User", phone="9822" + phone[-6:]))
    raw_hash = uuid.uuid4().hex * 2
    sess = repos.sessions.create(DeviceSessionRecord(
        id="", user_id=user.id, token_hash=raw_hash, device_label="test",
    ))
    conn.commit()
    got = repos.sessions.get_by_token_hash(raw_hash)
    assert got is not None
    assert got.user_id == user.id
    assert sess.id == got.id
    from app.db_engine import drop_postgres_schema, schema_name_for_book
    from app.settings import settings as st
    drop_postgres_schema(
        schema_name_for_book(str(Path(st.shops_dir) / f"{out['shop']['slug']}.db")),
        url=PG_URL,
    )
