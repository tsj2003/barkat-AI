"""Free GST billing activation: general trade, PDF footer, ads OFF."""
from __future__ import annotations

from pypdf import PdfReader

from app import accounts, db, extract, pdf, shop, stamping
from app.db import get_conn
from app.settings import settings
from conftest import make_client


def _pdf_text(number: str) -> str:
    sh = shop.current()
    path = pdf.INVOICE_DIR / (sh["slug"] or "junia") / f"{number}.pdf"
    return "".join(p.extract_text() or "" for p in PdfReader(path).pages)


def test_signup_trade_general_and_stamp():
    out = accounts.signup(
        "9755511001", "2468", "General Store",
        trade="general",
        profile={"upi_id": "gen@oksbi", "city": "Delhi"},
    )
    path = accounts.book_path(out["shop"]["slug"])
    tok = db.set_book(path)
    try:
        row = get_conn().execute("SELECT trade FROM shop WHERE id = 1").fetchone()
        assert row["trade"] == "general"
        from app import kitab
        kitab.create_sku("Bag", unit="pcs", aliases=["bag"], last_rate=30)
        d = extract.hear("Ramesh ko 1 bag 30 pe cash")
        s = stamping.stamp(d.draft_id)
        text = _pdf_text(s.number)
        assert "Made with Barkat" in text
        assert "Voice-first Business OS" in text
    finally:
        db.reset_book(tok)


def test_unknown_trade_becomes_general():
    out = shop.update("Junia Electricals", trade="weird_vertical")
    assert out["trade"] == "general"
    row = get_conn().execute("SELECT trade FROM shop WHERE id = 1").fetchone()
    assert row["trade"] == "general"


def test_pdf_footer_on_a4_and_thermal():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _pdf_text(s.number)
    assert "Made with Barkat" in text
    assert "Voice-first Business OS" in text

    shop.update("Junia Electricals", invoice_paper="thermal_3inch")
    d2 = extract.hear("Ramesh ko 2 bag 30 pe cash")
    s2 = stamping.stamp(d2.draft_id)
    text2 = _pdf_text(s2.number)
    assert "Made with Barkat" in text2


def test_ads_enabled_default_off_on_me():
    assert settings.ads_enabled is False
    a = make_client().post("/api/signup", json={
        "phone": "9755511003", "pin": "1234", "shop_name": "Ads Off Shop",
        "upi_id": "ads@upi", "trade": "general",
        "gstin": "07AABCU9603R1ZM", "pan": "AABCU9603R",
        "address1": "1 Road", "city": "Delhi", "pincode": "110006",
    }).json()
    me = make_client(a["token"]).get("/api/me").json()
    assert me.get("ads_enabled") is False
    assert me.get("has_stamped") is False
    assert me["shop"]["trade"] == "general"


def test_api_signup_general_trade():
    r = make_client().post("/api/signup", json={
        "phone": "9755511004", "pin": "1234", "shop_name": "Sab General",
        "upi_id": "sab@upi", "trade": "general",
    })
    assert r.status_code == 200
    me = make_client(r.json()["token"]).get("/api/me").json()
    assert me["shop"]["trade"] == "general"
