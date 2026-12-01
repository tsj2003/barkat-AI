"""GST tax invoice vs kachcha / bina-GST bill.

Do option pad par: GST bill (TAX INVOICE) aur bina GST (BILL, tax 0).
HAAN ke baad paper title jhootha TAX INVOICE nahi chapta."""
from __future__ import annotations

from app import extract, pdf, shop, stamping
from app.models import EditBody


def _pdf_text(number: str) -> str:
    from pypdf import PdfReader
    sh = shop.current()
    path = pdf.INVOICE_DIR / (sh["slug"] or "junia") / f"{number}.pdf"
    return "".join(p.extract_text() or "" for p in PdfReader(path).pages)


def test_default_sale_is_gst_bill():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    assert d.kind == "sale"
    assert d.gst_bill is True
    assert d.lines[0].sku.gst_rate == 18
    assert d.totals.cgst_paise + d.totals.sgst_paise > 0
    assert d.totals.grand_total_paise == 3000


def test_bina_gst_chip_zeros_tax_keeps_kul():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    kachcha = extract.edit_draft(d.draft_id, EditBody(gst_bill=False))
    assert kachcha.gst_bill is False
    assert kachcha.lines[0].sku.gst_rate == 0
    assert kachcha.totals.cgst_paise == 0
    assert kachcha.totals.sgst_paise == 0
    assert kachcha.totals.igst_paise == 0
    assert kachcha.totals.grand_total_paise == 3000   # jo bola wahi
    assert kachcha.totals.taxable_paise == 3000


def test_toggle_back_to_gst_bill_restores_slab():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    extract.edit_draft(d.draft_id, EditBody(gst_bill=False))
    back = extract.edit_draft(d.draft_id, EditBody(gst_bill=True))
    assert back.gst_bill is True
    assert back.lines[0].sku.gst_rate == 18
    assert back.totals.cgst_paise + back.totals.sgst_paise > 0


def test_voice_kachcha_bill_is_bina_gst():
    d = extract.hear("kachcha bill ramesh ko 1 bag 30 pe cash")
    assert d.kind == "sale"
    assert d.gst_bill is False
    assert d.lines[0].raw_name == "bag"
    assert d.lines[0].sku.gst_rate == 0
    assert d.totals.grand_total_paise == 3000


def test_voice_bina_gst():
    d = extract.hear("bina gst ramesh ko 1 bag 30 pe cash")
    assert d.gst_bill is False
    assert d.kind == "sale"


def test_kachcha_pdf_says_bill_not_tax_invoice():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    extract.edit_draft(d.draft_id, EditBody(gst_bill=False))
    s = stamping.stamp(d.draft_id)
    text = _pdf_text(s.number)
    assert "TAX INVOICE" not in text
    assert "BILL" in text
    assert "not a GST tax invoice" in text
    assert "TAX SUMMARY" not in text


def test_gst_pdf_still_tax_invoice():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _pdf_text(s.number)
    assert "TAX INVOICE" in text
    assert "TAX SUMMARY" in text
