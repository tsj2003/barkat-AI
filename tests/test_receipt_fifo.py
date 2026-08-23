"""पावती — paisa aaya to sabse purana udhaar pehle katta ho."""
from __future__ import annotations

import pytest

from app import extract, khata, stamping
from app.db import get_conn
from app.extract import DraftError


def _stamp(text: str, **edits):
    d = extract.hear(text)
    if edits:
        from app.models import EditBody
        d = extract.edit_draft(d.draft_id, EditBody(**edits))
    return stamping.stamp(d.draft_id), d


def test_receipt_drops_khata_and_settles_oldest_bill():
    sale1, _ = _stamp("Ramesh ko 40 bag 380 pe udhaar")     # 17,936 GST included
    from datetime import date, timedelta
    c = get_conn()
    c.execute("UPDATE instruments SET dated = ? WHERE id = ?",
              ((date.today() - timedelta(days=40)).isoformat(), sale1.instrument_id))
    c.commit()
    sale2, _ = _stamp("Ramesh ko 2 box 1500 pe udhaar")     # 3,540, aaj
    bal_after_sales = c.execute(
        "SELECT khata_balance FROM parties WHERE id='ramesh-hardware'"
    ).fetchone()[0]
    assert bal_after_sales == sale1.grand_total_paise + sale2.grand_total_paise

    rcpt, d = _stamp("Ramesh ne 5000 diye")
    assert rcpt.kind == "receipt"
    assert rcpt.number.count("-") == 3 and "-P-" in rcpt.number   # P series
    assert rcpt.pdf_url.endswith(".pdf")                    # pavti has paper

    # khata dropped by exactly the receipt; entry is credit
    assert rcpt.khata.entry_type == "credit"
    assert rcpt.khata.balance_after_paise == bal_after_sales - 500000

    # FIFO settlement rows: oldest bill first
    rows = c.execute(
        "SELECT sale_instrument_id, amount_paise FROM settlements"
        " WHERE receipt_id = ? ORDER BY id", (rcpt.instrument_id,)).fetchall()
    assert len(rows) == 1
    assert rows[0]["sale_instrument_id"] == sale1.instrument_id
    assert rows[0]["amount_paise"] == 500000

    # aging now reads OPEN amounts, oldest shrinks first
    led = khata.ledger("ramesh-hardware")
    assert led.outstanding_udhaar_paise == (
        sale1.grand_total_paise + sale2.grand_total_paise - 500000)


def test_overpayment_becomes_party_credit_not_a_sale():
    _stamp("Gupta ji 1 box 900 cash")
    rcpt, _ = _stamp("Gupta ne 2000 diye UPI se")
    c = get_conn()
    bal = c.execute(
        "SELECT khata_balance FROM parties WHERE id='gupta-traders'"
    ).fetchone()[0]
    # balance = cash sale debit (+) then receipt credit (-2000*100) -> credit
    assert bal < 0                                          # party credit
    kinds = [r["kind"] for r in c.execute("SELECT kind FROM instruments")]
    assert kinds.count("receipt") == 1 and "sale" in kinds


def test_receipt_without_amount_or_party_never_stamps():
    d = extract.hear("Ramesh ne diye")
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)
