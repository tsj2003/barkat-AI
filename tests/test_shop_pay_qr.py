"""Logo + payment: personal UPI ID *or* business QR photo. Dono open."""
from __future__ import annotations

from pathlib import Path

from app import accounts
from conftest import make_client

# 1×1 PNG — valid file, not a real QR; HAAN still needs a path that exists.
_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_signup_upi_or_qr_flag():
    """UPI / QR optional — signup without either is allowed."""
    c = make_client()
    none = c.post("/api/signup", json={
        "phone": "9811100099", "pin": "1234", "shop_name": "No Pay Dukaan"})
    assert none.status_code == 200 and none.json().get("token")
    ok = c.post("/api/signup", json={
        "phone": "9811100088", "pin": "1234", "shop_name": "QR Dukaan",
        "has_upi_qr": True})
    assert ok.status_code == 200 and ok.json().get("token")


def test_logo_upload_does_not_wipe_upi():
    tok = accounts.signup(
        "9811100088", "1234", "Logo Shop",
        profile={"upi_id": "logo@upi"})["token"]
    c = make_client(tok)
    before = c.get("/api/shop").json()
    assert before["upi_id"] == "logo@upi"
    r = c.post("/api/shop/logo", content=_PNG,
               headers={"Content-Type": "image/png"})
    assert r.status_code == 200
    after = c.get("/api/shop").json()
    assert after["upi_id"] == "logo@upi"
    assert after["logo_path"]
    assert Path(after["logo_path"]).exists()
    # Shop-room save must keep the logo path
    after["city"] = "Damoh"
    put = c.put("/api/shop", json=after)
    assert put.status_code == 200
    again = c.get("/api/shop").json()
    assert again["city"] == "Damoh"
    assert again["logo_path"] == after["logo_path"]
    assert again["upi_id"] == "logo@upi"


def test_business_qr_photo_lets_haan_without_vpa():
    tok = accounts.signup(
        "9811100077", "1234", "Biz QR Shop",
        profile={"has_upi_qr": True})["token"]
    c = make_client(tok)
    r = c.post("/api/shop/upi-qr", content=_PNG,
               headers={"Content-Type": "image/png"})
    assert r.status_code == 200
    row = c.get("/api/shop").json()
    assert not (row.get("upi_id") or "").strip()
    assert row.get("upi_qr_path") and Path(row["upi_qr_path"]).exists()
    c.post("/api/skus", json={"name": "Chawal", "unit": "bag", "last_rate": 100})
    d = c.post("/api/hear",
               json={"text": "ramesh ko 1 chawal 100 cash"}).json()
    s = c.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert s.status_code == 200, s.json()
    pdf = c.get(s.json()["pdf_url"])
    assert pdf.status_code == 200
    assert pdf.content[:5] == b"%PDF-"


def test_stamp_without_upi_or_qr_still_ok():
    """UPI optional — bill stamps; PDF has no Scan & Pay QR."""
    tok = accounts.signup(
        "9811100066", "1234", "No Pay Shop")["token"]
    c = make_client(tok)
    row = c.get("/api/shop").json()
    assert not (row.get("upi_id") or "").strip()
    c.post("/api/skus", json={"name": "Chawal", "unit": "bag", "last_rate": 100})
    d = c.post("/api/hear",
               json={"text": "ramesh ko 1 chawal 100 cash"}).json()
    s = c.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert s.status_code == 200, s.json()
    assert s.json().get("pdf_url")
