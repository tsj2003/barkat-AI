"""Part payment: "500 ka maal, 300 abhi, 200 baad".

Udhaar sale par jo counter par abhi mila wo chune hue drawer me jaata hai
(default CASH; UPI/bank chip se bank). Sirf baaki (grand - paid) khaate ka
trust banta hai. Down payment ek self-settlement bhi likhti hai, isliye
outstanding / aging / receipt FIFO purani tarah net dikhte hain.
"""
from __future__ import annotations

from datetime import date

from app import db, extract, khata, kitab, pdf, shop, stamping
from app.models import EditBody


def _sale_500_paid_300(*, paid_mode: str | None = None):
    kitab.create_sku("Bag", unit="pcs", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe udhaar")
    body = (EditBody(paid=300, paid_mode=paid_mode)
            if paid_mode is not None else EditBody(paid=300))
    return extract.edit_draft(d.draft_id, body)


def test_part_payment_draft_math():
    filled = _sale_500_paid_300()
    assert filled.pay_mode == "udhaar"
    assert filled.totals.grand_total_paise == 50000
    assert filled.paid_paise == 30000
    assert filled.paid_mode == "cash"          # default: cash dibiya
    assert filled.balance_paise == 20000


def test_part_payment_khata_and_day_cash():
    filled = _sale_500_paid_300()
    party_id = filled.party.id
    assert party_id
    stamping.stamp(filled.draft_id)

    # khaate par sirf baaki 200 ka trust
    led = khata.ledger(party_id)
    assert led.balance_paise == 20000
    assert led.outstanding_udhaar_paise == 20000

    # din ka drawer: 300 cash, 200 udhaar
    buckets, _ = stamping.day_buckets(db.get_conn(), date.today().isoformat())
    assert buckets["cash"] == 30000
    assert buckets["bank"] == 0
    assert buckets["udhaar"] == 20000


def test_part_payment_upi_goes_to_bank_drawer():
    filled = _sale_500_paid_300(paid_mode="bank")
    assert filled.paid_mode == "bank"
    stamping.stamp(filled.draft_id)
    buckets, _ = stamping.day_buckets(db.get_conn(), date.today().isoformat())
    assert buckets["bank"] == 30000
    assert buckets["cash"] == 0
    assert buckets["udhaar"] == 20000


def test_part_payment_pdf_received_and_balance():
    filled = _sale_500_paid_300()
    s = stamping.stamp(filled.draft_id)
    sh = shop.current()
    path = pdf.INVOICE_DIR / (sh["slug"] or "junia") / f"{s.number}.pdf"
    from pypdf import PdfReader
    text = "".join(p.extract_text() or "" for p in PdfReader(path).pages)
    assert "Received (Cash)" in text
    assert "Balance Due" in text
    assert "300.00" in text          # abhi mila
    assert "200.00" in text          # khaate par baaki


def test_part_payment_pdf_upi_label():
    filled = _sale_500_paid_300(paid_mode="bank")
    s = stamping.stamp(filled.draft_id)
    sh = shop.current()
    path = pdf.INVOICE_DIR / (sh["slug"] or "junia") / f"{s.number}.pdf"
    from pypdf import PdfReader
    text = "".join(p.extract_text() or "" for p in PdfReader(path).pages)
    assert "Received (UPI / Bank)" in text
    assert "300.00" in text
    assert "200.00" in text


def test_later_full_receipt_clears_the_balance():
    filled = _sale_500_paid_300()
    party_id = filled.party.id
    stamping.stamp(filled.draft_id)

    r = extract.hear("Ramesh Hardware ne 200 diye")
    stamping.stamp(r.draft_id)

    led = khata.ledger(party_id)
    assert led.balance_paise == 0
    assert led.outstanding_udhaar_paise == 0


def test_cash_sale_is_fully_received():
    kitab.create_sku("Bag", unit="pcs", aliases=["bag"])
    d = extract.hear("Ramesh ko 1 bag 500 pe cash")
    assert d.paid_paise == 50000
    assert d.paid_mode == "cash"
    assert d.balance_paise == 0
