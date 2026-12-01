"""Paste path: WhatsApp-copied text → /api/stock/parse → draft → HAAN."""
from __future__ import annotations

from conftest import make_client

PASTE = """Haier LED TV
S/N: SN-HAIER-TEST-001
S/N: SN-HAIER-TEST-002
BATCH: 2408
EXP: 12/2027
MODEL: LE32K666
"""


def _shop():
    from app import accounts
    tok = accounts.signup("9755500022", "2468", "Paste Dukaan",
                          trade="electronics",
                          profile={"upi_id": "paste@upi"})["token"]
    # SKU usi shop-book me (API se) — warna default book me chala jayega
    make_client(tok).post("/api/skus", json={
        "name": "Haier LED TV", "unit": "pcs", "track": "serial",
        "brand": "Haier", "aliases": ["led tv", "led"]})
    return tok


def test_paste_builds_stock_draft_with_serials():
    tok = _shop()
    c = make_client(tok)
    r = c.post("/api/stock/parse", json={"text": PASTE})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kind"] == "stock_in"
    up = [s.upper() for s in d["serials"]]
    assert "SN-HAIER-TEST-001" in up and "SN-HAIER-TEST-002" in up
    assert d["batch_code"] == "2408"
    assert d["model"] == "LE32K666"
    # qty serial count se match honi chahiye — warna sawaal
    assert d["questions"] == [] or all("serial" not in q.lower()
                                       for q in d["questions"])


def test_paste_qty_mismatch_asks():
    tok = _shop()
    c = make_client(tok)
    r = c.post("/api/stock/parse", json={
        "text": "Haier LED TV\nQTY: 3\nS/N: SN-HAIER-TEST-001"})
    d = r.json()
    assert d["lines"][0]["qty"] == 3           # label se qty aayi
    assert any("serial" in q.lower() for q in d["questions"])  # par serial 1


def test_paste_extracts_hsn_when_carton_prints_it():
    from app import ocr
    f = ocr.paste_extract("Anchor Piano Switch\nHSN: 8536\nQTY: 10")
    assert f["hsn"] == "8536"
    assert "switch" in f["raw_name"].lower()
    assert f["qty"] == 10.0


def test_paste_without_hsn_does_not_invent_one():
    from app import ocr
    f = ocr.paste_extract("Haier LED TV\nS/N: SN-HAIER-TEST-001")
    assert f["hsn"] == ""


def test_receipt_hsn_column_does_not_steal_amount_or_pincode():
    """Bill/receipt OCR: 'HSN/SAC' header ke neeche 10000 / 110006 / 2026
    fake HSN nahi. Table ki agli line ghadna mana hai."""
    from app import ocr
    receipt = """TAX INVOICE
GSTIN: 07AABCU9603R1ZM
Sr Description HSN/SAC Qty Unit List Price Tax% Amount
1 Switch — 1 pcs 30.00 18% 30.00
TAX SUMMARY (HSN)
HSN Taxable CGST SGST
21186 1906
PIN 110006
Invoice Date: 26-08-2026
"""
    f = ocr.paste_extract(receipt)
    assert f["hsn"] == ""


def test_hsn_header_then_number_on_next_line_is_not_ghadha():
    from app import ocr
    f = ocr.paste_extract("TAX INVOICE\nHSN/SAC\n8501\nQTY: 50\nAmount 10000")
    assert f["hsn"] == ""


def test_year_is_not_an_hsn():
    from app import ocr
    f = ocr.paste_extract("Carton HSN 2026")
    assert f["hsn"] == ""


def test_hsn_same_line_without_colon_still_counts():
    from app import ocr
    f = ocr.paste_extract("Anchor Piano Switch HSN 8536")
    assert f["hsn"] == "8536"


def test_paste_haan_puts_serials_in_stock():
    tok = _shop()
    c = make_client(tok)
    d = c.post("/api/stock/parse", json={"text": PASTE}).json()
    # qty 2 chahiye (2 serial) — draft edit se theek karo jaise owner karega
    c.post(f"/api/drafts/{d['draft_id']}/edit", json={"lines": [{"index": 0,
                                                                 "qty": 2}]})
    s = c.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert s.status_code == 200, s.text
    stock = c.get("/api/stock").json()
    led = next(x for x in stock if "led" in x["name"].lower())
    assert led["qty"] == 2
    assert led["serials_in"] == 2
