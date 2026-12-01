"""Medical: batch KANOON hai (D&C Rule 65) — bina batch, no stamp."""
from __future__ import annotations

import pytest

from app import db, extract, stamping
from app.extract import DraftError


def _medical_shop():
    conn = db.get_conn()
    conn.execute("UPDATE shop SET trade = 'medical' WHERE id = 1")
    conn.commit()
    from app import kitab
    kitab.create_sku("Crocin 500", unit="strip", track="batch",
                     schedule="H1", aliases=["crocin"])


def test_medical_stock_in_without_batch_asks_law_wording():
    _medical_shop()
    d = extract.hear("Crocin 500 10 strip stock me daalo")
    assert any("KANOON" in q or "Rule 65" in q for q in d.questions), d.questions


def test_medical_stamp_blocked_without_batch():
    _medical_shop()
    d = extract.hear("Crocin 500 10 strip stock me daalo")
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)
    conn = db.get_conn()
    n = conn.execute("SELECT COUNT(*) FROM stock_moves").fetchone()[0]
    assert n == 0                       # koi move nahi likha


def test_medical_with_batch_stamps_and_expired_asks():
    _medical_shop()
    d = extract.hear("crocin 10 strip batch AB12 expiry 2027-06-30 stock me daalo")
    assert d.questions == []
    stamping.stamp(d.draft_id)
    d2 = extract.hear("crocin 2 strip batch OLD expiry 2020-01-01 stock me daalo")
    assert any("expiry beet gayi" in q for q in d2.questions)
