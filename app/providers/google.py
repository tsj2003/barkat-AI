"""Google Identity — server-side verification only.

Supports:
1. GIS / ID token (verify_oauth2_token against GOOGLE_CLIENT_ID)
2. OAuth 2.0 authorization-code + PKCE (client secret stays on the server)

Never trust an unverified frontend "google user".
"""
from __future__ import annotations

import abc
import base64
import hashlib
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

def _cfg():
    from app import settings as settings_pkg
    return settings_pkg.settings

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_SCOPES = "openid email profile"


@dataclass
class GoogleIdentity:
    sub: str
    email: str | None
    email_verified: bool
    name: str = ""


class GoogleAuthError(Exception):
    """Invalid Google token or OAuth exchange — callers map to 401."""


class GoogleAuthProvider(abc.ABC):
    @abc.abstractmethod
    def configured(self) -> bool: ...

    @abc.abstractmethod
    def oauth_configured(self) -> bool: ...

    @abc.abstractmethod
    def verify_id_token(self, id_token: str) -> GoogleIdentity: ...

    @abc.abstractmethod
    def exchange_authorization_code(
        self, code: str, redirect_uri: str, code_verifier: str
    ) -> GoogleIdentity: ...


class UnconfiguredGoogleProvider(GoogleAuthProvider):
    def configured(self) -> bool:
        return False

    def oauth_configured(self) -> bool:
        return False

    def verify_id_token(self, id_token: str) -> GoogleIdentity:
        raise RuntimeError(
            "Google Sign-In configure nahi hai — GOOGLE_CLIENT_ID set karo"
        )

    def exchange_authorization_code(
        self, code: str, redirect_uri: str, code_verifier: str
    ) -> GoogleIdentity:
        raise RuntimeError(
            "Google Sign-In configure nahi hai — "
            "GOOGLE_CLIENT_ID aur GOOGLE_CLIENT_SECRET set karo"
        )


def pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, code_challenge) S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


class GoogleGISProvider(GoogleAuthProvider):
    """Verifies ID tokens; exchanges auth codes when client secret is set."""

    def configured(self) -> bool:
        return bool((_cfg().google_client_id or "").strip())

    def oauth_configured(self) -> bool:
        return self.configured() and bool(
            (_cfg().google_client_secret or "").strip()
        )

    def verify_id_token(self, id_token: str) -> GoogleIdentity:
        if not self.configured():
            raise RuntimeError("GOOGLE_CLIENT_ID missing")
        token = (id_token or "").strip()
        if not token:
            raise GoogleAuthError("Google token khali hai")
        try:
            from google.oauth2 import id_token as google_id_token
            from google.auth.transport import requests as google_requests
        except ImportError as e:
            raise RuntimeError(
                "google-auth package install karo (requirements)"
            ) from e
        try:
            info = google_id_token.verify_oauth2_token(
                token,
                google_requests.Request(),
                _cfg().google_client_id,
            )
        except Exception as e:  # noqa: BLE001 — google-auth raises many types
            raise GoogleAuthError("Google token galat ya expire ho gaya") from e
        if info.get("iss") not in (
            "accounts.google.com",
            "https://accounts.google.com",
        ):
            raise GoogleAuthError("Google token issuer galat hai")
        sub = str(info.get("sub") or "")
        if not sub:
            raise GoogleAuthError("Google token me sub nahi hai")
        return GoogleIdentity(
            sub=sub,
            email=(info.get("email") or None),
            email_verified=bool(info.get("email_verified")),
            name=str(info.get("name") or ""),
        )

    def authorization_url(
        self,
        *,
        redirect_uri: str,
        state: str,
        nonce: str,
        code_challenge: str,
    ) -> str:
        if not self.oauth_configured():
            raise RuntimeError(
                "Google Sign-In configure nahi hai — "
                "GOOGLE_CLIENT_ID aur GOOGLE_CLIENT_SECRET set karo"
            )
        params = {
            "client_id": _cfg().google_client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": GOOGLE_SCOPES,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "access_type": "online",
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    def exchange_authorization_code(
        self, code: str, redirect_uri: str, code_verifier: str
    ) -> GoogleIdentity:
        if not self.oauth_configured():
            raise RuntimeError(
                "Google Sign-In configure nahi hai — "
                "GOOGLE_CLIENT_ID aur GOOGLE_CLIENT_SECRET set karo"
            )
        code = (code or "").strip()
        if not code:
            raise GoogleAuthError("Google authorization code khali hai")
        try:
            response = httpx.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": _cfg().google_client_id,
                    "client_secret": _cfg().google_client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                },
                headers={"Accept": "application/json"},
                timeout=20.0,
            )
        except httpx.HTTPError as e:
            raise GoogleAuthError("Google token exchange fail ho gaya") from e
        try:
            body = response.json()
        except Exception as e:  # noqa: BLE001
            raise GoogleAuthError("Google token response padh nahi paye") from e
        if response.status_code >= 400:
            raise GoogleAuthError("Google authorization code galat ya expire")
        id_token = body.get("id_token")
        if not id_token:
            raise GoogleAuthError("Google ne id_token nahi diya")
        return self.verify_id_token(str(id_token))


def get_google_provider() -> GoogleAuthProvider:
    if (_cfg().google_client_id or "").strip():
        return GoogleGISProvider()
    return UnconfiguredGoogleProvider()
