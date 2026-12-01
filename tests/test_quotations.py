"""Quotations: no stock/khata/sale until convert+HAAN."""
from __future__ import annotations

from app import extract, kitab, quotations, stamping, stock
from app.db import get_conn
from app.quotations import QuoteCreateBody, QuoteLineIn
from conftest import make_client


def _moves() -> int:
    return get_conn().execute("SELECT COUNT(*) FROM stock_moves").fetchone()[0]


def _khata() -> int:
    return get_conn().execute("SELECT COUNT(*) FROM khata_lines").fetchone()[0]


def _sales() -> int:
    return get_conn().execute(
        "SELECT COUNT(*) FROM instruments WHERE kind = 'sale'"
    ).fetchone()[0]


def _qty(sku_id: str) -> float:
    return stock.qty_of(get_conn(), sku_id)


def test_quotation_does_not_move_stock_or_khata():
    sku = kitab.create_sku("Bag", aliases=["bag"], last_rate=100)
    kitab.create_party("Ramesh Hardware")
    before = (_moves(), _khata(), _sales(), _qty(sku["id"]))
    q = quotations.create(QuoteCreateBody(
        party_name="Ramesh Hardware",
        lines=[QuoteLineIn(name="Bag", qty=10, rate=100, gst_rate=18)],
    ))
    assert q["status"] == "draft"
    assert q["grand_total_paise"] > 0
    assert q["moves_stock"] is False
    assert q["number"].startswith("JUNIA-Q-") or "-Q-" in q["number"]
    after = (_moves(), _khata(), _sales(), _qty(sku["id"]))
    assert after == before


def test_convert_without_haan_still_no_stock():
    sku = kitab.create_sku("Switch", aliases=["switch"], last_rate=40)
    kitab.create_party("Ram")
    before = (_moves(), _khata(), _sales(), _qty(sku["id"]))
    q = quotations.create(QuoteCreateBody(
        party_name="Ram",
        lines=[QuoteLineIn(name="Switch", qty=3, rate=40, gst_rate=18)],
    ))
    out = quotations.convert(q["id"], haan=False, pay_mode="cash")
    assert out["stamped"] is None
    assert out["draft"]["draft_id"]
    assert out["quotation"]["status"] != "converted"
    after = (_moves(), _khata(), _sales(), _qty(sku["id"]))
    assert after == before


def test_convert_haan_stamps_sale_and_moves_stock():
    sku = kitab.create_sku("LED Bulb", aliases=["led"], last_rate=250)
    # opening stock so sale doesn't overdraw
    d_in = extract.hear("10 led stock me daalo")
    stamping.stamp(d_in.draft_id)
    kitab.create_party("Ram Electronics")
    qty0 = _qty(sku["id"])
    sales0 = _sales()
    q = quotations.create(QuoteCreateBody(
        party_name="Ram Electronics",
        lines=[QuoteLineIn(name="LED Bulb", qty=2, rate=250, gst_rate=18)],
    ))
    quotations.transition(q["id"], "sent")
    quotations.transition(q["id"], "accepted")
    out = quotations.convert(q["id"], haan=True, pay_mode="cash")
    assert out["stamped"]["instrument_id"]
    assert out["quotation"]["status"] == "converted"
    assert out["quotation"]["converted_instrument_id"] == out["stamped"]["instrument_id"]
    assert _sales() == sales0 + 1
    assert _qty(sku["id"]) == qty0 - 2
    # lines copied — no retyping
    draft_names = [ln["sku"]["name"] for ln in out["draft"]["lines"]]
    assert any("led" in n.lower() or "bulb" in n.lower() for n in draft_names)


def test_cancelled_quotation_cannot_convert():
    kitab.create_sku("Wire", aliases=["wire"], last_rate=10)
    q = quotations.create(QuoteCreateBody(
        party_name="Walkin",
        lines=[QuoteLineIn(name="Wire", qty=1, rate=10)],
    ))
    quotations.transition(q["id"], "cancelled")
    try:
        quotations.convert(q["id"], haan=True)
        assert False, "should refuse"
    except quotations.QuotationError as e:
        assert "cancel" in e.detail.lower()


def test_quotations_http_roundtrip(client_token=None):
    from app import accounts
    tok = accounts.signup(
        "9755511001", "2468", "Quote Dukaan",
        profile={"upi_id": "quoted@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 100})
    c.post("/api/parties", json={"name": "Ramesh"})
    r = c.post("/api/quotations", json={
        "party_name": "Ramesh",
        "lines": [{"name": "Bag", "qty": 2, "rate": 100, "gst_rate": 18}],
    })
    assert r.status_code == 200, r.text
    qid = r.json()["id"]
    listed = c.get("/api/quotations").json()
    assert listed["total"] >= 1
    sent = c.post(f"/api/quotations/{qid}/send")
    assert sent.status_code == 200
    assert sent.json()["status"] == "sent"
    haan = c.post(f"/api/quotations/{qid}/convert", json={"haan": True, "pay_mode": "cash"})
    assert haan.status_code == 200, haan.text
    assert haan.json()["quotation"]["status"] == "converted"
    assert haan.json()["stamped"]["instrument_id"]
    label = c.get(f"/api/skus/{c.get('/api/skus').json()[0]['id']}/label")
    assert label.status_code == 200
    assert b"50mm" in label.content and b"25mm" in label.content
    assert b"IRN" not in label.content
