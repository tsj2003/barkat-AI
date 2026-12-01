"""SQLite implementations of identity repositories (accounts DB).

PostgreSQL-compatible interfaces live in app.repositories; this module
is the current adapter only.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from pathlib import Path

from app.repositories import (
    BranchRecord,
    BusinessRecord,
    DeviceSessionRecord,
    MembershipRecord,
    Repositories,
    UserRecord,
)
from app.settings import settings

_IDENTITY_DDL = """
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL DEFAULT '',
    phone       TEXT UNIQUE,
    email       TEXT UNIQUE,
    pin_hash    TEXT,
    created_ts  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS auth_identities (
    id              TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL REFERENCES users(id),
    provider        TEXT NOT NULL,
    provider_sub    TEXT NOT NULL,
    email_verified  INTEGER NOT NULL DEFAULT 0,
    created_ts      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE(provider, provider_sub)
);
CREATE TABLE IF NOT EXISTS businesses (
    id              TEXT PRIMARY KEY,
    slug            TEXT NOT NULL UNIQUE,
    legal_name      TEXT NOT NULL DEFAULT '',
    owner_user_id   TEXT NOT NULL,
    trade_type      TEXT NOT NULL DEFAULT '',
    settings_json   TEXT NOT NULL DEFAULT '{}',
    created_ts      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS business_members (
    user_id         TEXT NOT NULL,
    business_id     TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'OWNER',
    created_ts      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (user_id, business_id)
);
CREATE TABLE IF NOT EXISTS branches (
    id              TEXT PRIMARY KEY,
    business_id     TEXT NOT NULL,
    name            TEXT NOT NULL DEFAULT 'Main',
    is_default      INTEGER NOT NULL DEFAULT 1,
    created_ts      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_branches_biz ON branches(business_id);
CREATE TABLE IF NOT EXISTS device_sessions (
    id                   TEXT PRIMARY KEY,
    user_id              TEXT NOT NULL,
    token_hash           TEXT NOT NULL UNIQUE,
    device_label         TEXT NOT NULL DEFAULT '',
    active_business_id   TEXT,
    active_branch_id     TEXT,
    last_seen_ts         TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    revoked              INTEGER NOT NULL DEFAULT 0,
    created_ts           TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS otp_requests (
    id           TEXT PRIMARY KEY,
    phone        TEXT NOT NULL,
    code_hash    TEXT NOT NULL,
    expires_ts   REAL NOT NULL,
    attempts     INTEGER NOT NULL DEFAULT 0,
    created_ts   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_otp_phone ON otp_requests(phone);
CREATE TABLE IF NOT EXISTS oauth_states (
    state          TEXT PRIMARY KEY,
    code_verifier  TEXT NOT NULL,
    nonce          TEXT NOT NULL,
    redirect_uri   TEXT NOT NULL,
    return_to      TEXT NOT NULL DEFAULT '/',
    expires_ts     REAL NOT NULL
);
"""


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


class SqliteUserRepository:
    def __init__(self, conn: sqlite3.Connection):
        self._c = conn

    def get_by_id(self, user_id: str) -> UserRecord | None:
        r = self._c.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row(r) if r else None

    def get_by_phone(self, phone: str) -> UserRecord | None:
        r = self._c.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        return self._row(r) if r else None

    def get_by_email(self, email: str) -> UserRecord | None:
        r = self._c.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return self._row(r) if r else None

    def create(self, user: UserRecord) -> UserRecord:
        uid = user.id or _new_id("usr")
        self._c.execute(
            "INSERT INTO users (id, name, phone, email, pin_hash) VALUES (?, ?, ?, ?, ?)",
            (uid, user.name or "", user.phone, user.email, user.pin_hash),
        )
        return UserRecord(id=uid, name=user.name or "", phone=user.phone,
                          email=user.email, pin_hash=user.pin_hash)

    def set_pin_hash(self, user_id: str, pin_hash: str) -> None:
        self._c.execute("UPDATE users SET pin_hash = ? WHERE id = ?",
                        (pin_hash, user_id))

    @staticmethod
    def _row(r) -> UserRecord:
        return UserRecord(
            id=r["id"], name=r["name"] or "", phone=r["phone"],
            email=r["email"], pin_hash=r["pin_hash"],
        )


class SqliteBusinessRepository:
    def __init__(self, conn: sqlite3.Connection):
        self._c = conn

    def get(self, business_id: str) -> BusinessRecord | None:
        r = self._c.execute(
            "SELECT * FROM businesses WHERE id = ?", (business_id,)
        ).fetchone()
        return self._biz(r) if r else None

    def get_by_slug(self, slug: str) -> BusinessRecord | None:
        r = self._c.execute(
            "SELECT * FROM businesses WHERE slug = ?", (slug,)
        ).fetchone()
        return self._biz(r) if r else None

    def list_for_user(self, user_id: str) -> list[tuple[BusinessRecord, str]]:
        rows = self._c.execute(
            "SELECT b.*, m.role FROM businesses b"
            " JOIN business_members m ON m.business_id = b.id"
            " WHERE m.user_id = ? ORDER BY b.legal_name",
            (user_id,),
        ).fetchall()
        return [(self._biz(r), r["role"]) for r in rows]

    def create(self, business: BusinessRecord) -> BusinessRecord:
        bid = business.id or _new_id("biz")
        self._c.execute(
            "INSERT INTO businesses (id, slug, legal_name, owner_user_id, trade_type, settings_json)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (bid, business.slug, business.legal_name, business.owner_user_id,
             business.trade_type or "", business.settings_json or "{}"),
        )
        return BusinessRecord(
            id=bid, slug=business.slug, legal_name=business.legal_name,
            owner_user_id=business.owner_user_id, trade_type=business.trade_type,
            settings_json=business.settings_json or "{}",
        )

    @staticmethod
    def _biz(r) -> BusinessRecord:
        return BusinessRecord(
            id=r["id"], slug=r["slug"], legal_name=r["legal_name"],
            owner_user_id=r["owner_user_id"], trade_type=r["trade_type"] or "",
            settings_json=r["settings_json"] or "{}",
        )


class SqliteBranchRepository:
    def __init__(self, conn: sqlite3.Connection):
        self._c = conn

    def list_for_business(self, business_id: str) -> list[BranchRecord]:
        rows = self._c.execute(
            "SELECT * FROM branches WHERE business_id = ? ORDER BY is_default DESC, name",
            (business_id,),
        ).fetchall()
        return [self._br(r) for r in rows]

    def create(self, branch: BranchRecord) -> BranchRecord:
        bid = branch.id or _new_id("brn")
        self._c.execute(
            "INSERT INTO branches (id, business_id, name, is_default) VALUES (?, ?, ?, ?)",
            (bid, branch.business_id, branch.name or "Main",
             1 if branch.is_default else 0),
        )
        return BranchRecord(
            id=bid, business_id=branch.business_id,
            name=branch.name or "Main", is_default=branch.is_default,
        )

    def get_default(self, business_id: str) -> BranchRecord | None:
        r = self._c.execute(
            "SELECT * FROM branches WHERE business_id = ? AND is_default = 1 LIMIT 1",
            (business_id,),
        ).fetchone()
        return self._br(r) if r else None

    @staticmethod
    def _br(r) -> BranchRecord:
        return BranchRecord(
            id=r["id"], business_id=r["business_id"],
            name=r["name"], is_default=bool(r["is_default"]),
        )


class SqliteMembershipRepository:
    def __init__(self, conn: sqlite3.Connection):
        self._c = conn

    def add(self, member: MembershipRecord) -> None:
        self._c.execute(
            "INSERT INTO business_members (user_id, business_id, role)"
            " VALUES (?, ?, ?)"
            " ON CONFLICT(user_id, business_id) DO UPDATE SET role = excluded.role",
            (member.user_id, member.business_id, member.role),
        )

    def role_of(self, user_id: str, business_id: str) -> str | None:
        r = self._c.execute(
            "SELECT role FROM business_members WHERE user_id = ? AND business_id = ?",
            (user_id, business_id),
        ).fetchone()
        return r["role"] if r else None


class SqliteSessionRepository:
    def __init__(self, conn: sqlite3.Connection):
        self._c = conn

    def create(self, session: DeviceSessionRecord) -> DeviceSessionRecord:
        sid = session.id or _new_id("ses")
        self._c.execute(
            "INSERT INTO device_sessions"
            " (id, user_id, token_hash, device_label, active_business_id, active_branch_id)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (sid, session.user_id, session.token_hash, session.device_label or "",
             session.active_business_id, session.active_branch_id),
        )
        return DeviceSessionRecord(
            id=sid, user_id=session.user_id, token_hash=session.token_hash,
            device_label=session.device_label or "",
            active_business_id=session.active_business_id,
            active_branch_id=session.active_branch_id,
        )

    def get_by_token_hash(self, token_hash: str) -> DeviceSessionRecord | None:
        r = self._c.execute(
            "SELECT * FROM device_sessions WHERE token_hash = ? AND revoked = 0",
            (token_hash,),
        ).fetchone()
        return self._row(r) if r else None

    def get_by_id(self, session_id: str) -> DeviceSessionRecord | None:
        r = self._c.execute(
            "SELECT * FROM device_sessions WHERE id = ? AND revoked = 0",
            (session_id,),
        ).fetchone()
        return self._row(r) if r else None

    def _row(self, r) -> DeviceSessionRecord:
        return DeviceSessionRecord(
            id=r["id"], user_id=r["user_id"], token_hash=r["token_hash"],
            device_label=r["device_label"] or "",
            active_business_id=r["active_business_id"],
            active_branch_id=r["active_branch_id"],
        )

    def revoke(self, session_id: str) -> None:
        self._c.execute(
            "UPDATE device_sessions SET revoked = 1 WHERE id = ?", (session_id,)
        )

    def set_active(
        self, session_id: str, business_id: str, branch_id: str | None
    ) -> None:
        self._c.execute(
            "UPDATE device_sessions SET active_business_id = ?, active_branch_id = ?,"
            " last_seen_ts = datetime('now', 'localtime') WHERE id = ?",
            (business_id, branch_id, session_id),
        )


_IDENTITY_READY: set[int] = set()
_BACKFILL_DONE: set[int] = set()


def forget_connection_flags() -> None:
    """Drop per-connection schema flags. Tests reopen a fresh database."""
    _IDENTITY_READY.clear()
    _BACKFILL_DONE.clear()


def ensure_identity_schema(conn) -> None:
    """Create identity tables once per connection.

    Running the full script on every /api/auth/me made the shop sit on
    Loading while each statement crossed the network.
    """
    key = id(conn)
    if key in _IDENTITY_READY:
        return
    dialect = getattr(conn, "bol_dialect", "sqlite")
    if dialect == "postgres":
        from app.schema_postgres import ACCOUNTS_DDL
        conn.executescript(ACCOUNTS_DDL)
        conn.commit()
    else:
        conn.executescript(_IDENTITY_DDL)
        conn.commit()
    _IDENTITY_READY.add(key)


def sqlite_repos(conn: sqlite3.Connection) -> Repositories:
    ensure_identity_schema(conn)
    return Repositories(
        users=SqliteUserRepository(conn),
        businesses=SqliteBusinessRepository(conn),
        branches=SqliteBranchRepository(conn),
        memberships=SqliteMembershipRepository(conn),
        sessions=SqliteSessionRepository(conn),
    )


def backfill_from_legacy(conn) -> int:
    """Map existing logins/shops → users/businesses/branches. Idempotent."""
    from app.db_engine import table_exists

    ensure_identity_schema(conn)
    if not table_exists(conn, "logins"):
        return 0
    logins = conn.execute("SELECT phone, pin_hash, owner_name, slug FROM logins").fetchall()
    n = 0
    repos = sqlite_repos(conn)
    for row in logins:
        phone, pin_hash, owner_name, slug = (
            row["phone"], row["pin_hash"], row["owner_name"] or "", row["slug"],
        )
        user = repos.users.get_by_phone(phone)
        if user is None:
            user = repos.users.create(UserRecord(
                id="", name=owner_name or phone, phone=phone, pin_hash=pin_hash,
            ))
            n += 1
        biz = repos.businesses.get_by_slug(slug)
        if biz is None:
            shop = conn.execute(
                "SELECT legal_name FROM shops WHERE slug = ?", (slug,)
            ).fetchone()
            legal = (shop["legal_name"] if shop else "") or owner_name or slug
            biz = repos.businesses.create(BusinessRecord(
                id="", slug=slug, legal_name=legal, owner_user_id=user.id,
            ))
            n += 1
        if not repos.memberships.role_of(user.id, biz.id):
            repos.memberships.add(MembershipRecord(
                user_id=user.id, business_id=biz.id, role="OWNER",
            ))
        if not repos.branches.list_for_business(biz.id):
            repos.branches.create(BranchRecord(
                id="", business_id=biz.id, name="Main", is_default=True,
            ))
        # phone provider identity
        exists = conn.execute(
            "SELECT 1 FROM auth_identities WHERE provider = 'phone' AND provider_sub = ?",
            (phone,),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO auth_identities (id, user_id, provider, provider_sub, email_verified)"
                " VALUES (?, ?, 'phone', ?, 1)",
                (_new_id("aid"), user.id, phone),
            )
    conn.commit()
    return n


def accounts_connection() -> sqlite3.Connection:
    """Same file as legacy doorkeeper; identity tables live alongside."""
    from app import accounts
    return accounts._conn_or_open()
