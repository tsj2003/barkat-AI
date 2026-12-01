"""Greenfield OTP identity — User → Business → Branch."""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# Force development OTP before app import side effects
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("OTP_PROVIDER", "dev")
os.environ.setdefault("OTP_DEV_CODE", "123456")
os.environ.setdefault("OTP_EXPOSE_DEV_CODE", "true")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("OTP_PROVIDER", "dev")
    monkeypatch.setenv("OTP_DEV_CODE", "123456")
    monkeypatch.setenv("OTP_EXPOSE_DEV_CODE", "true")
    monkeypatch.setenv("ACCOUNTS_DB_PATH", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("SHOPS_DIR", str(tmp_path / "shops"))
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "legacy.db"))

    from app import accounts, settings
    from app.settings import Settings

    settings.settings = Settings()  # type: ignore[attr-defined]
    # re-bind module-level settings used by identity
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
    )
    settings_mod.settings = new
    identity_mod.settings = new
    auth_mod.settings = new
    accounts.reset()
    sqlite_id.accounts_connection()

    from app.main import app
    with TestClient(app) as c:
        yield c


def test_brand_public(client):
    r = client.get("/api/brand")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "BARKAT"
    assert body["nameHindi"] == "बरकत"
    assert body["shortName"] == "Barkat"
    assert "taglineHindi" in body


def test_otp_login_and_create_business(client):
    phone = "9810012345"
    r = client.post("/api/auth/otp/request", json={"phone": phone})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    code = body.get("debug_code") or "123456"

    r = client.post("/api/auth/otp/verify", json={"phone": phone, "code": code})
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["needs_onboarding"] is True
    assert me["user"]["phone"] == phone
    assert client.cookies.get("bol_session")

    r = client.post(
        "/api/businesses",
        json={"legal_name": "Sharma Electronics", "trade_type": "electronics"},
    )
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["needs_onboarding"] is False
    assert len(me["businesses"]) == 1
    assert me["businesses"][0]["legal_name"] == "Sharma Electronics"
    assert me["businesses"][0]["branches"]
    assert me["active_business_id"]

    r = client.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json()["active_business_id"]

    r = client.get("/api/dashboard")
    assert r.status_code == 200
    dash = r.json()
    assert dash["business_name"] == "Sharma Electronics"
    assert dash["sales_today_paise"] == 0

    r = client.post("/api/auth/logout", json={})
    assert r.status_code == 200
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_email_otp_login(client):
    email = "owner@example.com"
    r = client.post("/api/auth/email/request", json={"email": email})
    assert r.status_code == 200, r.text
    code = r.json().get("debug_code") or "123456"
    r = client.post("/api/auth/email/verify", json={"email": email, "code": code})
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["user"]["email"] == email
    assert me["needs_onboarding"] is True


def test_auth_providers_status(client):
    r = client.get("/api/auth/providers")
    assert r.status_code == 200
    body = r.json()
    assert body["phone"] in ("dev", "firebase", "none")
    assert body["email"] in ("dev", "smtp", "none")
    assert "google" in body
    assert body["google"] in (True, False)


def test_dev_cors_allows_vite_origin(client):
    r = client.get(
        "/api/auth/providers",
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"
    assert r.headers.get("access-control-allow-credentials") == "true"
