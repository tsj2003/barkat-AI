"""HS256 access JWTs for greenfield identity.

Session cookie remains the long-lived login (revocable in device_sessions).
Access JWTs are short-lived and may be sent as Authorization: Bearer.
Never put secrets, PINs, or provider tokens in the payload.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

ACCESS_TYP = "access"
ISSUER = "barkat"


def _cfg():
    from app import settings as settings_pkg
    return settings_pkg.settings


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def jwt_secret_bytes() -> bytes:
    """AUTH_SECRET from env; else the existing accounts HMAC secret."""
    raw = (_cfg().auth_secret or _cfg().jwt_secret or "").strip()
    if raw:
        return raw.encode("utf-8")
    from app import accounts
    return accounts._secret()


def access_ttl_seconds() -> int:
    ttl = int(_cfg().jwt_access_ttl_seconds or 900)
    return max(60, min(ttl, 24 * 3600))


def sign_access_jwt(*, user_id: str, session_id: str) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "sid": session_id,
        "typ": ACCESS_TYP,
        "iat": now,
        "exp": now + access_ttl_seconds(),
        "iss": ISSUER,
    }
    header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    signing = f"{header_b64}.{payload_b64}"
    sig = hmac.new(jwt_secret_bytes(), signing.encode("ascii"), hashlib.sha256).digest()
    return f"{signing}.{_b64url(sig)}"


def verify_access_jwt(token: str | None) -> dict | None:
    """Return claims when signature, expiry, and typ hold; else None."""
    if not token or token.count(".") != 2:
        return None
    header_b64, payload_b64, sig_b64 = token.split(".")
    signing = f"{header_b64}.{payload_b64}"
    try:
        sig = _b64url_decode(sig_b64)
    except Exception:  # noqa: BLE001
        return None
    expect = hmac.new(
        jwt_secret_bytes(), signing.encode("ascii"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(sig, expect):
        return None
    try:
        header = json.loads(_b64url_decode(header_b64))
        claims = json.loads(_b64url_decode(payload_b64))
    except Exception:  # noqa: BLE001
        return None
    if header.get("alg") != "HS256":
        return None
    if claims.get("typ") != ACCESS_TYP:
        return None
    if claims.get("iss") != ISSUER:
        return None
    if int(claims.get("exp") or 0) < int(time.time()):
        return None
    if not claims.get("sub") or not claims.get("sid"):
        return None
    return claims


def looks_like_jwt(token: str | None) -> bool:
    return bool(token) and token.count(".") == 2
