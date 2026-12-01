"""Business types API for onboarding grid."""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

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


def test_business_types_requires_auth(client):
    r = client.get("/api/business-types")
    assert r.status_code == 401


def test_business_types_after_otp(client):
    phone = "9810099887"
    r = client.post("/api/auth/otp/request", json={"phone": phone})
    assert r.status_code == 200
    code = r.json().get("debug_code") or "123456"
    r = client.post("/api/auth/otp/verify", json={"phone": phone, "code": code})
    assert r.status_code == 200

    r = client.get("/api/business-types")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert any(x.get("id") == "kirana" for x in data)
    assert any("label_hi" in x for x in data)
