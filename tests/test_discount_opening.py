"""CLAUDE.md slice: line chhoot + party opening khata. No fake IRN."""
from __future__ import annotations

from app import extract, gst, khata, kitab
from app.models import EditBody, LineEdit


def test_inclusive_discount_lowers_kul():
    full, _ = gst.inclusive_from_line(1, 100, 18)
    cut, _ = gst.inclusive_from_line(1, 100, 18, discount_rupees=10)
    assert full == 10000
    assert cut == 9000
    t = gst.totals_inclusive([(cut, 18)], "07", "07")
    assert t.grand_total_paise == 9000
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise \
        == 9000


def test_hear_then_chhoot_changes_draft_total():
    kitab.create_sku("Bag", aliases=["bag"])
    d = extract.hear("Gupta ji 1 bag 500 cash")
    assert d.totals.grand_total_paise == gst.to_paise(500)
    d2 = extract.edit_draft(d.draft_id, EditBody(
        lines=[LineEdit(index=0, discount=50)]))
    assert d2.lines[0].discount == 50
    assert d2.totals.grand_total_paise == gst.to_paise(450)


def test_opening_lena_is_on_khata():
    p = kitab.create_party("Mahesh Kirana", opening=2000)
    assert p["opening_paise"] == gst.to_paise(2000)
    led = khata.ledger(p["id"])
    assert led.balance_paise == gst.to_paise(2000)
    assert led.outstanding_udhaar_paise == gst.to_paise(2000)
    assert led.lines[0].number == "OPENING"
    assert led.aging["60+"] == gst.to_paise(2000)
