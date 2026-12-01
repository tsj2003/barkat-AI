"""RBAC: VIEWER cannot HAAN. Extra user shares the book, not a second tenant."""
from __future__ import annotations

from app import accounts
from conftest import make_client


def test_viewer_cannot_stamp():
    owner = accounts.signup(
        "9755500111", "2468", "RBAC Dukaan",
        profile={"upi_id": "rbac@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500112", "1357", "VIEWER")
    co = make_client(owner["token"])
    co.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 100})
    d = co.post("/api/hear", json={"text": "walkin ko 1 bag 100 cash"}).json()
    viewer = accounts.login("9755500112", "1357")
    assert viewer["role"] == "VIEWER"
    cv = make_client(viewer["token"])
    r = cv.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert r.status_code == 403
    ok = co.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert ok.status_code == 200
    assert ok.json()["number"]


def test_health_ready_public():
    c = make_client()
    assert c.get("/health").json()["ok"] is True
    assert c.get("/ready").json()["ok"] is True
    assert c.get("/api/ping").json()["ok"] is True


def test_me_has_role_and_plan():
    tok = accounts.signup(
        "9755500113", "2468", "Plan Dukaan",
        profile={"upi_id": "plan@upi"},
    )["token"]
    me = make_client(tok).get("/api/me").json()
    assert me["role"] == "OWNER"
    assert me["plan"]["plan"] == "shop"
    assert "einvoice" in me["plan"]["features"]
    assert "eway" in me["plan"]["features"]
    assert "khata" in me["plan"]["features"]
    assert "basic_billing" in me["plan"]["features"]
    assert "recurring" not in me["plan"]["features"]
    assert "loyalty" not in me["plan"]["features"]


def test_viewer_cannot_stock_parse_or_dibiya_close():
    owner = accounts.signup(
        "9755500221", "2468", "RBAC2 Dukaan",
        profile={"upi_id": "rbac2@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500222", "1357", "VIEWER")
    viewer = accounts.login("9755500222", "1357")
    cv = make_client(viewer["token"])
    r = cv.post("/api/stock/parse", json={"text": "10 bag stock me daalo"})
    assert r.status_code == 403
    r2 = cv.post("/api/dibiya/close", json={"counted_rupees": 0})
    assert r2.status_code == 403
    co = make_client(owner["token"])
    ok = co.post("/api/stock/parse", json={"text": "10 bag stock me daalo"})
    assert ok.status_code == 200
    close = co.post("/api/dibiya/close", json={"counted_rupees": 0})
    assert close.status_code == 200


def test_sales_cannot_stock_parse():
    owner = accounts.signup(
        "9755500331", "2468", "RBAC3 Dukaan",
        profile={"upi_id": "rbac3@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500332", "1357", "SALES")
    sales = accounts.login("9755500332", "1357")
    cs = make_client(sales["token"])
    r = cs.post("/api/stock/parse", json={"text": "10 bag stock me daalo"})
    assert r.status_code == 403


def test_viewer_cannot_void_sales_can_nahi():
    """NAHI = open-draft void via invoice.edit. SALES needs it; VIEWER nahi."""
    owner = accounts.signup(
        "9755500333", "2468", "RBAC4 Dukaan",
        profile={"upi_id": "rbac4@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500334", "1357", "SALES")
    accounts.invite(owner["phone"], slug, "9755500335", "1357", "VIEWER")
    co = make_client(owner["token"])
    co.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 100})
    d = co.post("/api/hear", json={"text": "walkin ko 1 bag 100 cash"}).json()
    viewer = make_client(accounts.login("9755500335", "1357")["token"])
    assert viewer.post(f"/api/drafts/{d['draft_id']}/void").status_code == 403
    sales = make_client(accounts.login("9755500334", "1357")["token"])
    ok = sales.post(f"/api/drafts/{d['draft_id']}/void")
    assert ok.status_code == 200, ok.text
    assert ok.json()["ok"] is True
