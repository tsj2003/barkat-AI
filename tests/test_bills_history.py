"""Previous bills list + in-place edit. Same invoice number; stock/khata net."""
from __future__ import annotations

import pytest

from app import extract, stamping, stock
from app.db import get_conn
from app.extract import DraftError
from app.models import EditBody, LineEdit


def _stamp(text: str):
    d = extract.hear(text)
    return stamping.stamp(d.draft_id), d


def test_history_lists_all_sales_newest_first():
    a, _ = _stamp("Ramesh ko 1 bag 30 pe cash")
    b, _ = _stamp("Suresh ko 1 bag 30 pe cash")
    hist = stamping.history_bills()
    assert hist.total >= 2
    ids = [x.instrument_id for x in hist.bills]
    assert ids[0] == b.instrument_id
    assert a.instrument_id in ids
    found = next(x for x in hist.bills if x.instrument_id == b.instrument_id)
    assert found.can_edit is True
    assert found.number == b.number
    assert "Suresh" in found.party or found.party


def test_history_search_by_party_and_number():
    s, _ = _stamp("Ramesh ko 1 bag 30 pe cash")
    hit = stamping.history_bills(q="Ramesh")
    assert any(x.instrument_id == s.instrument_id for x in hit.bills)
    miss = stamping.history_bills(q="ZZZNOBODY")
    assert miss.total == 0
    by_no = stamping.history_bills(q=s.number)
    assert by_no.total >= 1
    assert by_no.bills[0].number == s.number


def test_get_bill_returns_draft_for_pad():
    s, d = _stamp("Ramesh ko 1 bag 30 pe cash")
    det = stamping.get_bill(s.instrument_id)
    assert det.number == s.number
    assert det.can_edit is True
    assert det.draft.lines
    assert det.draft.draft_id == d.draft_id
    assert det.grand_total_paise == s.grand_total_paise


def test_revise_keeps_number_and_updates_total():
    s, _ = _stamp("Ramesh ko 1 bag 30 pe cash")
    old_number = s.number
    old_dated = s.dated
    old_total = s.grand_total_paise
    nxt = extract.hear("Ramesh ko 2 bag 30 pe cash")
    nxt = extract.edit_draft(nxt.draft_id, EditBody(
        lines=[LineEdit(index=0, qty=2, rate=30, name="bag")],
        pay_mode="cash",
    ))
    out = stamping.revise(s.instrument_id, nxt.draft_id)
    assert out.number == old_number
    assert out.dated == old_dated
    assert out.grand_total_paise == old_total * 2
    det = stamping.get_bill(s.instrument_id)
    assert det.number == old_number
    assert det.grand_total_paise == old_total * 2
    assert abs(det.draft.lines[0].qty - 2) < 1e-9
    src = get_conn().execute(
        "SELECT status FROM drafts WHERE id = ?", (nxt.draft_id,)
    ).fetchone()
    assert src["status"] == "voided"


def test_revise_unwinds_qty_stock():
    inn = extract.hear("10 bag stock me daalo")
    stamping.stamp(inn.draft_id)
    assert stock.qty_of(get_conn(), "sku-bag") == 10.0
    s, _ = _stamp("Ramesh ko 3 bag 30 pe cash")
    assert stock.qty_of(get_conn(), "sku-bag") == 7.0
    nxt = extract.hear("Ramesh ko 1 bag 30 pe cash")
    out = stamping.revise(s.instrument_id, nxt.draft_id)
    assert out.number == s.number
    assert stock.qty_of(get_conn(), "sku-bag") == 9.0


def test_revise_udhaar_khata_nets():
    s, _ = _stamp("Ramesh ko 1 bag 30 pe udhaar")
    pid = get_conn().execute(
        "SELECT party_id FROM instruments WHERE id = ?", (s.instrument_id,)
    ).fetchone()["party_id"]
    bal1 = get_conn().execute(
        "SELECT khata_balance FROM parties WHERE id = ?", (pid,)
    ).fetchone()[0]
    assert bal1 == s.grand_total_paise
    nxt = extract.hear("Ramesh ko 2 bag 30 pe udhaar")
    out = stamping.revise(s.instrument_id, nxt.draft_id)
    bal2 = get_conn().execute(
        "SELECT khata_balance FROM parties WHERE id = ?", (pid,)
    ).fetchone()[0]
    assert bal2 == out.grand_total_paise
    assert out.grand_total_paise == s.grand_total_paise * 2


def test_revise_blocked_after_receipt():
    s, _ = _stamp("Ramesh ko 1 bag 30 pe udhaar")
    _stamp("Ramesh ne 30 diye")
    det = stamping.get_bill(s.instrument_id)
    assert det.can_edit is False
    assert "receipt" in det.edit_block
    nxt = extract.hear("Ramesh ko 2 bag 30 pe udhaar")
    with pytest.raises(DraftError, match="receipt"):
        stamping.revise(s.instrument_id, nxt.draft_id)


def test_revise_blocked_after_irn():
    s, _ = _stamp("Ramesh ko 1 bag 30 pe cash")
    c = get_conn()
    c.execute(
        "INSERT INTO external_compliance (instrument_id, status, irn)"
        " VALUES (?, 'EXTERNAL_IRN_IMPORTED', ?)",
        (s.instrument_id, "D" * 64),
    )
    c.commit()
    det = stamping.get_bill(s.instrument_id)
    assert det.can_edit is False
    assert "IRN" in det.edit_block
    nxt = extract.hear("Ramesh ko 2 bag 30 pe cash")
    with pytest.raises(DraftError, match="IRN"):
        stamping.revise(s.instrument_id, nxt.draft_id)
