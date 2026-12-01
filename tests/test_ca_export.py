"""CA ka dabba: Tally XML import-ready, purchase register, HSN summary.

Tally button pad par NAHI — ye GST/CA room ka export hai (RESEARCH.md §14).
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

from app import ca_export, extract, stamping
from app.db import get_conn
from app.models import EditBody


def _month_books():
    from app import kitab
    kitab.create_sku("Kashmiri Rice", unit="bag", hsn="1006",
                     aliases=["krisbag"])
    kitab.create_party("Ramesh Hardware", place="Delhi")
    kitab.create_party("Mill Co", place="Karnal")

    d = extract.hear("ramesh ko 40 krisbag 380 pe udhaar")        # sale
    stamping.stamp(d.draft_id)
    r = extract.hear("ramesh ne 5000 diye")                       # receipt
    stamping.stamp(r.draft_id)
    p = extract.hear("mill se 100 krisbag 350 pe udhaar")         # purchase
    stamping.stamp(p.draft_id)
    ret = extract.hear("ramesh ka 2 krisbag vapas")               # credit note
    stamping.stamp(ret.draft_id)
    import datetime
    return datetime.date.today().strftime("%Y-%m")


def test_tally_xml_wellformed_and_voucher_kinds():
    month = _month_books()
    xml = ca_export.tally_xml(get_conn(), month)
    root = ET.fromstring(xml)                     # parse fail = build fail
    vouchers = root.findall(".//VOUCHER")
    kinds = {v.findtext("VOUCHERTYPENAME") for v in vouchers}
    assert {"Sales", "Receipt", "Purchase", "Credit Note"} <= kinds
    nums = {v.findtext("VOUCHERNUMBER") for v in vouchers}
    assert any(n.startswith("A1-") for n in nums)


def test_every_voucher_debits_equal_credits():
    month = _month_books()
    root = ET.fromstring(ca_export.tally_xml(get_conn(), month))
    for v in root.findall(".//VOUCHER"):
        dr = cr = 0.0
        for e in v.findall("ALLLEDGERENTRIES.LIST"):
            amt = abs(float(e.findtext("AMOUNT")))
            if e.findtext("ISDEEMEDPOSITIVE") == "Yes":
                dr += amt
            else:
                cr += amt
        assert abs(dr - cr) < 0.01, \
            f"{v.findtext('VOUCHERNUMBER')}: Dr {dr} != Cr {cr}"
        assert len(v.findtext("DATE")) == 8       # YYYYMMDD — Tally ka niyam


def test_purchase_register_csv_rows():
    month = _month_books()
    csv = ca_export.purchase_csv(get_conn(), month)
    lines = [l for l in csv.splitlines() if l][1:]
    assert len(lines) == 1                        # ek purchase
    assert "Mill Co" in lines[0] and "JUNIA-K-" in lines[0]


def test_hsn_summary_aggregates_sales_and_returns():
    month = _month_books()
    csv = ca_export.hsn_csv(get_conn(), month)
    lines = [l for l in csv.splitlines() if l][1:]
    assert lines and lines[0].startswith("1006")  # bag ka HSN
    # sale 40x380 - return 2x380 (kharid 350 last_rate nahi mitaata)
    taxable = lines[0].split(",")[2]
    # INCLUSIVE: sale 40x380 → taxable; return 2x380 — gst.inclusive_from_line
    from app import gst as gstmod
    st, stx = gstmod.inclusive_from_line(40, 380, 18)
    rt, rtx = gstmod.inclusive_from_line(2, 380, 18)
    assert taxable == f"{(stx - rtx) / 100:.2f}"


def test_round_off_sale_still_debits_equal_credits():
    """INCLUSIVE: 3 x 99.99 = KUL 299.97. Leftover paisa (if any) is Round Off.
    Tally import Dr==Cr maangta hai."""
    from app import kitab
    kitab.create_sku("Kashmiri Rice", unit="bag", aliases=["krisbag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("ramesh ko 3 krisbag 99.99 pe cash")
    stamping.stamp(d.draft_id)
    import datetime
    month = datetime.date.today().strftime("%Y-%m")
    root = ET.fromstring(ca_export.tally_xml(get_conn(), month))
    found = False
    for v in root.findall(".//VOUCHER"):
        if v.findtext("VOUCHERTYPENAME") != "Sales":
            continue
        found = True
        dr = cr = 0.0
        ledgers = []
        for e in v.findall("ALLLEDGERENTRIES.LIST"):
            amt = abs(float(e.findtext("AMOUNT")))
            ledgers.append(e.findtext("LEDGERNAME"))
            if e.findtext("ISDEEMEDPOSITIVE") == "Yes":
                dr += amt
            else:
                cr += amt
        assert abs(dr - cr) < 0.01, f"Dr {dr} != Cr {cr}"
        assert abs(dr - 299.97) < 0.01   # INCLUSIVE: 3 x 99.99 = 299.97
    assert found


def test_contra_month_exports_cleanly_without_contra_vouchers():
    month = _month_books()
    d = extract.hear("pachas hazaar bank mein dale")
    stamping.stamp(d.draft_id)
    root = ET.fromstring(ca_export.tally_xml(get_conn(), month))
    kinds = {v.findtext("VOUCHERTYPENAME") for v in root.findall(".//VOUCHER")}
    assert "Contra" not in kinds                  # v1: contra haath se
    ET.fromstring(ca_export.tally_xml(get_conn(), month))   # phir bhi valid
