"""B2C counter sale: jo 30 bola, usi 30 se CGST 9% + SGST 9% kat'te.

Walk-in (no GSTIN) = shop state = intra-state. Buyer GSTIN bill par nahi.
GST 2.0: 18% standard, andar se default, upar se jodo manual.
"""
from __future__ import annotations

from app import extract, gst, kitab, pdf, shop, stamping
from app.db import get_conn
from app.hsn_gst import lookup
from app.models import EditBody, LineEdit


def test_spoken_30_cuts_cgst9_sgst9_from_inside():
    total, taxable = gst.inclusive_from_line(1, 30, 18)
    t = gst.totals_inclusive([(total, 18)], "29", "29")
    assert total == 3000
    assert taxable == 2542
    assert t.cgst_paise == 229
    assert t.sgst_paise == 229
    assert t.igst_paise == 0
    assert t.grand_total_paise == 3000
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise == 3000


def test_b2c_walkin_never_igst_just_because_party_row_is_delhi():
    shop.update("jtc", city="Bengaluru", state_code="29",
                invoice_prefix="JTC", upi_id="jtc@upi")
    d = extract.hear("Raj ko 1 switch 30 pe cash")
    assert d.totals.grand_total_paise == 3000
    assert d.totals.igst_paise == 0
    assert d.totals.cgst_paise == 229
    assert d.totals.sgst_paise == 229
    assert d.party.state_code == "29"


def test_b2b_gstin_other_state_is_igst():
    shop.update("jtc", city="Bengaluru", state_code="29",
                invoice_prefix="JTC", upi_id="jtc@upi")
    kitab.create_party("Pune Store", gstin="27AABCU9603R1ZM")
    d = extract.hear("Pune Store ko 1 switch 30 pe cash")
    assert d.totals.igst_paise == 458
    assert d.totals.cgst_paise == 0 and d.totals.sgst_paise == 0
    assert d.totals.grand_total_paise == 3000


def test_manual_tax_on_top_makes_kul_bigger():
    d = extract.hear("Ramesh ko 1 switch 30 pe cash")
    assert d.tax_inclusive is True
    assert d.totals.grand_total_paise == 3000
    upar = extract.edit_draft(d.draft_id, EditBody(tax_inclusive=False))
    assert upar.tax_inclusive is False
    assert upar.totals.taxable_paise == 3000
    assert upar.totals.cgst_paise + upar.totals.sgst_paise == 540
    # exclusive path rounds KUL to the rupee (existing totals_for)
    assert upar.totals.grand_total_paise == 3500
    assert (upar.totals.taxable_paise + upar.totals.cgst_paise
            + upar.totals.sgst_paise + upar.totals.round_off_paise
            == upar.totals.grand_total_paise)


def test_manual_gst_slab_on_line():
    d = extract.hear("Ramesh ko 1 switch 30 pe cash")
    five = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=0, gst_rate=5)]))
    assert five.lines[0].sku.gst_rate == 5
    assert five.totals.grand_total_paise == 3000   # still andar se
    assert five.totals.cgst_paise == five.totals.sgst_paise
    assert (five.totals.taxable_paise + five.totals.cgst_paise
            + five.totals.sgst_paise + five.totals.round_off_paise) == 3000


def test_cosmetics_and_electronics_gst2():
    assert lookup("lipstick") == ("3304", 18.0)
    assert lookup("Haier LED TV 32 inch") == ("852872", 18.0)
    assert lookup("LED bulb 9W") == ("9405", 5.0)


def test_b2c_pdf_has_cgst9_no_buyer_gstin():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    sh = shop.current()
    slug = sh["slug"] or "junia"
    path = pdf.INVOICE_DIR / slug / f"{s.number}.pdf"
    from pypdf import PdfReader
    text = "".join(p.extract_text() or "" for p in PdfReader(path).pages)
    assert "CGST 9%" in text
    assert "SGST 9%" in text
    assert "B2C / Unregistered" not in text   # walk-in clutter hataya
    assert "SHIP TO" in text
    assert "TAX SUMMARY" in text
    assert "8536" not in text          # guessed HSN bill par nahi


def test_hsn_optional_until_owner_or_ocr_sets_it():
    from app.hsn_gst import lookup
    assert lookup("switch")[0] == "8536"          # table jaanti hai
    kitab.create_sku("Switch", unit="pcs", aliases=["switch"])
    d = extract.hear("Ramesh ko 1 switch 30 pe cash")
    assert d.lines[0].sku.hsn == ""               # par bill par nahi ghadti
    assert d.lines[0].sku.gst_rate == 18
    filled = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=0, hsn="8536")]))
    assert filled.lines[0].sku.hsn == "8536"
    s = stamping.stamp(filled.draft_id)
    sh = shop.current()
    path = pdf.INVOICE_DIR / (sh["slug"] or "junia") / f"{s.number}.pdf"
    from pypdf import PdfReader
    text = "".join(p.extract_text() or "" for p in PdfReader(path).pages)
    assert "8536" in text


def test_extra_saaman_row_can_be_deleted():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    two = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=1, name="", qty=1)]))
    assert len(two.lines) == 2
    one = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=1, drop=True)]))
    assert len(one.lines) == 1
    assert one.lines[0].raw_name == "bag"
    stamping.stamp(one.draft_id)


def test_blank_extra_saaman_does_not_block_haan():
    """Galti se + saaman — khali row pad par rahe, HAAN na atke, bill par na chhape."""
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    two = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=1, name="", qty=1)]))
    assert len(two.lines) == 2
    assert not any("naam likho" in q for q in two.questions)
    s = stamping.stamp(two.draft_id)
    assert s.grand_total_paise == 3000
    row = get_conn().execute(
        "SELECT lines_json FROM instruments WHERE number = ?", (s.number,)
    ).fetchone()
    import json
    paper = json.loads(row["lines_json"])
    assert len(paper) == 1
    assert paper[0]["raw_name"] == "bag"
