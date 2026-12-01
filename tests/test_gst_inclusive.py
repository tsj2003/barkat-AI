"""INCLUSIVE pricing — jo bhav bola WAHI customer deta hai. GST andar se.
Integer paise identity kabhi nahi tootti: taxable + gst + round == grand.
"""
from __future__ import annotations

from app import gst
from app.hsn_gst import lookup


def test_qty1_rate100_inclusive_grand_is_exactly_10000():
    total, taxable = gst.inclusive_from_line(1, 100, 18)
    assert total == 10000                       # customer ne 100 hi diye
    assert taxable == 8475                      # 10000*100/118, paise rounding
    t = gst.totals_inclusive([(total, 18)], "07", "07")
    assert t.grand_total_paise == 10000
    # identity: taxable + CGST + SGST + round == grand
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise \
        == t.grand_total_paise == 10000
    assert t.cgst_paise == t.sgst_paise
    assert t.cgst_paise + t.sgst_paise + t.round_off_paise \
        == t.grand_total_paise - t.taxable_paise


def test_three_x_9999_identity_after_rounding():
    total, taxable = gst.inclusive_from_line(3, 99.99, 18)
    t = gst.totals_inclusive([(total, 18)], "07", "07")
    assert t.grand_total_paise == total == 29997
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise \
        == 29997


def test_igst_identity_other_state():
    total, _ = gst.inclusive_from_line(1, 100, 18)
    t = gst.totals_inclusive([(total, 18)], "27", "07")   # MH party, Delhi shop
    assert t.igst_paise + t.taxable_paise + t.round_off_paise == 10000
    assert t.cgst_paise == 0 and t.sgst_paise == 0


def test_hsn_table_static_lookup_no_llm():
    assert lookup("Haier LED TV 32 inch") == ("852872", 18.0)
    assert lookup("DTH settop box") == ("852871", 18.0)
    assert lookup("phone charger cable") == ("8544", 18.0)
    assert lookup("LED bulb 9W") == ("9405", 5.0)
    assert lookup("lipstick") == ("3304", 18.0)
    assert lookup("shampoo") == ("3305", 5.0)
    assert lookup("koi anjaan cheez") == ("8528", 18.0)   # dukaan default
    assert lookup("school notebook") == ("4820", 0.0)
    assert lookup("laptop computer") == ("8471", 18.0)
    assert lookup("Battery 6V") == ("8507", 18.0)
    assert lookup("desi ghee") == ("0405", 5.0)
    assert lookup("gold jewellery") == ("7113", 3.0)
    assert lookup("namkeen bhujia") == ("210690", 5.0)


def test_gold_150_break_founder_ke_kagaz_jaisa():
    """qty 1, rate 150 (WITH-GST bola) → munim 150 ko TODTA hai, 18% upar
    nahi jodta. 127.12 + 11.44 + 11.44 = 150.00 — kabhi 177 nahi."""
    total, taxable = gst.inclusive_from_line(1, 150, 18)
    t = gst.totals_inclusive([(total, 18)], "07", "07")
    assert total == 15000                       # customer ne 150 hi diye
    assert taxable == 12712                     # ₹127.12
    assert t.cgst_paise == 1144                 # ₹11.44
    assert t.sgst_paise == 1144                 # ₹11.44
    assert t.round_off_paise == 0
    assert t.grand_total_paise == 15000         # KUL = jo bola
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise == 15000
    assert t.grand_total_paise != 17700         # kabhi +18% nahi


def test_gold_150_multi_line_still_identity():
    a, atx = gst.inclusive_from_line(1, 150, 18)
    b, btx = gst.inclusive_from_line(2, 60, 18)   # 12000 paise
    t = gst.totals_inclusive([(a, 18), (b, 18)], "07", "07")
    assert t.grand_total_paise == a + b == 27000
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise \
        == t.grand_total_paise


def test_a9_even_cgst_sgst_leftover_is_round_off():
    """Two 32" + one 43" TVs. Rate×Qty taxable; CGST = SGST; +₹0.01 round off."""
    lines = [
        gst.inclusive_from_line(1, 11500, 18),
        gst.inclusive_from_line(1, 11500, 18),
        gst.inclusive_from_line(1, 19790, 18),
    ]
    assert [tot for tot, _ in lines] == [1150000, 1150000, 1979000]
    taxables = [x for _, x in lines]
    assert taxables == [974576, 974576, 1677119]
    assert sum(taxables) == 3626271
    t = gst.totals_from_inclusive_lines(
        [(x, tot, 18) for tot, x in lines], "23", "23")
    assert t.taxable_paise == 3626271
    assert t.cgst_paise == t.sgst_paise == 326364
    assert t.round_off_paise == 1
    assert t.grand_total_paise == 4279000
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise \
        == 4279000


def test_a11_printed_rate_times_qty_matches_taxable():
    """Qty>1: exclusive unit × qty is the taxable, not reverse(line amount)."""
    rows = [
        gst.inclusive_from_line(3, 700, 18),    # Airtel Antenna ₹2,100
        gst.inclusive_from_line(3, 650, 18),    # LNBF ₹1,950
        gst.inclusive_from_line(9, 1090, 18),   # Receiver ₹9,810
        gst.inclusive_from_line(1, 750, 18),    # Labour ₹750
    ]
    totals = [tot for tot, _ in rows]
    taxables = [x for _, x in rows]
    assert totals == [210000, 195000, 981000, 75000]
    assert taxables == [177966, 165255, 831357, 63559]
    assert taxables[0] == 59322 * 3
    assert taxables[1] == 55085 * 3
    assert taxables[2] == 92373 * 9
    assert sum(taxables) == 1238137
    t = gst.totals_from_inclusive_lines(
        [(x, tot, 18) for tot, x in rows], "23", "23")
    assert t.taxable_paise == 1238137
    assert t.cgst_paise == t.sgst_paise == 111432
    assert t.round_off_paise == -1
    assert t.grand_total_paise == 1461000
    assert t.taxable_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise \
        == 1461000
