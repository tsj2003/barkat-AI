"""Money math is Python's job. 18% on 1000, Delhi party -> 90 + 90 + 1180."""
from __future__ import annotations

from app.gst import (
    amount_in_words,
    indian_group,
    line_taxable_paise,
    split_gst,
    to_paise,
    totals_for,
)

DELHI, UP = "07", "09"


def test_18_on_1000_delhi_is_90_90_1180():
    t = totals_for([(to_paise(1000), 18)], DELHI)
    assert t.taxable_paise == 100000
    assert t.cgst_paise == 9000
    assert t.sgst_paise == 9000
    assert t.igst_paise == 0
    assert t.grand_total_paise == 118000
    assert t.round_off_paise == 0


def test_out_of_state_pays_igst():
    t = totals_for([(to_paise(1000), 18)], UP)
    assert t.igst_paise == 18000
    assert t.cgst_paise == 0 and t.sgst_paise == 0
    assert t.grand_total_paise == 118000


def test_round_off_to_whole_rupee():
    taxable = line_taxable_paise(3, 99.99)
    assert taxable == 29997                       # 3 x 99.99
    t = totals_for([(taxable, 18)], DELHI)
    # 18% of 29997 = 5399.46 -> 5399; exact 35396 paise -> grand 35400
    assert t.cgst_paise + t.sgst_paise == 5399
    assert t.grand_total_paise == 35400
    assert t.round_off_paise == 4


def test_odd_paisa_lands_on_sgst():
    cgst, sgst, igst = split_gst(11117, 18, DELHI, DELHI)
    assert cgst == 1000
    assert sgst == 1001                           # the odd paisa goes to SGST
    assert igst == 0


def test_words_and_grouping_the_way_a_pad_writes_them():
    assert amount_in_words(118000) == \
        "Rupees One Thousand One Hundred Eighty Only"
    assert amount_in_words(1793650) == \
        "Rupees Seventeen Thousand Nine Hundred Thirty Six and Paise Fifty Only"
    assert indian_group(1793600) == "17,93,600"
