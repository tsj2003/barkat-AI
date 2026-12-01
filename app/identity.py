"""Identity + OTP auth service (User → Business → Branch)."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

from app import accounts, auth_jwt
from app.providers import (
    generate_otp,
    get_otp_provider,
    hash_otp,
    otp_still_valid,
)
from app.providers.google import GoogleAuthError, get_google_provider, pkce_pair
from app.repositories import (
    BranchRecord,
    BusinessRecord,
    DeviceSessionRecord,
    MembershipRecord,
    UserRecord,
)
from app.repositories.sqlite_identity import (
    _BACKFILL_DONE,
    accounts_connection,
    backfill_from_legacy,
    sqlite_repos,
)
from app.settings import settings

PHONE_RE = re.compile(r"^[6-9]\d{9}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
OTP_TTL_SECONDS = 300
OTP_MAX_ATTEMPTS = 5
OTP_COOLDOWN_SECONDS = 30
OTP_RATE_WINDOW = 3600
OTP_RATE_MAX = 8


class IdentityError(Exception):
    pass


def _repos():
    conn = accounts_connection()
    if id(conn) not in _BACKFILL_DONE:
        backfill_from_legacy(conn)
        _BACKFILL_DONE.add(id(conn))
    return sqlite_repos(conn), conn


def _token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _issue_session(user_id: str, business_id: str | None, branch_id: str | None,
                   device_label: str = "") -> str:
    repos, conn = _repos()
    raw = secrets.token_urlsafe(32)
    repos.sessions.create(DeviceSessionRecord(
        id="", user_id=user_id, token_hash=_token_hash(raw),
        device_label=device_label,
        active_business_id=business_id,
        active_branch_id=branch_id,
    ))
    conn.commit()
    return raw


def _me_payload(user_id: str, session) -> dict:
    repos, _ = _repos()
    user = repos.users.get_by_id(user_id)
    if not user:
        raise IdentityError("user nahi mila")
    businesses = []
    for biz, role in repos.businesses.list_for_user(user_id):
        branches = [
            {
                "id": b.id,
                "business_id": b.business_id,
                "name": b.name,
                "is_default": b.is_default,
            }
            for b in repos.branches.list_for_business(biz.id)
        ]
        businesses.append({
            "id": biz.id,
            "slug": biz.slug,
            "legal_name": biz.legal_name,
            "trade_type": biz.trade_type or None,
            "role": role,
            "branches": branches,
        })
    return {
        "user": {
            "id": user.id,
            "name": user.name,
            "phone": user.phone,
            "email": user.email,
            "has_pin": bool(user.pin_hash),
        },
        "businesses": businesses,
        "active_business_id": session.active_business_id if session else None,
        "active_branch_id": session.active_branch_id if session else None,
        "needs_onboarding": len(businesses) == 0,
    }


OAUTH_STATE_TTL = 600
OAUTH_STATE_COOKIE = "bol_oauth_state"


def session_from_token(raw: str | None):
    if not raw:
        return None
    repos, _ = _repos()
    if auth_jwt.looks_like_jwt(raw):
        claims = auth_jwt.verify_access_jwt(raw)
        if not claims:
            return None
        sess = repos.sessions.get_by_id(str(claims["sid"]))
        if not sess or sess.user_id != claims["sub"]:
            return None
        return sess
    return repos.sessions.get_by_token_hash(_token_hash(raw))


def resolve_session(
    cookie: str | None = None, authorization: str | None = None
):
    """Cookie opaque/JWT first, then Authorization: Bearer."""
    sess = session_from_token(cookie)
    if sess:
        return sess
    token = _bearer_token(authorization)
    if token:
        return session_from_token(token)
    return None


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def me_from_token(raw: str | None) -> dict:
    sess = session_from_token(raw)
    if not sess:
        raise IdentityError("pehle login karo")
    return _me_payload(sess.user_id, sess)


def me_from_request(
    cookie: str | None = None, authorization: str | None = None
) -> dict:
    sess = resolve_session(cookie, authorization)
    if not sess:
        raise IdentityError("pehle login karo")
    return _me_payload(sess.user_id, sess)


def access_tokens_for(raw: str) -> dict:
    sess = session_from_token(raw)
    if not sess:
        raise IdentityError("pehle login karo")
    return {
        "access_token": auth_jwt.sign_access_jwt(
            user_id=sess.user_id, session_id=sess.id
        ),
        "token_type": "Bearer",
        "expires_in": auth_jwt.access_ttl_seconds(),
    }


def attach_tokens(me: dict, raw: str) -> dict:
    out = dict(me)
    out.update(access_tokens_for(raw))
    return out


def refresh_access(
    cookie: str | None = None, authorization: str | None = None
) -> dict:
    sess = resolve_session(cookie, authorization)
    if not sess:
        raise IdentityError("pehle login karo")
    return {
        "access_token": auth_jwt.sign_access_jwt(
            user_id=sess.user_id, session_id=sess.id
        ),
        "token_type": "Bearer",
        "expires_in": auth_jwt.access_ttl_seconds(),
    }


def auth_providers_status() -> dict:
    """Honest availability — never pretend a channel works."""
    from app.providers.email import get_email_provider
    from app.providers.firebase_auth import get_firebase_provider
    from app.providers import get_otp_provider

    email = get_email_provider()
    firebase = get_firebase_provider()
    google = get_google_provider()
    otp = get_otp_provider()
    phone_mode = "none"
    if firebase.configured():
        phone_mode = "firebase"
    elif otp.configured():
        phone_mode = "dev"
    email_mode = "none"
    if email.configured():
        email_mode = "smtp" if settings.smtp_host else "dev"
    return {
        "phone": phone_mode,
        "email": email_mode,
        "google": google.oauth_configured(),
        "firebase": firebase.configured(),
    }


def _store_otp(conn, dest: str, code: str) -> None:
    salt = secrets.token_hex(8)
    oid = f"otp_{secrets.token_hex(8)}"
    conn.execute(
        "INSERT INTO otp_requests (id, phone, code_hash, expires_ts, attempts)"
        " VALUES (?, ?, ?, ?, 0)",
        (oid, dest, hash_otp(code, salt) + "$" + salt,
         time.time() + OTP_TTL_SECONDS),
    )


def _check_otp_rate(conn, dest: str) -> None:
    since = time.time() - OTP_RATE_WINDOW
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM otp_requests WHERE phone = ? AND expires_ts > ?",
        (dest, since),
    ).fetchone()["c"]
    if n >= OTP_RATE_MAX:
        raise IdentityError("bahut OTP maange — thodi der baad try karo")
    recent = conn.execute(
        "SELECT expires_ts FROM otp_requests WHERE phone = ?"
        " ORDER BY expires_ts DESC LIMIT 1",
        (dest,),
    ).fetchone()
    if recent:
        issued = recent["expires_ts"] - OTP_TTL_SECONDS
        if time.time() - issued < OTP_COOLDOWN_SECONDS:
            raise IdentityError(
                f"{OTP_COOLDOWN_SECONDS} second baad phir OTP maango"
            )


def _verify_stored_otp(conn, dest: str, code: str) -> None:
    row = conn.execute(
        "SELECT * FROM otp_requests WHERE phone = ? ORDER BY expires_ts DESC LIMIT 1",
        (dest,),
    ).fetchone()
    if not row:
        raise IdentityError("pehle OTP maango")
    if not otp_still_valid(row["expires_ts"]):
        raise IdentityError("OTP ki samay-seema khatm — naya maango")
    if row["attempts"] >= OTP_MAX_ATTEMPTS:
        raise IdentityError("bahut galat tries — naya OTP maango")
    stored = row["code_hash"]
    try:
        digest, salt = stored.split("$", 1)
    except ValueError:
        raise IdentityError("OTP invalid") from None
    if not hmac.compare_digest(hash_otp(code, salt), digest):
        conn.execute(
            "UPDATE otp_requests SET attempts = attempts + 1 WHERE id = ?",
            (row["id"],),
        )
        conn.commit()
        raise IdentityError("OTP galat hai")
    conn.execute("DELETE FROM otp_requests WHERE phone = ?", (dest,))


def _session_for_user(user_id: str) -> tuple[dict, str]:
    repos, conn = _repos()
    businesses = repos.businesses.list_for_user(user_id)
    biz_id = businesses[0][0].id if len(businesses) == 1 else None
    branch_id = None
    if biz_id:
        br = repos.branches.get_default(biz_id)
        branch_id = br.id if br else None
    conn.commit()
    raw = _issue_session(user_id, biz_id, branch_id)
    return me_from_token(raw), raw


def request_otp(phone: str) -> dict:
    """Dev / local phone OTP. Production phone SMS uses Firebase client + firebase_sign_in."""
    phone = (phone or "").strip()
    if not PHONE_RE.match(phone):
        raise IdentityError("sahi 10-digit mobile number do")
    provider = get_otp_provider()
    if not provider.configured():
        raise IdentityError(
            "Phone OTP: Firebase configure karo (VITE_FIREBASE_* + "
            "FIREBASE_CREDENTIALS_JSON), ya development me APP_ENV=development"
        )
    _, conn = _repos()
    _check_otp_rate(conn, phone)
    code = settings.otp_dev_code if (
        settings.otp_dev_code
        and (settings.app_env or "").lower() == "development"
    ) else generate_otp(6)
    _store_otp(conn, phone, code)
    conn.commit()
    result = provider.send(phone, code)
    if not result.ok:
        raise IdentityError(result.detail or "OTP nahi bhej paye")
    out = {
        "ok": True,
        "cooldown_seconds": result.cooldown_seconds or OTP_COOLDOWN_SECONDS,
        "channel": "dev",
    }
    if result.debug_code and settings.otp_expose_dev_code:
        out["debug_code"] = result.debug_code
    return out


def verify_otp(phone: str, code: str) -> tuple[dict, str]:
    phone = (phone or "").strip()
    code = (code or "").strip()
    if not PHONE_RE.match(phone):
        raise IdentityError("sahi mobile number do")
    if not code:
        raise IdentityError("OTP likho")
    repos, conn = _repos()
    _verify_stored_otp(conn, phone, code)
    user = repos.users.get_by_phone(phone)
    if user is None:
        user = repos.users.create(UserRecord(id="", name="", phone=phone))
        conn.execute(
            "INSERT INTO auth_identities (id, user_id, provider, provider_sub, email_verified)"
            " VALUES (?, ?, 'phone', ?, 1)",
            (f"aid_{secrets.token_hex(8)}", user.id, phone),
        )
    conn.commit()
    return _session_for_user(user.id)


def request_email_otp(email: str) -> dict:
    from app.brand import brand
    from app.providers.email import get_email_provider

    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise IdentityError("sahi email address likho")
    mailer = get_email_provider()
    if not mailer.configured():
        raise IdentityError(
            "Email OTP: SMTP_HOST + SMTP_FROM set karo "
            "(ya development me APP_ENV=development)"
        )
    _, conn = _repos()
    _check_otp_rate(conn, f"email:{email}")
    code = settings.otp_dev_code if (
        settings.otp_dev_code
        and (settings.app_env or "").lower() == "development"
        and not settings.smtp_host
    ) else generate_otp(6)
    _store_otp(conn, f"email:{email}", code)
    conn.commit()
    subject = f"{brand.short_name} login OTP"
    body = (
        f"Aapka OTP: {code}\n\n"
        f"{OTP_TTL_SECONDS // 60} minute me expire ho jayega.\n"
        f"Agar aapne request nahi kiya to ignore karein.\n"
    )
    try:
        mailer.send(email, subject, body)
    except Exception as e:  # noqa: BLE001
        raise IdentityError(f"email nahi bhej paye: {e}") from None
    out = {
        "ok": True,
        "cooldown_seconds": OTP_COOLDOWN_SECONDS,
        "channel": "email",
    }
    if (
        (settings.app_env or "").lower() == "development"
        and settings.otp_expose_dev_code
        and not settings.smtp_host
    ):
        out["debug_code"] = code
    return out


def verify_email_otp(email: str, code: str) -> tuple[dict, str]:
    email = (email or "").strip().lower()
    code = (code or "").strip()
    if not EMAIL_RE.match(email):
        raise IdentityError("sahi email likho")
    if not code:
        raise IdentityError("OTP likho")
    repos, conn = _repos()
    _verify_stored_otp(conn, f"email:{email}", code)
    user = repos.users.get_by_email(email)
    if user is None:
        user = repos.users.create(UserRecord(id="", name="", email=email))
        conn.execute(
            "INSERT INTO auth_identities (id, user_id, provider, provider_sub, email_verified)"
            " VALUES (?, ?, 'email', ?, 1)",
            (f"aid_{secrets.token_hex(8)}", user.id, email),
        )
    conn.commit()
    return _session_for_user(user.id)


def firebase_sign_in(id_token: str) -> tuple[dict, str]:
    from app.providers.firebase_auth import get_firebase_provider

    provider = get_firebase_provider()
    if not provider.configured():
        raise IdentityError(
            "Firebase configure nahi hai — FIREBASE_CREDENTIALS_JSON set karo"
        )
    ident = provider.verify_id_token(id_token)
    repos, conn = _repos()
    row = conn.execute(
        "SELECT user_id FROM auth_identities"
        " WHERE provider = 'firebase' AND provider_sub = ?",
        (ident.uid,),
    ).fetchone()
    if row:
        user = repos.users.get_by_id(row["user_id"])
    else:
        user = None
        phone = None
        if ident.phone:
            # +9198... → 10 digit IN
            digits = "".join(c for c in ident.phone if c.isdigit())
            if digits.startswith("91") and len(digits) >= 12:
                phone = digits[-10:]
            elif len(digits) == 10:
                phone = digits
            if phone:
                user = repos.users.get_by_phone(phone)
        if user is None and ident.email:
            user = repos.users.get_by_email(ident.email)
        if user is None:
            user = repos.users.create(UserRecord(
                id="",
                name=ident.name or "",
                phone=phone,
                email=ident.email,
            ))
        else:
            # fill missing phone/email
            if phone and not user.phone:
                conn.execute("UPDATE users SET phone = ? WHERE id = ?", (phone, user.id))
            if ident.email and not user.email:
                conn.execute(
                    "UPDATE users SET email = ? WHERE id = ?", (ident.email, user.id))
        conn.execute(
            "INSERT OR IGNORE INTO auth_identities"
            " (id, user_id, provider, provider_sub, email_verified)"
            " VALUES (?, ?, 'firebase', ?, ?)",
            (f"aid_{secrets.token_hex(8)}", user.id, ident.uid,
             1 if (ident.email_verified or ident.phone) else 0),
        )
    conn.commit()
    return _session_for_user(user.id)


def google_sign_in(id_token: str) -> tuple[dict, str]:
    provider = get_google_provider()
    if not provider.configured():
        raise IdentityError(
            "Google Sign-In configure nahi hai — GOOGLE_CLIENT_ID set karo"
        )
    try:
        ident = provider.verify_id_token(id_token)
    except GoogleAuthError as e:
        raise IdentityError(str(e)) from None
    return _google_identity_to_session(ident)


def _safe_return_to(return_to: str | None) -> str:
    path = (return_to or "/").strip() or "/"
    if not path.startswith("/") or path.startswith("//"):
        return "/"
    return path


def _redirect_uri_allowed(redirect_uri: str) -> bool:
    uri = (redirect_uri or "").strip()
    if uri.startswith("https://"):
        return True
    if uri.startswith("http://127.0.0.1") or uri.startswith("http://localhost"):
        return True
    # FastAPI TestClient + local http only. Production must be https.
    if (settings.app_env or "").lower() == "development" and uri.startswith("http://"):
        return True
    return False


def begin_google_oauth(redirect_uri: str, return_to: str = "/") -> tuple[str, str]:
    provider = get_google_provider()
    if not provider.oauth_configured():
        raise IdentityError(
            "Google Sign-In configure nahi hai — "
            "GOOGLE_CLIENT_ID aur GOOGLE_CLIENT_SECRET set karo"
        )
    if not hasattr(provider, "authorization_url"):
        raise IdentityError("Google OAuth is provider par available nahi")
    redirect_uri = (redirect_uri or "").strip()
    if not _redirect_uri_allowed(redirect_uri):
        raise IdentityError("GOOGLE_REDIRECT_URI https (ya localhost) hona chahiye")
    state = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(16)
    verifier, challenge = pkce_pair()
    _, conn = _repos()
    conn.execute("DELETE FROM oauth_states WHERE expires_ts < ?", (time.time(),))
    conn.execute(
        "INSERT INTO oauth_states"
        " (state, code_verifier, nonce, redirect_uri, return_to, expires_ts)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            state, verifier, nonce, redirect_uri,
            _safe_return_to(return_to), time.time() + OAUTH_STATE_TTL,
        ),
    )
    conn.commit()
    url = provider.authorization_url(
        redirect_uri=redirect_uri,
        state=state,
        nonce=nonce,
        code_challenge=challenge,
    )
    return url, state


def finish_google_oauth(
    code: str, state: str, cookie_state: str | None
) -> tuple[dict, str, str]:
    """Returns (me, raw_session, return_to)."""
    provider = get_google_provider()
    if not provider.oauth_configured():
        raise IdentityError(
            "Google Sign-In configure nahi hai — "
            "GOOGLE_CLIENT_ID aur GOOGLE_CLIENT_SECRET set karo"
        )
    state = (state or "").strip()
    code = (code or "").strip()
    if not state or not code:
        raise IdentityError("Google login adhura hai — dobara koshish karo")
    if not cookie_state or not hmac.compare_digest(state, cookie_state):
        raise IdentityError("Google login state galat — dobara koshish karo")
    _, conn = _repos()
    row = conn.execute(
        "SELECT * FROM oauth_states WHERE state = ?", (state,)
    ).fetchone()
    conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
    conn.commit()
    if not row:
        raise IdentityError("Google login expire ho gaya — dobara koshish karo")
    if float(row["expires_ts"]) < time.time():
        raise IdentityError("Google login expire ho gaya — dobara koshish karo")
    try:
        ident = provider.exchange_authorization_code(
            code, row["redirect_uri"], row["code_verifier"]
        )
    except GoogleAuthError as e:
        raise IdentityError(str(e)) from None
    me, raw = _google_identity_to_session(ident)
    return me, raw, _safe_return_to(row["return_to"])


def _google_identity_to_session(ident) -> tuple[dict, str]:
    repos, conn = _repos()
    row = conn.execute(
        "SELECT user_id FROM auth_identities"
        " WHERE provider = 'google' AND provider_sub = ?",
        (ident.sub,),
    ).fetchone()
    if row:
        user = repos.users.get_by_id(row["user_id"])
        if user is None:
            raise IdentityError("user nahi mila")
        conn.commit()
        return _session_for_user(user.id)

    user = None
    if ident.email and ident.email_verified:
        user = repos.users.get_by_email(ident.email)
        if user:
            conn.execute(
                "INSERT INTO auth_identities"
                " (id, user_id, provider, provider_sub, email_verified)"
                " VALUES (?, ?, 'google', ?, 1)",
                (f"aid_{secrets.token_hex(8)}", user.id, ident.sub),
            )
            conn.commit()
            return _session_for_user(user.id)
    elif ident.email and not ident.email_verified:
        existing = repos.users.get_by_email(ident.email)
        if existing:
            raise IdentityError(
                "ye email pehle se registered hai — email OTP se login karo"
            )

    email = ident.email if ident.email_verified else None
    try:
        user = repos.users.create(UserRecord(
            id="", name=ident.name or "", email=email,
        ))
    except Exception as e:  # noqa: BLE001 — UNIQUE email
        raise IdentityError(
            "ye email pehle se registered hai — email OTP se login karo"
        ) from e
    conn.execute(
        "INSERT INTO auth_identities"
        " (id, user_id, provider, provider_sub, email_verified)"
        " VALUES (?, ?, 'google', ?, ?)",
        (f"aid_{secrets.token_hex(8)}", user.id, ident.sub,
         1 if ident.email_verified else 0),
    )
    conn.commit()
    return _session_for_user(user.id)


def logout(raw: str | None) -> None:
    logout_request(cookie=raw, authorization=None)


def logout_request(
    cookie: str | None = None, authorization: str | None = None
) -> None:
    sess = resolve_session(cookie, authorization)
    if not sess:
        return
    repos, conn = _repos()
    repos.sessions.revoke(sess.id)
    conn.commit()


def select_business(raw: str | None, business_id: str, branch_id: str | None) -> dict:
    sess = session_from_token(raw)
    if not sess:
        raise IdentityError("pehle login karo")
    repos, conn = _repos()
    role = repos.memberships.role_of(sess.user_id, business_id)
    if not role:
        raise IdentityError("is business ki ijazat nahi")
    br = None
    if branch_id:
        branches = {b.id: b for b in repos.branches.list_for_business(business_id)}
        br = branches.get(branch_id)
        if not br:
            raise IdentityError("branch nahi mili")
    else:
        br = repos.branches.get_default(business_id)
    repos.sessions.set_active(sess.id, business_id, br.id if br else None)
    conn.commit()
    sess = session_from_token(raw)
    return _me_payload(sess.user_id, sess)


def add_branch(raw: str | None, name: str) -> dict:
    """Another branch, inside the plan's included cap."""
    sess = session_from_token(raw)
    if not sess or not sess.active_business_id:
        raise IdentityError("pehle dukaan kholo")
    label = (name or "").strip()
    if len(label) < 2:
        raise IdentityError("branch ka naam likho")
    repos, conn = _repos()
    role = repos.memberships.role_of(sess.user_id, sess.active_business_id)
    if role not in ("OWNER", "ADMIN"):
        raise IdentityError("branch OWNER/ADMIN banata hai")
    biz = repos.businesses.get(sess.active_business_id)
    if not biz:
        raise IdentityError("dukaan nahi mili")
    from app import plans as plan_mod
    existing = repos.branches.list_for_business(biz.id)
    try:
        plan_mod.assert_under(biz.slug, "branches", len(existing))
    except plan_mod.PlanError as e:
        raise IdentityError(str(e)) from None
    repos.branches.create(BranchRecord(
        id="", business_id=biz.id, name=label[:80], is_default=False,
    ))
    conn.commit()
    return _me_payload(sess.user_id, session_from_token(raw))


def create_business(raw: str | None, legal_name: str, trade_type: str = "") -> dict:
    sess = session_from_token(raw)
    if not sess:
        raise IdentityError("pehle login karo")
    name = (legal_name or "").strip()
    if len(name) < 2:
        raise IdentityError("karobar ka naam likho")
    repos, conn = _repos()
    slug = accounts._unique_slug(conn, name)
    _ensure_book(slug, name, conn)
    biz = repos.businesses.create(BusinessRecord(
        id="", slug=slug, legal_name=name, owner_user_id=sess.user_id,
        trade_type=trade_type or "",
    ))
    repos.memberships.add(MembershipRecord(
        user_id=sess.user_id, business_id=biz.id, role="OWNER",
    ))
    branch = repos.branches.create(BranchRecord(
        id="", business_id=biz.id, name="Main", is_default=True,
    ))
    # mirror membership for legacy invite/RBAC until fully migrated
    user = repos.users.get_by_id(sess.user_id)
    if user and user.phone:
        conn.execute(
            "INSERT OR IGNORE INTO shop_users (phone, slug, role) VALUES (?, ?, 'OWNER')",
            (user.phone, slug),
        )
    repos.sessions.set_active(sess.id, biz.id, branch.id)
    conn.commit()
    return _me_payload(sess.user_id, session_from_token(raw))


def _slugify(name: str) -> str:
    return accounts._ascii_slug(name)


def _ensure_book(slug: str, legal_name: str, conn) -> str:
    from pathlib import Path
    from app import db as dbmod
    from app.db_engine import uses_postgres

    shops_dir = Path(settings.shops_dir)
    shops_dir.mkdir(parents=True, exist_ok=True)
    db_path = str(shops_dir / f"{slug}.db")
    conn.execute(
        "INSERT OR IGNORE INTO shops (slug, legal_name, db_path) VALUES (?, ?, ?)",
        (slug, legal_name, db_path),
    )
    conn.execute(
        "INSERT OR IGNORE INTO subscriptions (slug) VALUES (?)", (slug,),
    )
    need_open = uses_postgres() or (
        not Path(db_path).exists() or Path(db_path).stat().st_size == 0
    )
    if need_open:
        tok = dbmod.set_book(db_path)
        try:
            book = dbmod.get_conn()
            book.execute(
                "UPDATE shop SET legal_name = ?, slug = ? WHERE id = 1",
                (legal_name, slug),
            )
            book.commit()
        finally:
            dbmod.reset_book(tok)
    return db_path


def active_book_path(raw: str | None) -> str | None:
    """Resolve SQLite book for middleware from session + active business."""
    return active_book_path_for_session(session_from_token(raw))


def active_book_path_for_session(sess) -> str | None:
    if not sess or not sess.active_business_id:
        return None
    repos, _ = _repos()
    biz = repos.businesses.get(sess.active_business_id)
    if not biz:
        return None
    return accounts.book_path(biz.slug)
