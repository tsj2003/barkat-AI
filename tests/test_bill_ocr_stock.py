"""Supplier bill paste/OCR → stock_in lines. HAAN ke baad godown hilta hai.

Carton label (S/N, QTY) pehle jaisa. TAX INVOICE par name+qty rows.
RapidOCR default offline; Sarvam/LLM zaroori nahi — empty .env chalta hai."""
from __future__ import annotations

from app import extract, kitab, ocr, stamping, stock
from app.db import get_conn

BILL = """TAX INVOICE
GSTIN: 07AABCU9603R1ZM
Invoice No: 12
Fortune Tel 10
Anchor Switch 5
Total 1500
"""


def test_carton_is_not_a_bill():
    raw = "Haier LED TV\nS/N: SN-HAIER-TEST-001\nQTY: 2"
    assert ocr.looks_like_bill(raw) is False
    assert ocr.bill_item_lines(raw) == []


def test_bill_text_yields_two_stock_in_lines():
    kitab.create_sku("Fortune Tel", unit="tin", aliases=["tel"])
    kitab.create_sku("Anchor Switch", aliases=["switch"])
    fields = ocr.paste_extract(BILL)
    assert fields.get("lines")
    names = [x["raw_name"].lower() for x in fields["lines"]]
    assert any("fortune" in n or "tel" in n for n in names)
    assert any("switch" in n for n in names)
    d = extract.stock_hear(BILL, fields, source="paste")
    assert d.kind == "stock_in"
    assert len(d.lines) >= 2
    assert d.questions == [] or not any("matra" in q for q in d.questions)


def test_bill_haan_puts_qty_in_godown():
    kitab.create_sku("Fortune Tel", unit="tin", aliases=["tel"])
    kitab.create_sku("Anchor Switch", aliases=["switch"])
    fields = ocr.paste_extract(BILL)
    d = extract.stock_hear(BILL, fields, source="paste")
    assert stock.qty_of(get_conn(), "fortune-tel") == 0
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "fortune-tel") == 10
    # switch slug
    conn = get_conn()
    sw = conn.execute(
        "SELECT id, qty FROM skus WHERE name LIKE '%Switch%'").fetchone()
    assert sw is not None
    assert float(sw["qty"]) == 5


def test_qty_x_name_bill_line():
    raw = "TAX INVOICE\nGSTIN 07AABCU9603R1ZM\n10 x Fortune Tel\n"
    items = ocr.bill_item_lines(raw)
    assert items and items[0]["qty"] == 10
    assert "fortune" in items[0]["raw_name"].lower()


PRICED = """ZEBRONICS INDIA PVT LTD
TAX INVOICE
GSTIN: 29AABCU9603R1ZP
Invoice No: ZE/24-25/12
Date: 02/09/2026
Zebronics Speaker 8518 3 450.00 1350.00
"""


def test_bill_header_and_priced_line():
    """Upar wala (GSTIN, bill no, supplier) + line par qty×rate=amount."""
    head = ocr.bill_header(PRICED)
    assert head["supplier_gstin"].upper().startswith("29")
    assert "ZE" in head["invoice_no"].upper()
    assert "zebronic" in head["supplier_name"].lower()
    items = ocr.bill_item_lines(PRICED)
    assert len(items) == 1
    assert items[0]["qty"] == 3
    assert items[0]["rate"] == 450
    assert items[0]["hsn"] == "8518"
    fields = ocr.paste_extract(PRICED)
    d = extract.stock_hear(PRICED, fields, source="paste")
    assert d.kind == "stock_in"
    assert d.party.gstin.upper().startswith("29")
    assert d.source_bill_no
    assert d.lines[0].rate == 450
    assert d.lines[0].qty == 3
    assert d.lines[0].line_total_paise > 0
