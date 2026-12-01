"""Reports from instruments — tenant scoped, quotations excluded."""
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


def test_reports_sales_match_stamp_not_quotation(client):
    _signup(client, "9810021111", "Report Shop")
    client.post("/api/skus", json={"name": "LED Bulb", "unit": "pcs", "last_rate": 250})
    client.post("/api/parties", json={"name": "Ram Electronics"})
    q = client.post("/api/quotations", json={
        "party_name": "Ram Electronics",
        "lines": [{"name": "LED Bulb", "qty": 5, "rate": 250, "gst_rate": 18}],
    })
    assert q.status_code == 200, q.text
    empty = client.get("/api/reports?kind=sales").json()
    assert empty["includes_quotations"] is False
    assert empty["totals"]["bill_count"] == 0
    assert empty["totals"]["grand_total_paise"] == 0

    d = client.post(
        "/api/hear", json={"text": "ram electronics ko 2 led bulb 250 cash"}
    ).json()
    stamped = client.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert stamped.status_code == 200, stamped.text
    total = stamped.json()["grand_total_paise"]
    sales = client.get("/api/reports?kind=sales").json()
    assert sales["totals"]["bill_count"] == 1
    assert sales["totals"]["grand_total_paise"] == total
    assert sales["rows"][0]["grand_total_paise"] == total
    gst = client.get("/api/reports?kind=gst").json()
    assert gst["totals"]["grand_total_paise"] == total
    stock = client.get("/api/reports?kind=stock").json()
    assert stock["totals"]["sku_count"] >= 1
    out = client.get("/api/reports?kind=outstanding").json()
    assert "lena_paise" in out["totals"]
    csv = client.get("/api/reports.csv?kind=sales")
    assert csv.status_code == 200
    body = csv.content.decode()
    assert "paise" not in body.lower()
    assert "grand_total" in body
    rupees = f"{total // 100}.{abs(total) % 100:02d}"
    assert rupees in body


def test_shop_csv_converts_paise_to_rupees_not_labels():
    from app.reports import to_csv

    body = to_csv({
        "kind": "sales",
        "rows": [{
            "instrument_id": 9,
            "number": "INV-1",
            "taxable_paise": 307516388,
            "cgst_paise": 0,
            "sgst_paise": 0,
            "igst_paise": 0,
            "grand_total_paise": 307516388,
        }],
    })
    assert "paise" not in body.lower()
    assert "instrument_id" not in body
    assert "grand_total" in body
    assert "3075163.88" in body
    assert "307516388" not in body
    stock = to_csv({
        "kind": "stock",
        "rows": [{"sku_id": "s1", "name": "LED", "qty": 2, "value_paise": 25000}],
    })
    assert "value" in stock
    assert "paise" not in stock.lower()
    assert "250.00" in stock
    out = to_csv({
        "kind": "outstanding",
        "rows": [{"party_id": "p", "name": "Ram", "balance_paise": -15050}],
    })
    assert "balance" in out
    assert "-150.50" in out


def test_reports_tenant_isolation(client):
    _signup(client, "9810022222", "Alpha Reports")
    client.post("/api/skus", json={"name": "Switch", "unit": "pcs", "last_rate": 40})
    client.post("/api/parties", json={"name": "Ramesh"})
    d = client.post("/api/hear", json={"text": "ramesh ko 1 switch 40 cash"}).json()
    s = client.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert s.status_code == 200, s.text
    alpha_total = s.json()["grand_total_paise"]
    alpha = client.get("/api/reports?kind=sales").json()
    assert alpha["totals"]["grand_total_paise"] == alpha_total

    client.post("/api/auth/logout", json={})
    _signup(client, "9810023333", "Beta Reports")
    beta = client.get("/api/reports?kind=sales").json()
    assert beta["totals"]["grand_total_paise"] == 0
    assert beta["totals"]["bill_count"] == 0
    assert beta["rows"] == []
