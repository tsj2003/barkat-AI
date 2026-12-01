"""The doorkeeper. One login = one dukaan = one sqlite book.

A dukaan runs on a phone, not on an email address: login is a 10-digit
mobile number + a 4-digit PIN. PINs are scrypt-hashed with a per-login
salt. Sessions are HMAC-SHA256-signed tokens (JWT-shaped, stdlib only,
30 din) — no third-party auth service, no key in frontend code.

The registry (bol-accounts.db) only maps logins to book files under
shops_dir. It never holds khata, balances or GSTINs of the parties —
that stays inside each shop's own book.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import unicodedata
from pathlib import Path
from typing import Any

from app import settings as settings_mod

TOKEN_DAYS = 30
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
PIN_RE = re.compile(r"^\d{4}$")

_DDL = """
CREATE TABLE IF NOT EXISTS logins (
    phone       TEXT PRIMARY KEY,
    pin_hash    TEXT NOT NULL,
    owner_name  TEXT NOT NULL DEFAULT '',
    slug        TEXT NOT NULL,
    created_ts  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_logins_slug ON logins(slug);
CREATE TABLE IF NOT EXISTS shops (
    slug        TEXT PRIMARY KEY,
    legal_name  TEXT NOT NULL DEFAULT '',
    db_path     TEXT NOT NULL,
    created_ts  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS shop_users (
    phone       TEXT NOT NULL,
    slug        TEXT NOT NULL,
    role        TEXT NOT NULL DEFAULT 'OWNER',
    created_ts  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (phone, slug)
);
CREATE TABLE IF NOT EXISTS subscriptions (
    slug        TEXT PRIMARY KEY,
    plan        TEXT NOT NULL DEFAULT 'shop',
    status      TEXT NOT NULL DEFAULT 'active',
    updated_ts  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class AuthError(Exception):
    """Signup/login refusal; routes turn this into a 401/409."""


_conn: Any = None


def _conn_or_open():
    global _conn
    if _conn is None:
        from app.db_engine import (
            open_postgres_schema,
            open_sqlite,
            uses_postgres,
        )
        from app.schema_postgres import ACCOUNTS_DDL, ACCOUNTS_SCHEMA

        if uses_postgres():
            _conn = open_postgres_schema(ACCOUNTS_SCHEMA)
            _conn.executescript(ACCOUNTS_DDL)
        else:
            path = Path(settings_mod.settings.accounts_db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            _conn = open_sqlite(str(path))
            _conn.executescript(_DDL)
        _migrate_accounts(_conn)
        _conn.commit()
    return _conn


def _migrate_accounts(c) -> None:
    """Old books had UNIQUE logins.slug (one phone per dukaan). Staff need same slug."""
    if getattr(c, "bol_dialect", "sqlite") == "postgres":
        for r in c.execute("SELECT phone, slug FROM logins"):
            c.execute(
                "INSERT OR IGNORE INTO shop_users (phone, slug, role) VALUES (?, ?, 'OWNER')",
                (r["phone"], r["slug"]),
            )
            c.execute(
                "INSERT OR IGNORE INTO subscriptions (slug) VALUES (?)", (r["slug"],),
            )
        return
    sql = ""
    row = c.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='logins'"
    ).fetchone()
    if row:
        sql = row["sql"] or ""
    if "UNIQUE" in sql.upper() and "slug" in sql:
        c.executescript("""
        CREATE TABLE logins_v2 (
            phone       TEXT PRIMARY KEY,
            pin_hash    TEXT NOT NULL,
            owner_name  TEXT NOT NULL DEFAULT '',
            slug        TEXT NOT NULL,
            created_ts  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );
        INSERT INTO logins_v2 SELECT phone, pin_hash, owner_name, slug, created_ts
            FROM logins;
        DROP TABLE logins;
        ALTER TABLE logins_v2 RENAME TO logins;
        CREATE INDEX IF NOT EXISTS idx_logins_slug ON logins(slug);
        """)
    for r in c.execute("SELECT phone, slug FROM logins"):
        c.execute(
            "INSERT OR IGNORE INTO shop_users (phone, slug, role) VALUES (?, ?, 'OWNER')",
            (r["phone"], r["slug"]),
        )
        c.execute(
            "INSERT OR IGNORE INTO subscriptions (slug) VALUES (?)", (r["slug"],),
        )


def reset() -> None:
    """Tests point settings.accounts_db_path at a tmp file, then call this."""
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = None
    from app.repositories.sqlite_identity import forget_connection_flags
    forget_connection_flags()


# ------------------------------------------------------------------ crypto

def _hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}${dk.hex()}"


def _pin_ok(pin: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split("$", 1)
        dk = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt_hex),
                            n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:                       # noqa: BLE001 — malformed hash
        return False


def _secret() -> bytes:
    c = _conn_or_open()
    row = c.execute("SELECT value FROM meta WHERE key = 'jwt_secret'").fetchone()
    if row is not None:
        return bytes.fromhex(row["value"])
    secret = secrets.token_bytes(32)
    c.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('jwt_secret', ?)",
              (secret.hex(),))
    c.commit()
    return secret


# ------------------------------------------------------------------ tokens

def token_for(phone: str, slug: str, role: str = "OWNER") -> str:
    raw = json.dumps(
        {"sub": phone, "shop": slug, "role": role,
         "exp": int(time.time()) + TOKEN_DAYS * 86400},
        separators=(",", ":"),
    )
    payload = base64.urlsafe_b64encode(raw.encode()).rstrip(b"=").decode()
    sig = base64.urlsafe_b64encode(
        hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    return f"{payload}.{sig}"


def verify(token: str | None) -> dict | None:
    """-> {sub, shop} when the signature and expiry hold, else None."""
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    expect = base64.urlsafe_b64encode(
        hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    if not hmac.compare_digest(sig, expect):
        return None
    try:
        pad = "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload + pad))
    except Exception:                        # noqa: BLE001
        return None
    if claims.get("exp", 0) < time.time():
        return None
    slug = claims.get("shop", "")
    phone = claims.get("sub", "")
    if not _conn_or_open().execute(
            "SELECT 1 FROM shops WHERE slug = ?", (slug,)).fetchone():
        return None                          # shop deregistered -> token dead
    role = claims.get("role") or role_of(phone, slug) or "OWNER"
    return {"sub": phone, "shop": slug, "role": role}


def role_of(phone: str, slug: str) -> str:
    row = _conn_or_open().execute(
        "SELECT role FROM shop_users WHERE phone = ? AND slug = ?",
        (phone, slug),
    ).fetchone()
    if row:
        return row["role"]
    own = _conn_or_open().execute(
        "SELECT 1 FROM logins WHERE phone = ? AND slug = ?", (phone, slug)
    ).fetchone()
    return "OWNER" if own else "VIEWER"


def subscription_of(slug: str) -> dict:
    row = _conn_or_open().execute(
        "SELECT * FROM subscriptions WHERE slug = ?", (slug,)
    ).fetchone()
    if row:
        return dict(row)
    return {"slug": slug, "plan": "shop", "status": "active"}


def set_plan(slug: str, plan: str, status: str = "active") -> dict:
    from app import plans as plan_mod
    plan = plan_mod.resolve(plan)
    c = _conn_or_open()
    c.execute(
        "INSERT INTO subscriptions (slug, plan, status, updated_ts)"
        " VALUES (?, ?, ?, datetime('now', 'localtime'))"
        " ON CONFLICT(slug) DO UPDATE SET plan=excluded.plan,"
        " status=excluded.status,"
        " updated_ts=datetime('now', 'localtime')",
        (slug, plan, status),
    )
    c.commit()
    return subscription_of(slug)


def is_platform_admin(phone: str) -> bool:
    admin = (settings_mod.settings.platform_admin_phone or "").strip()
    return bool(admin) and admin == (phone or "").strip()


def users_of(slug: str) -> list[dict]:
    rows = _conn_or_open().execute(
        "SELECT phone, role, created_ts FROM shop_users WHERE slug = ? ORDER BY role, phone",
        (slug,),
    ).fetchall()
    return [dict(r) for r in rows]


def invite(owner_phone: str, slug: str, phone: str, pin: str, role: str,
           owner_name: str = "") -> dict:
    """Dusra user isi kitab par. Role OWNER nahi unless caller OWNER."""
    from app.rbac import ROLES
    phone, pin, role = (phone or "").strip(), (pin or "").strip(), (role or "VIEWER").upper()
    if not PHONE_RE.match(phone) or not PIN_RE.match(pin):
        raise AuthError("number 10 digit aur PIN 4 digit ka ho")
    if role not in ROLES or role == "OWNER":
        raise AuthError("ye role nahi de sakte")
    c = _conn_or_open()
    if not c.execute("SELECT 1 FROM shops WHERE slug = ?", (slug,)).fetchone():
        raise AuthError("dukaan nahi mili")
    if role_of(owner_phone, slug) not in ("OWNER", "ADMIN"):
        raise AuthError("users.manage OWNER/ADMIN ke paas hai")
    from app import plans as plan_mod
    try:
        plan_mod.assert_under(
            slug, "users",
            len(c.execute(
                "SELECT phone FROM shop_users WHERE slug = ?", (slug,),
            ).fetchall()),
        )
    except plan_mod.PlanError as e:
        raise AuthError(str(e)) from None
    if c.execute("SELECT 1 FROM logins WHERE phone = ?", (phone,)).fetchone():
        raise AuthError("ye number pehle se registered hai")
    db_path_row = c.execute("SELECT db_path FROM shops WHERE slug = ?", (slug,)).fetchone()
    try:
        c.execute(
            "INSERT INTO logins (phone, pin_hash, owner_name, slug) VALUES (?, ?, ?, ?)",
            (phone, _hash_pin(pin), owner_name, slug),
        )
        c.execute(
            "INSERT INTO shop_users (phone, slug, role) VALUES (?, ?, ?)",
            (phone, slug, role),
        )
        c.commit()
    except Exception:  # noqa: BLE001
        c.rollback()
        raise AuthError("invite fail") from None
    return {"phone": phone, "slug": slug, "role": role,
            "db_path": db_path_row["db_path"] if db_path_row else ""}


def list_tenants() -> list[dict]:
    rows = _conn_or_open().execute(
        "SELECT s.slug, s.legal_name, s.db_path, s.created_ts,"
        " COALESCE(sub.plan,'shop') AS plan, COALESCE(sub.status,'active') AS status"
        " FROM shops s LEFT JOIN subscriptions sub ON sub.slug = s.slug"
        " ORDER BY s.created_ts DESC"
    ).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------- slugs

def _ascii_slug(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore")
    text = "".join(ch if ch.isalnum() else "-" for ch in folded.decode().lower())
    base = re.sub(r"-+", "-", text).strip("-")[:24] or "dukaan"
    return f"{base}-{secrets.token_hex(2)}"


def _unique_slug(c, name: str) -> str:
    for _ in range(8):
        slug = _ascii_slug(name)
        if not c.execute("SELECT 1 FROM shops WHERE slug = ?", (slug,)).fetchone():
            return slug
    raise AuthError("dukaan ka naam rakhna mushkil hai — dobara koshish karo")


# ----------------------------------------------------------- signup / login

_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]$|"
                       r"^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]{3}$")
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")


def _validate_profile(profile: dict) -> None:
    """Invoice ke liye jo zaroori hai wo signup par hi maango — baad me
    khaali GSTIN/dead QR ka bill nahi chapta (pehli friction ka jawab)."""
    gstin = (profile.get("gstin") or "").strip().upper()
    if gstin and not _GSTIN_RE.match(gstin):
        raise AuthError("GSTIN 15 character ka sahi likho (state2 + PAN + "
                        "entity + Z + check)")
    pan = (profile.get("pan") or "").strip().upper()
    if pan and not _PAN_RE.match(pan):
        raise AuthError("PAN 10 character ka sahi likho (AAAAA9999A)")
    pincode = (profile.get("pincode") or "").strip()
    if pincode and not _PINCODE_RE.match(pincode):
        raise AuthError("pincode 6 digit ka sahi likho")
    upi = (profile.get("upi_id") or "").strip()
    if upi and ("@" not in upi or len(upi) < 6):
        raise AuthError("UPI ID galat hai (jaise 9811xxxxx@oksbi)")
    # UPI / business QR optional — bill stamps without Scan & Pay QR.


def signup(phone: str, pin: str, shop_name: str, owner_name: str = "",
           trade: str = "general", profile: dict | None = None) -> dict:
    phone, pin, shop_name, owner_name = (
        (phone or "").strip(), (pin or "").strip(),
        (shop_name or "").strip(), (owner_name or "").strip(),
    )
    trade = (trade or "general").strip().lower()
    if trade not in ("general", "kirana", "electronics", "medical", "plywood"):
        trade = "general"
    if not PHONE_RE.match(phone):
        raise AuthError("10 digit ka sahi mobile number likho")
    if not PIN_RE.match(pin):
        raise AuthError("PIN sirf 4 digit ka ho")
    if not shop_name:
        raise AuthError("dukaan ka naam likho")
    profile = profile or {}
    _validate_profile(profile)

    c = _conn_or_open()
    if c.execute("SELECT 1 FROM logins WHERE phone = ?", (phone,)).fetchone():
        raise AuthError("ye number pehle se registered hai — login karo")

    slug = _unique_slug(c, shop_name)
    db_path = str(Path(settings_mod.settings.shops_dir) / f"{slug}.db")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    from app import db                      # late: db owns per-book connections
    tok = db.set_book(db_path)
    try:
        conn = db.get_conn()                # opens + migrates, NO Junia seed
        prefix = (profile.get("invoice_prefix") or re.sub(
            r"[^A-Z0-9]", "",
            unicodedata.normalize("NFKD", shop_name.split()[0])
            .encode("ascii", "ignore").decode().upper())[:8] or "BOL")
        conn.execute(
            "UPDATE shop SET legal_name = ?, invoice_prefix = ?, slug = ?,"
            " trade = ?, trade_name = ?, owner_name = ?, address1 = ?,"
            " address2 = ?, city = ?, pincode = ?, state_code = ?,"
            " phone = ?, email = ?, gstin = ?, pan = ?, upi_id = ?,"
            " tax_inclusive = ?, default_gst = ? WHERE id = 1",
            (shop_name, prefix, slug, trade,
             profile.get("trade_name", ""), owner_name,
             profile.get("address1", ""), profile.get("address2", ""),
             profile.get("city", ""), profile.get("pincode", ""),
             profile.get("state_code", "07"), phone,
             profile.get("email", ""), gstin_up := (profile.get("gstin") or "").upper(),
             (profile.get("pan") or "").upper(), profile.get("upi_id", ""),
             1 if profile.get("tax_inclusive", True) else 0,
             float(profile.get("default_gst") or 18)),
        )
        conn.commit()
    finally:
        db.reset_book(tok)

    try:
        c.execute(
            "INSERT INTO shops (slug, legal_name, db_path) VALUES (?, ?, ?)",
            (slug, shop_name, db_path),
        )
        c.execute(
            "INSERT INTO logins (phone, pin_hash, owner_name, slug)"
            " VALUES (?, ?, ?, ?)",
            (phone, _hash_pin(pin), owner_name, slug),
        )
        c.execute(
            "INSERT OR IGNORE INTO shop_users (phone, slug, role) VALUES (?, ?, 'OWNER')",
            (phone, slug),
        )
        c.execute(
            "INSERT OR IGNORE INTO subscriptions (slug) VALUES (?)", (slug,),
        )
        c.commit()
    except Exception:                        # noqa: BLE001 — rollback the book
        c.rollback()
        from app import db as dbmod
        dbmod.drop_book(db_path)
        raise AuthError("ye number pehle se registered hai — login karo") from None
    return {"token": token_for(phone, slug, "OWNER"),
            "phone": phone, "shop": {"slug": slug, "legal_name": shop_name},
            "role": "OWNER"}


def login(phone: str, pin: str) -> dict:
    c = _conn_or_open()
    row = c.execute("SELECT * FROM logins WHERE phone = ?",
                    ((phone or "").strip(),)).fetchone()
    if row is None or not _pin_ok((pin or "").strip(), row["pin_hash"]):
        raise AuthError("number ya PIN galat hai")
    role = role_of(row["phone"], row["slug"])
    return {"token": token_for(row["phone"], row["slug"], role),
            "phone": row["phone"], "shop": _shop_brief(row["slug"]),
            "role": role}


def _shop_brief(slug: str) -> dict:
    row = _conn_or_open().execute(
        "SELECT slug, legal_name FROM shops WHERE slug = ?", (slug,)).fetchone()
    return dict(row) if row else {"slug": slug, "legal_name": ""}


def book_path(slug: str) -> str | None:
    """Which sqlite file does this dukaan's book live in?"""
    row = _conn_or_open().execute(
        "SELECT db_path FROM shops WHERE slug = ?", (slug,)).fetchone()
    return row["db_path"] if row else None


def grant(phone: str, pin: str, slug: str, legal_name: str = "") -> dict:
    """Give a login to an EXISTING book (the legacy junia bol.db)."""
    if not PHONE_RE.match(phone or "") or not PIN_RE.match(pin or ""):
        raise AuthError("number 10 digit aur PIN 4 digit ka ho")
    c = _conn_or_open()
    if slug == "junia":
        db_path = settings_mod.settings.database_path
        legal_name = legal_name or settings_mod.settings.junia_legal_name
    else:
        found = c.execute("SELECT db_path, legal_name FROM shops WHERE slug = ?",
                          (slug,)).fetchone()
        if found is None:
            raise AuthError(f"aisi kitab registered nahi hai: {slug}")
        db_path, legal_name = found["db_path"], found["legal_name"]
    c.execute("INSERT OR IGNORE INTO shops (slug, legal_name, db_path)"
              " VALUES (?, ?, ?)", (slug, legal_name, db_path))
    if c.execute("SELECT 1 FROM logins WHERE phone = ?", (phone,)).fetchone():
        c.rollback()
        raise AuthError("ye number pehle se registered hai")
    c.execute("INSERT INTO logins (phone, pin_hash, owner_name, slug)"
              " VALUES (?, ?, '', ?)", (phone, _hash_pin(pin), slug))
    c.execute("INSERT OR IGNORE INTO shop_users (phone, slug, role)"
              " VALUES (?, ?, 'OWNER')", (phone, slug))
    c.execute("INSERT OR IGNORE INTO subscriptions (slug) VALUES (?)", (slug,))
    c.commit()
    return {"phone": phone, "slug": slug, "db_path": db_path}


# --------------------------------------------------------------------- CLI

def main() -> None:
    ap = argparse.ArgumentParser(description="Bol doorkeeper — grant a login")
    ap.add_argument("phone", help="10-digit mobile")
    ap.add_argument("pin", help="4-digit PIN")
    ap.add_argument("--slug", default="junia",
                    help="which book to grant (default: legacy junia)")
    args = ap.parse_args()
    print(grant(args.phone, args.pin, args.slug))


if __name__ == "__main__":
    main()
