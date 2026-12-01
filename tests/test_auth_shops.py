"""The doorkeeper: signup -> login -> stamp -> private PDF.

Two dukaans on one deployment must never see each other's kitab —
separate books, separate aliases, separate bills.
"""
from __future__ import annotations

import pytest

from app import accounts
from conftest import make_client

A_PHONE, B_PHONE = "9811111111", "9822222222"


def _signup(phone: str, shop_name: str) -> dict:
    return make_client().post("/api/signup", json={
        "phone": phone, "pin": "1234", "shop_name": shop_name,
        "upi_id": f"{phone[-4:]}@upi", "gstin": "07AABCU9603R1ZM",
        "pan": "AABCU9603R", "address1": "12 Sadar Bazar", "city": "Delhi",
        "pincode": "110006",
    }).json()


@pytest.fixture()
def two_shops():
    a = _signup(A_PHONE, "Sharma Kirana")
    b = _signup(B_PHONE, "Gupta Electronics")
    assert "token" in a and "token" in b
    return a, b


def test_public_and_gated_routes():
    c = make_client()
    ping = c.get("/api/ping")
    assert ping.status_code == 200
    assert ping.json()["app"] == "Barkat"
    assert c.get("/").status_code == 200
    r = c.get("/api/parties")                      # no token
    assert r.status_code == 401
    r = c.get("/api/parties", headers={"Authorization": "Bearer jhooth"})
    assert r.status_code == 401


def test_signup_login_me_roundtrip(two_shops):
    (a, _) = two_shops
    me = make_client(a["token"]).get("/api/me").json()
    assert me["phone"] == A_PHONE
    assert me["shop"]["legal_name"] == "Sharma Kirana"
    assert me["shop"]["invoice_prefix"] == "SHARMA"   # from shop name, not JUNIA
    assert me["shop"]["slug"]

    # login again with PIN; wrong PIN refused
    ok = make_client().post("/api/login",
                            json={"phone": A_PHONE, "pin": "1234"})
    assert ok.status_code == 200 and ok.json()["token"]
    bad = make_client().post("/api/login",
                             json={"phone": A_PHONE, "pin": "9999"})
    assert bad.status_code == 401


def test_duplicate_phone_refused(two_shops):
    r = make_client().post("/api/signup", json={
        "phone": A_PHONE, "pin": "4321", "shop_name": "Dusra Dukaan",
        "upi_id": "dusra@upi"})
    assert r.status_code == 409


def test_bad_phone_and_pin_refused():
    assert make_client().post("/api/signup", json={
        "phone": "12345", "pin": "1234", "shop_name": "X",
        "upi_id": "x@upi"}).status_code == 409
    assert make_client().post("/api/signup", json={
        "phone": A_PHONE, "pin": "12", "shop_name": "X",
        "upi_id": "x@upi"}).status_code == 409
    # UPI is optional — bill stamps; Scan & Pay QR is added later from Shop room.
    r = make_client().post("/api/signup", json={
        "phone": "9811100077", "pin": "1234", "shop_name": "No UPI Dukaan"})
    assert r.status_code == 200
    assert "token" in r.json()


def test_books_are_separate_worlds(two_shops):
    """Same spoken alias, two dukaans: each book teaches itself alone."""
    a, b = two_shops
    ca, cb = make_client(a["token"]), make_client(b["token"])
    ca.post("/api/skus", json={"name": "Basmati Chawal", "unit": "bag",
                               "aliases": ["chawal"], "last_rate": 120})
    ra = ca.post("/api/hear", json={"text": "chawal 2 bag cash"})
    rb = cb.post("/api/hear", json={"text": "chawal 2 bag cash"})
    assert ra.status_code == 200 and rb.status_code == 200
    assert ra.json()["lines"][0]["sku"]["status"] == "resolved"   # A ne sikhaya
    assert rb.json()["lines"][0]["sku"]["status"] == "unlisted"   # B ko nahi pata
    assert len(ca.get("/api/parties").json()) == len(
        cb.get("/api/parties").json()) == 0          # zero cross-bleed


def test_full_counter_flow_to_pdf(two_shops):
    a, b = two_shops
    ca, cb = make_client(a["token"]), make_client(b["token"])
    ca.post("/api/skus", json={"name": "Chawal", "unit": "bag",
                               "last_rate": 100})
    ca.post("/api/parties", json={"name": "Ramesh Hardware", "place": "Delhi"})
    d = ca.post("/api/hear", json={"text": "ramesh ko 2 chawal 100 udhaar"}).json()
    assert d["questions"] == []
    s = ca.post(f"/api/drafts/{d['draft_id']}/stamp").json()
    assert s["number"].startswith("A1-")

    url = s["pdf_url"]
    assert url.startswith(f"/invoices/{a['shop']['slug']}/")
    got = ca.get(url)                                # header token rides along
    assert got.status_code == 200
    assert got.content[:5] == b"%PDF-"
    # other dukaan ka token uske bill par fail
    assert cb.get(url).status_code == 404
    # bina token bhi fail
    assert make_client().get(url).status_code == 401


def test_shop_upi_id_roundtrip(two_shops):
    a, _ = two_shops
    c = make_client(a["token"])
    cur = c.get("/api/shop").json()
    cur["upi_id"] = "sharma@upi"
    r = c.put("/api/shop", json=cur)
    assert r.status_code == 200
    assert c.get("/api/shop").json()["upi_id"] == "sharma@upi"


def test_upi_qr_printed_on_bill(two_shops):
    """INCLUSIVE ₹100 bill: QR PDF me hota hai jab UPI set ho.
    UPI khaali ho to bhi HAAN chalta hai — PDF bina Scan & Pay QR."""
    import pytest
    pytest.importorskip("segno")

    a, _ = two_shops
    c = make_client(a["token"])
    c.put("/api/shop", json={"legal_name": "Sharma Kirana",
                             "invoice_prefix": "SHARMA", "upi_id": "sharma@upi"})
    c.post("/api/skus", json={"name": "Chawal", "unit": "bag",
                              "last_rate": 100})
    c.post("/api/parties", json={"name": "Ramesh Hardware"})
    d = c.post("/api/hear",
               json={"text": "ramesh ko 1 chawal 100 cash"}).json()
    s = c.post(f"/api/drafts/{d['draft_id']}/stamp").json()
    assert s["grand_total_paise"] == 10000        # INCLUSIVE: jo bola wahi

    pdf_bytes = c.get(s["pdf_url"]).content
    assert pdf_bytes[:5] == b"%PDF-"
    from pypdf import PdfReader
    import io
    reader = PdfReader(io.BytesIO(pdf_bytes))
    page = reader.pages[0]
    xobjects = page["/Resources"].get("/XObject", {})
    assert any(xobjects[k].get_object().get("/Subtype") == "/Image"
               for k in xobjects), "QR image PDF me nahi!"

    from app import pdf as pdf_mod
    shop_row = c.get("/api/shop").json()
    payload = pdf_mod.upi_payload(shop_row, s["number"], 10000)
    from urllib.parse import unquote
    assert "am=100.00" in payload
    assert "sharma@upi" in unquote(payload)

    # UPI optional — stamp still succeeds without Scan & Pay QR
    cur = c.get("/api/shop").json()
    cur["upi_id"] = ""
    c.put("/api/shop", json=cur)
    d2 = c.post("/api/hear",
                json={"text": "ramesh ko 1 chawal 100 cash"}).json()
    r = c.post(f"/api/drafts/{d2['draft_id']}/stamp")
    assert r.status_code == 200
    assert r.json().get("instrument_id")
    assert r.json().get("pdf_url")


def test_grant_maps_legacy_book(tmp_path):
    out = accounts.grant("9800000000", "5678", "junia")
    assert out["db_path"]                  # the legacy default book
    tok = make_client().post("/api/login",
                             json={"phone": "9800000000", "pin": "5678"}).json()
    me = make_client(tok["token"]).get("/api/me").json()
    assert me["shop"]["legal_name"] == "Junia Trading Corporation"


def test_transcribe_needs_login_then_honest_plug_off():
    """Audio POST bina token 401. Token ke saath, default ear browser hai
    to 400 — pehle 401 tha isliye pad ka audio file / wav kabhi nahi chala."""
    assert make_client().post("/api/transcribe", content=b"RIFF").status_code == 401
    tok = make_client().post("/api/signup", json={
        "shop_name": "Mic Shop", "phone": "9811100099", "pin": "1357",
        "upi_id": "mic@upi"}).json()["token"]
    # ear ko browser force karo — kisi bhi machine par yehi 400 mile
    from app.extractors import stt as stt_mod
    old = stt_mod.mode
    stt_mod.mode = lambda: "browser"
    try:
        r = make_client(tok).post("/api/transcribe", content=b"RIFF")
    finally:
        stt_mod.mode = old
    assert r.status_code == 400
    assert "browser" in r.json()["detail"].lower() or "plug" in r.json()["detail"].lower()
