"""Dashboard aggregates — real instruments only, tenant scoped."""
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


def _signup(client: TestClient, phone: str, legal_name: str) -> dict:
    r = client.post("/api/auth/otp/request", json={"phone": phone})
    assert r.status_code == 200, r.text
    code = r.json().get("debug_code") or "123456"
    r = client.post("/api/auth/otp/verify", json={"phone": phone, "code": code})
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/businesses",
        json={"legal_name": legal_name, "trade_type": "electronics"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_dashboard_zeros_and_seven_day_series(client):
    me = _signup(client, "9810011111", "Sharma Electronics")
    assert me["businesses"][0]["legal_name"] == "Sharma Electronics"

    r = client.get("/api/dashboard")
    assert r.status_code == 200, r.text
    dash = r.json()
    assert dash["business_name"] == "Sharma Electronics"
    assert dash["sales_today_paise"] == 0
    assert dash["bills_today"] == 0
    assert dash["collected_today_paise"] == 0
    assert dash["pending_paise"] == 0
    assert dash["customer_count"] == 0
    assert dash["sku_count"] == 0
    assert dash["low_stock_count"] == 0
    series = dash["sales_series"]
    assert len(series) == 7
    assert all(b["amount_paise"] == 0 for b in series)
    assert all(b["bill_count"] == 0 for b in series)
    assert dash["recent_bills"] == []
    assert dash["low_stock"] == []

    r = client.get("/api/dashboard/sales-trend?period=7d")
    assert r.status_code == 200, r.text
    trend = r.json()
    assert trend["period"] == "7d"
    assert len(trend["series"]) == 7
    assert all(b["amount_paise"] == 0 for b in trend["series"])

    bad = client.get("/api/dashboard/sales-trend?period=30d")
    assert bad.status_code == 400


def test_dashboard_reflects_stamp_not_reference_numbers(client):
    _signup(client, "9810012222", "Gupta Traders")
    client.post("/api/skus", json={"name": "LED Bulb", "unit": "pcs", "last_rate": 250})
    client.post("/api/parties", json={"name": "Ram Electronics", "place": "Delhi"})
    d = client.post(
        "/api/hear", json={"text": "ram electronics ko 2 led bulb 250 cash"}
    ).json()
    assert d.get("draft_id")
    stamped = client.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert stamped.status_code == 200, stamped.text
    body = stamped.json()
    total = body["grand_total_paise"]
    assert total > 0
    # Design mock used ₹24,580 — production must use this stamp, not that figure.
    assert total != 2458000
    assert body.get("stock_moved") is True
    assert body.get("khata") is None          # cash walk-in does not open khata
    assert body.get("party_id")

    dash = client.get("/api/dashboard").json()
    assert dash["sales_today_paise"] == total
    assert dash["bills_today"] == 1
    assert dash["recent_bills"]
    assert dash["recent_bills"][0]["total_paise"] == total
    assert any(b["amount_paise"] == total for b in dash["sales_series"])


def test_dashboard_tenant_isolation(client):
    _signup(client, "9810013333", "Alpha Shop")
    client.post("/api/skus", json={"name": "Switch", "unit": "pcs", "last_rate": 40})
    client.post("/api/parties", json={"name": "Ramesh", "place": "Delhi"})
    d = client.post("/api/hear", json={"text": "ramesh ko 1 switch 40 cash"}).json()
    s = client.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert s.status_code == 200, s.text
    alpha_total = s.json()["grand_total_paise"]
    alpha_dash = client.get("/api/dashboard").json()
    assert alpha_dash["sales_today_paise"] == alpha_total

    client.post("/api/auth/logout", json={})
    _signup(client, "9810014444", "Beta Shop")
    beta = client.get("/api/dashboard").json()
    assert beta["business_name"] == "Beta Shop"
    assert beta["sales_today_paise"] == 0
    assert beta["bills_today"] == 0
    assert beta["recent_bills"] == []


def test_dashboard_low_stock_list_matches_zero_qty_fallback(client):
    """Count and list must agree when reorder_qty was never set."""
    _signup(client, "9810015555", "Kirana Store")
    created = client.post(
        "/api/skus", json={"name": "Atta", "unit": "kg", "last_rate": 50}
    )
    assert created.status_code == 200, created.text
    dash = client.get("/api/dashboard").json()
    assert dash["sku_count"] == 1
    assert dash["low_stock_count"] == 1
    assert len(dash["low_stock"]) == 1
    assert dash["low_stock"][0]["current_quantity"] == 0
    assert "Atta" in (dash["low_stock"][0]["name"] or "")
