"""Google OAuth + JWT — no live Google calls."""
from __future__ import annotations

import os
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("OTP_PROVIDER", "dev")
os.environ.setdefault("OTP_DEV_CODE", "123456")
os.environ.setdefault("OTP_EXPOSE_DEV_CODE", "true")

from app.providers.google import GoogleAuthError, GoogleIdentity


class _FakeGoogle:
    def __init__(self, *, oauth=True, ident=None, fail_verify=False, fail_exchange=False):
        self._oauth = oauth
        self._ident = ident or GoogleIdentity(
            sub="google-sub-1",
            email="owner@example.com",
            email_verified=True,
            name="Owner",
        )
        self._fail_verify = fail_verify
        self._fail_exchange = fail_exchange

    def configured(self) -> bool:
        return True

    def oauth_configured(self) -> bool:
        return self._oauth

    def verify_id_token(self, id_token: str) -> GoogleIdentity:
        if self._fail_verify or id_token in ("", "garbage", "invalid"):
            raise GoogleAuthError("Google token galat ya expire ho gaya")
        return self._ident

    def authorization_url(self, **kwargs) -> str:
        from urllib.parse import urlencode
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            {
                "client_id": "test-client",
                "state": kwargs["state"],
                "redirect_uri": kwargs["redirect_uri"],
                "code_challenge": kwargs["code_challenge"],
            }
        )

    def exchange_authorization_code(self, code, redirect_uri, code_verifier):
        if self._fail_exchange or code == "bad-code":
            raise GoogleAuthError("Google authorization code galat ya expire")
        return self._ident


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("OTP_PROVIDER", "dev")
    monkeypatch.setenv("OTP_DEV_CODE", "123456")
    monkeypatch.setenv("OTP_EXPOSE_DEV_CODE", "true")
    monkeypatch.setenv("AUTH_SECRET", "unit-test-auth-secret")
    monkeypatch.setenv("ACCOUNTS_DB_PATH", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("SHOPS_DIR", str(tmp_path / "shops"))
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "legacy.db"))

    from app import accounts, settings
    from app.settings import Settings
    import app.settings as settings_mod
    import app.identity as identity_mod
    import app.auth_routes as auth_mod
    import app.repositories.sqlite_identity as sqlite_id

    new = Settings(
        accounts_db_path=str(tmp_path / "accounts.db"),
        shops_dir=str(tmp_path / "shops"),
        database_path=str(tmp_path / "legacy.db"),
        app_env="development",
        otp_provider="dev",
        otp_dev_code="123456",
        otp_expose_dev_code=True,
        auth_secret="unit-test-auth-secret",
        google_client_id="test-google-client-id.apps.googleusercontent.com",
        google_client_secret="test-google-client-secret",
        google_redirect_uri="http://127.0.0.1:8787/api/auth/google/callback",
        jwt_access_ttl_seconds=900,
    )
    settings_mod.settings = new
    identity_mod.settings = new
    auth_mod.settings = new
    accounts.reset()
    sqlite_id.accounts_connection()

    from app.main import app
    with TestClient(app) as c:
        yield c


def _patch_google(monkeypatch, fake: _FakeGoogle):
    import app.identity as identity_mod
    import app.providers.google as google_mod
    monkeypatch.setattr(identity_mod, "get_google_provider", lambda: fake)
    monkeypatch.setattr(google_mod, "get_google_provider", lambda: fake)


def test_unauthenticated_api_is_401(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401
    r = client.get("/api/dashboard")
    assert r.status_code == 401


def test_otp_still_issues_cookie_and_jwt(client):
    phone = "9810012345"
    r = client.post("/api/auth/otp/request", json={"phone": phone})
    assert r.status_code == 200
    code = r.json().get("debug_code") or "123456"
    r = client.post("/api/auth/otp/verify", json={"phone": phone, "code": code})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["phone"] == phone
    assert client.cookies.get("bol_session")
    token = body["access_token"]
    assert token.count(".") == 2
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == 900

    fresh = TestClient(client.app)
    denied = fresh.get("/api/auth/me")
    assert denied.status_code == 401
    ok = fresh.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200
    assert ok.json()["user"]["phone"] == phone


def test_invalid_jwt_rejected(client):
    r = client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.e30.tampered"},
    )
    assert r.status_code == 401


def test_invalid_google_id_token_rejected(client, monkeypatch):
    _patch_google(monkeypatch, _FakeGoogle(fail_verify=True))
    r = client.post("/api/auth/google", json={"id_token": "garbage"})
    assert r.status_code == 401
    assert "Google" in (r.json().get("detail") or "")
    assert not client.cookies.get("bol_session")


def test_valid_mocked_google_issues_jwt(client, monkeypatch):
    _patch_google(monkeypatch, _FakeGoogle())
    r = client.post("/api/auth/google", json={"id_token": "valid-google-id-token"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["email"] == "owner@example.com"
    assert body["needs_onboarding"] is True
    assert client.cookies.get("bol_session")
    assert body["access_token"].count(".") == 2

    token = body["access_token"]
    fresh = TestClient(client.app)
    me = fresh.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "owner@example.com"


def test_google_start_without_secret_fails_clearly(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    from app import accounts
    from app.settings import Settings
    import app.settings as settings_mod
    import app.identity as identity_mod
    import app.auth_routes as auth_mod
    import app.repositories.sqlite_identity as sqlite_id

    new = Settings(
        accounts_db_path=str(tmp_path / "accounts.db"),
        shops_dir=str(tmp_path / "shops"),
        database_path=str(tmp_path / "legacy.db"),
        app_env="development",
        auth_secret="unit-test-auth-secret",
        google_client_id="",
        google_client_secret="",
        _env_file=None,
    )
    new.google_client_id = ""
    new.google_client_secret = ""
    settings_mod.settings = new
    identity_mod.settings = new
    auth_mod.settings = new
    accounts.reset()
    sqlite_id.accounts_connection()
    from app.main import app
    with TestClient(app) as c:
        r = c.get("/api/auth/providers")
        assert r.status_code == 200
        assert r.json()["google"] is False
        start = c.get("/api/auth/google/start", follow_redirects=False)
        assert start.status_code == 302
        loc = start.headers["location"]
        assert "auth_error=" in loc
        assert "GOOGLE_CLIENT" in loc or "configure" in loc


def test_google_oauth_start_and_callback(client, monkeypatch):
    fake = _FakeGoogle()
    _patch_google(monkeypatch, fake)
    bad = client.get(
        "/api/auth/google/callback",
        params={"code": "ok-code", "state": "wrong-state"},
        follow_redirects=False,
    )
    assert bad.status_code == 302
    assert "auth_error=" in bad.headers["location"]

    start = client.get("/api/auth/google/start", follow_redirects=False)
    assert start.status_code == 302
    loc = start.headers["location"]
    assert loc.startswith("https://accounts.google.com/")
    state = parse_qs(urlparse(loc).query)["state"][0]

    ok = client.get(
        "/api/auth/google/callback",
        params={"code": "ok-code", "state": state},
        follow_redirects=False,
    )
    assert ok.status_code == 302
    assert "auth_error=" not in ok.headers.get("location", "")
    assert client.cookies.get("bol_session")

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "owner@example.com"


def test_logout_revokes_refresh_session(client, monkeypatch):
    _patch_google(monkeypatch, _FakeGoogle())
    r = client.post("/api/auth/google", json={"id_token": "valid-google-id-token"})
    token = r.json()["access_token"]
    assert client.post("/api/auth/logout", json={}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    fresh = TestClient(client.app)
    assert fresh.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    ).status_code == 401


def test_refresh_issues_new_access_jwt(client):
    phone = "9810099999"
    client.post("/api/auth/otp/request", json={"phone": phone})
    client.post("/api/auth/otp/verify", json={"phone": phone, "code": "123456"})
    r = client.post("/api/auth/refresh", json={})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"].count(".") == 2
    assert body["token_type"] == "Bearer"
