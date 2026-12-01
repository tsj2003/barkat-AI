"""PEHLA FRICTION — golden utterances A–D (25 Aug screenshot).

Papa ji ne bola "Rajko ko ek jhalar 600 pe cash" — screen ne jhooth bola:
party 'एक', item 'उधर', qty 380. Ye test us jhooth ka qabr hai.
Fresh empty dukaan — na Junia bag, na Ramesh chahiye.
"""
from __future__ import annotations

import pytest

from app import extract, gst, stamping
from app.db import get_conn
from app.models import EditBody

GOLDEN = [
    "Hello Rajko छह सौ रुपये में एक झालर दी",
    "राजको ₹600 में एक झालर दी",
    "rajko ko 600 mein ek jhalar di",
    "Raj ko ek jhalar 600 pe cash",
]


@pytest.mark.parametrize("utterance", GOLDEN)
def test_golden_drafts_a_correctable_bill(utterance):
    d = extract.hear(utterance)

    # party: Rajko / Raj / राज — KABHI एक/ek/hello nahi
    raw = (d.party.raw or "").lower()
    name = (d.party.name or "").lower()
    assert raw not in ("ek", "hello", "एक", "") and name != "ek", \
        f"party jhooth: raw={d.party.raw!r} name={d.party.name!r}"
    assert "raj" in raw or "raj" in name or "राज" in (d.party.raw or "")

    # sauda ka sach
    assert d.kind == "sale"
    assert d.pay_mode == "cash"            # 'di' = diya, udhaar NAHI bola
    assert d.lines, "zero-line goods draft = pad ka jhooth"
    ln = d.lines[0]
    assert ln.qty == 1.0
    assert ln.rate == 600.0
    assert "jhalar" in (ln.raw_name + ln.sku.name).lower() \
        or "झालर" in ln.raw_name
    # item unknown — par row maujood hai, + naya banao se banega
    assert ln.sku.status == "unlisted"
    # party unknown — question + naya banao, par draft khali nahi
    assert d.party.status == "unresolved"


def test_never_number_word_as_party():
    for t in GOLDEN:
        d = extract.hear(t)
        assert (d.party.raw or "").lower() not in ("ek", "chhe", "sau", "do",
                                                   "hello", "one")
        assert (d.party.name or "").lower() not in ("ek", "one", "hello")


def test_thumbs_can_finish_the_bill_without_second_utterance():
    """Bolo (adhoora) → ungli se theek karo → HAAN. Doosri baar bolna nahi."""
    d = extract.hear(GOLDEN[2])            # rajko ko 600 mein ek jhalar di
    e = extract.edit_draft(d.draft_id, EditBody(
        party_raw="Rajko", create_party=True,
        lines=[{"index": 0, "make_item": True}]))
    assert e.questions == []               # unglon ne sab jawab de diya
    assert e.party.status == "resolved"
    assert e.party.name == "Rajko"
    assert e.lines[0].sku.status == "resolved"

    s = stamping.stamp(d.draft_id)
    assert s.number.startswith("A1-")
    # INCLUSIVE: 1 × 600 bola = KUL 600.00 — GST andar se (9% + 9%)
    assert s.grand_total_paise == 60000
    expected = gst.totals_inclusive([(60000, e.lines[0].sku.gst_rate)], "07", "07")
    assert s.grand_total_paise == expected.grand_total_paise
    assert expected.taxable_paise + expected.cgst_paise + expected.sgst_paise \
        + expected.round_off_paise == 60000          # paise identity
    assert expected.cgst_paise == expected.sgst_paise

    conn = get_conn()
    n = conn.execute("SELECT COUNT(*) FROM instruments").fetchone()[0]
    assert n == 1


def test_append_line_via_edit_api():
    """'+ saaman' — index == len(lines) nayi line banata hai."""
    d = extract.hear(GOLDEN[2])
    e = extract.edit_draft(d.draft_id, EditBody(
        lines=[{"index": 1, "name": "Dhaga", "qty": 2, "rate": 10}]))
    assert len(e.lines) == 2
    assert e.lines[1].raw_name == "Dhaga"
    assert e.lines[1].qty == 2.0
    assert e.lines[1].rate == 10.0


def test_receipt_di_stays_receipt_when_no_items():
    d = extract.hear("ramesh ne 5000 di")
    assert d.kind == "receipt"
    assert d.amount_paise == 500000        # integer paise, gst.py ka raaj
