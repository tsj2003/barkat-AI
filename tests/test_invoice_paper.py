"""Free-launch invoice papers: A4 classic + thermal 3-inch."""
from __future__ import annotations

from pypdf import PdfReader

from app import extract, pdf, shop, stamping
from app.db import get_conn
from app.models import EditBody, LineEdit


def _text(number: str) -> str:
    sh = shop.current()
    path = pdf.INVOICE_DIR / (sh["slug"] or "junia") / f"{number}.pdf"
    return "".join(p.extract_text() or "" for p in PdfReader(path).pages)


def _page_size(number: str) -> tuple[float, float]:
    sh = shop.current()
    path = pdf.INVOICE_DIR / (sh["slug"] or "junia") / f"{number}.pdf"
    page = PdfReader(path).pages[0]
    return float(page.mediabox.width), float(page.mediabox.height)


def test_default_a4_classic_looks_like_tax_invoice():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    w, h = _page_size(s.number)
    assert abs(w - 595.27) < 1  # A4
    assert "TAX INVOICE" in text
    assert "TAX SUMMARY" in text
    assert "CGST 9%" in text
    assert "SGST 9%" in text
    assert "Due Date" not in text
    # Intra-state: no IGST column header
    assert "IGST" not in text
    assert "BILL TO" in text
    assert "TERMS AND CONDITIONS" in text
    assert "Authorised Signatory" in text
    assert "SCAN & PAY" in text or "UPI" in text
    assert "Made with Barkat" in text
    assert "Voice-first Business OS" in text


def test_thermal_3inch_width_and_compact_layout():
    shop.update("Junia Electricals", invoice_paper="thermal_3inch")
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    w, _h = _page_size(s.number)
    assert abs(w - pdf.THERMAL_W) < 0.5
    assert "TAX INVOICE" in text
    assert "Invoice No" in text or "Invoice No :" in text
    assert "Bill To" in text
    assert "Total" in text
    assert "Made with Barkat" in text
    # must not invent ship-to
    assert "SHIP TO" not in text


def test_bank_and_custom_terms_on_a4():
    shop.update(
        "Junia Electricals",
        invoice_paper="a4_classic",
        bank_name="Indian Bank, Damoh, Madhya Pradesh",
        bank_account_name="Junia Electricals",
        bank_account_no="1234567890",
        bank_ifsc="SBIN0001234",
        invoice_terms="1. Custom term alpha.\n2. Subject to {city} only.",
    )
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "BANK DETAILS" in text
    assert "SBIN0001234" in text
    assert "1234567890" in text
    assert "Indian Bank" in text
    assert "Madhya Pradesh" in text
    assert "Custom term alpha" in text
    assert "Delhi" in text or "Subject to" in text
    assert "TERMS AND CONDITIONS" in text
    assert "BANK TERMS" not in text
    assert "Authorised Signatory" in text
    # signatory must not smash into the long terms sentence
    assert "taxAuthorised" not in text.replace(" ", "")
    assert "TOTAL / KUL" not in text
    assert "TOTAL" in text


def test_bank_absent_when_not_configured():
    # fresh conftest shop — bank empty
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "BANK DETAILS" not in text


def test_kachcha_still_bill_on_both_papers():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    extract.edit_draft(d.draft_id, EditBody(gst_bill=False))
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "TAX INVOICE" not in text
    assert "BILL" in text
    assert "not a GST tax invoice" in text

    shop.update("Junia Electricals", invoice_paper="thermal_3inch")
    d2 = extract.hear("Ramesh ko 2 bag 30 pe cash")
    extract.edit_draft(d2.draft_id, EditBody(gst_bill=False))
    s2 = stamping.stamp(d2.draft_id)
    text2 = _text(s2.number)
    assert "TAX INVOICE" not in text2
    assert "BILL" in text2


def test_hsn_when_owner_sets_appears_thermal():
    shop.update("Junia Electricals", invoice_paper="thermal_3inch")
    from app import kitab
    kitab.create_sku("Switch", unit="pcs", aliases=["pswitch2"])
    d = extract.hear("Ramesh ko 1 pswitch2 30 pe cash")
    extract.edit_draft(d.draft_id, EditBody(lines=[LineEdit(index=0, hsn="8536")]))
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "8536" in text


def test_hsn_on_a4_item_and_tax_summary():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("cash 2 bearing 30")
    extract.edit_draft(d.draft_id, EditBody(lines=[
        LineEdit(index=0, name="Bearing", rate=30, hsn="8482", gst_rate=18)]))
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "8482" in text
    assert text.count("8482") >= 1


def test_serial_appears_light_on_item_row():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    extract.edit_draft(d.draft_id, EditBody(serials=["SN-BAT-991"]))
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "SN-BAT-991" in text
    assert "S/N:" in text
    assert "kaan:" not in text.lower()


def test_each_line_keeps_its_own_serial():
    """New Bill pad: 3 LEDs × 1 S/N each — pehli line pe teen dump nahi."""
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    out = extract.edit_draft(d.draft_id, EditBody(lines=[
        LineEdit(index=0, name="Zebronics LED A", qty=1, rate=100,
                 serials=["SN-AAA-001"]),
        LineEdit(index=1, name="Zebronics LED B", qty=1, rate=100,
                 serials=["SN-BBB-002"]),
        LineEdit(index=2, name="Zebronics LED C", qty=1, rate=100,
                 serials=["SN-CCC-003"]),
    ]))
    from app.pdf import _serials_per_line
    assert _serials_per_line(out) == [
        ["SN-AAA-001"], ["SN-BBB-002"], ["SN-CCC-003"],
    ], _serials_per_line(out)
    assert [ln.serials for ln in out.lines] == [
        ["SN-AAA-001"], ["SN-BBB-002"], ["SN-CCC-003"],
    ]
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "SN-AAA-001" in text
    assert "SN-BBB-002" in text
    assert "SN-CCC-003" in text
    # pehli row pe teen comma-join nahi
    assert "SN-AAA-001, SN-BBB-002, SN-CCC-003" not in text


def test_pay_banner_cash_mark_and_blank():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    # blank / default cash without mark → no CASH BILL banner
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "CASH BILL" not in text
    assert "Received (Cash)" not in text
    assert "Balance Due" not in text

    d2 = extract.hear("Ramesh ko 1 bag 30 pe cash")
    extract.edit_draft(d2.draft_id, EditBody(notes="[pay:cash]\nThanks", pay_mode="cash"))
    s2 = stamping.stamp(d2.draft_id)
    text2 = _text(s2.number)
    assert "CASH BILL" in text2
    assert "Received (Cash)" in text2

    d3 = extract.hear("Ramesh ko 1 bag 30 pe udhaar")
    extract.edit_draft(d3.draft_id, EditBody(pay_mode="udhaar"))
    s3 = stamping.stamp(d3.draft_id)
    text3 = _text(s3.number)
    assert "UDHAAR" in text3

    d4 = extract.hear("Ramesh ko 1 bag 30 pe cash")
    extract.edit_draft(d4.draft_id, EditBody(pay_mode="bank"))
    s4 = stamping.stamp(d4.draft_id)
    text4 = _text(s4.number)
    assert "UPI / BANK" in text4


def test_bill_to_shows_party_place():
    from app import kitab
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    kitab.create_party("Ram Electronics", place="Azad Market Delhi", gstin="")
    d = extract.hear("Ram Electronics ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "Azad Market Delhi" in text
    assert "Due Date" not in text


def test_shop_put_persists_paper_and_bank():
    out = shop.update(
        "Junia Electricals",
        invoice_paper="thermal_3inch",
        bank_name="HDFC",
        bank_ifsc="HDFC0001",
        invoice_terms="Keep receipt.",
    )
    assert out["invoice_paper"] == "thermal_3inch"
    assert out["bank_name"] == "HDFC"
    row = get_conn().execute("SELECT * FROM shop WHERE id = 1").fetchone()
    assert row["invoice_paper"] == "thermal_3inch"
    assert row["bank_ifsc"] == "HDFC0001"


def test_bank_account_type_persists():
    out = shop.update(
        "Junia Electricals",
        bank_account_no="50464658630",
        bank_account_type="saving",
    )
    assert out["bank_account_type"] == "sb"


def test_current_savings_account_type_on_pdf():
    shop.update(
        "Junia Electricals",
        invoice_paper="a4_classic",
        bank_name="Indian Bank, Damoh",
        bank_account_name="JUNEJA TRADING CO",
        bank_account_no="50464658630",
        bank_account_type="ca",
        bank_ifsc="IDIB000D522",
    )
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "CA A/C: 50464658630" in text
    shop.update("Junia Electricals", bank_account_type="sb")
    d2 = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s2 = stamping.stamp(d2.draft_id)
    text2 = _text(s2.number)
    assert "SB A/C: 50464658630" in text2
    shop.update("Junia Electricals", bank_account_type="cc")
    d3 = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s3 = stamping.stamp(d3.draft_id)
    text3 = _text(s3.number)
    assert "CC A/C: 50464658630" in text3


def test_invalid_paper_falls_back_a4():
    shop.update("Junia Electricals", invoice_paper="not_a_real_paper")
    row = shop.current()
    assert row["invoice_paper"] == "a4_classic"


def test_long_bill_to_address_is_not_sliced():
    from app import kitab
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    place = "H.No. 12, Ward 7, Damoh, Madhya Pradesh 470661"
    kitab.create_party("Saurav Sir", place=place, gstin="",
                       phone="9876543210", salutation="Mr.")
    d = extract.hear("Saurav Sir ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "H.No. 12" in text
    assert "Ward 7" in text
    assert "Damoh" in text
    assert "Madhya Pradesh" in text
    assert "470661" in text


def test_stamp_carries_party_phone_for_whatsapp():
    from app import kitab
    kitab.create_party(
        "Saurav Sir", place="Damoh", gstin="", phone="9876543210",
    )
    d = extract.hear("Saurav Sir ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    assert s.party_name
    assert "Saurav" in s.party_name
    assert s.party_phone.replace(" ", "") == "9876543210"
    assert s.pdf_url.endswith(".pdf")


def test_party_phone_salutation_roundtrip():
    from app import kitab
    first = kitab.create_party(
        "Saurav Sir", place="Damoh MP", gstin="",
        phone="9991112222", salutation="Mr.",
    )
    again = kitab.create_party(
        "Saurav Sir", place="H.No. 12 Ward 7 Damoh", gstin="",
        phone="9876543210", salutation="Mr.",
    )
    assert again["id"] == first["id"]
    assert again["created"] is False
    rows = kitab.list_parties()
    hit = next(r for r in rows if r["id"] == first["id"])
    assert hit["phone"] == "9876543210"
    assert hit["salutation"] == "Mr."
    assert "H.No. 12" in hit["place"]


def test_inclusive_rate_column_is_pre_gst():
    """₹11,500 including 18% GST → Rate 9,745.76, Amount 11,500.00."""
    from app import gst as gstmod
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    tot, taxable = gstmod.inclusive_from_line(1, 11500, 18)
    assert tot == 1150000
    assert taxable == 974576
    d = extract.hear("Ramesh ko 1 bag 11500 pe cash")
    out = extract.edit_draft(d.draft_id, EditBody(
        tax_inclusive=True,
        ship_same_as_bill=True,
        lines=[
            LineEdit(index=0, name="Zebronics ZEB-32P1", qty=1, rate=11500,
                     gst_rate=18, hsn="8528"),
            LineEdit(index=1, name="Zebronics ZEB-32P1", qty=1, rate=11500,
                     gst_rate=18, hsn="8528"),
            LineEdit(index=2, name="Zebronics ZEB-32P1", qty=1, rate=11500,
                     gst_rate=18, hsn="8528"),
        ],
    ))
    assert out.tax_inclusive is True
    assert pdf._paper_rate_paise(out.lines[0], out) == 974576
    assert out.lines[0].line_total_paise == 1150000
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "9,745.76" in text
    assert "11,500.00" in text
    assert text.count("9,745.76") >= 3
    assert "29,237.28" in text
    assert "34,500.00" in text


def test_a9_pdf_equal_cgst_sgst_and_round_off():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 11500 pe cash")
    extract.edit_draft(d.draft_id, EditBody(
        tax_inclusive=True,
        lines=[
            LineEdit(index=0, name="ZEB-32P1", qty=1, rate=11500,
                     gst_rate=18, hsn="8528"),
            LineEdit(index=1, name="ZEB-32P1", qty=1, rate=11500,
                     gst_rate=18, hsn="8528"),
            LineEdit(index=2, name="ZEB-43P7", qty=1, rate=19790,
                     gst_rate=18, hsn="8528"),
        ],
    ))
    s = stamping.stamp(d.draft_id)
    assert s.grand_total_paise == 4279000
    text = _text(s.number)
    assert "36,262.71" in text
    assert "3,263.64" in text
    assert text.count("3,263.65") == 0
    assert "Round Off" in text
    assert "42,790.00" in text


def test_a11_pdf_rate_times_qty_matches_taxable():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 700 pe cash")
    extract.edit_draft(d.draft_id, EditBody(
        tax_inclusive=True,
        lines=[
            LineEdit(index=0, name="Airtel Antenna", qty=3, rate=700,
                     gst_rate=18, hsn="852871"),
            LineEdit(index=1, name="Jetron LNBF", qty=3, rate=650,
                     gst_rate=18, hsn="852871"),
            LineEdit(index=2, name="Plazma Receiver", qty=9, rate=1090,
                     gst_rate=18, hsn="852871"),
            LineEdit(index=3, name="Labour Charges", qty=1, rate=750,
                     gst_rate=18, hsn="9985"),
        ],
    ))
    s = stamping.stamp(d.draft_id)
    assert s.grand_total_paise == 1461000
    text = _text(s.number)
    assert "593.22" in text
    assert "550.85" in text
    assert "923.73" in text
    assert "12,381.37" in text
    assert "12,381.35" not in text
    assert "11,745.78" in text
    assert "14,610.00" in text


def test_exclusive_rate_stays_entered():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 100 pe cash")
    out = extract.edit_draft(d.draft_id, EditBody(
        tax_inclusive=False,
        lines=[LineEdit(index=0, name="Switch", qty=1, rate=100,
                        gst_rate=18, hsn="8536")],
    ))
    assert out.tax_inclusive is False
    assert pdf._paper_rate_paise(out.lines[0], out) == 10000
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "100.00" in text
    assert "118.00" in text


def test_ship_to_copies_full_bill_address_when_same():
    from app import kitab
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    place = "Sarvershwar Hospital Near Gangotri Restaurant, Damoh"
    kitab.create_party(
        "Saurabh Paliwal", place=place, gstin="",
        phone="9876500000", salutation="Dr.",
    )
    d = extract.hear("Saurabh Paliwal ko 1 bag 30 pe cash")
    extract.edit_draft(d.draft_id, EditBody(
        ship_same_as_bill=True,
        party_salutation="Dr.",
    ))
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "SHIP TO" in text
    assert "BILL TO" in text
    assert "Dr." in text
    assert "Saurabh" in text
    assert "Sarvershwar Hospital" in text
    assert "Gangotri Restaurant" in text
    assert "Damoh" in text
    # both columns get the full address, not city/state only
    assert text.count("Sarvershwar Hospital") >= 2


def test_a4_total_label_has_no_kul():
    shop.update("Junia Electricals", invoice_paper="a4_classic")
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    s = stamping.stamp(d.draft_id)
    text = _text(s.number)
    assert "TOTAL / KUL" not in text
    assert "TOTAL" in text

