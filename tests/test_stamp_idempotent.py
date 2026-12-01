"""The stamp writes everything, once. A second HAAN is the same bill."""
from __future__ import annotations

from datetime import date

import pytest

from app import extract, pdf, stamping
from app.db import get_conn
from app.extract import DraftError


def test_stamp_writes_event_instrument_khata_and_is_idempotent():
    d = extract.hear("Ramesh ko 40 bag 380 pe udhaar")
    s1 = stamping.stamp(d.draft_id)

    year = stamping.fy_of(date.today(), 4)
    assert s1.number == f"A1-{year}"
    assert not s1.already_stamped
    assert s1.khata.entry_type == "debit"
    assert s1.khata.amount_paise == d.totals.grand_total_paise
    assert s1.khata.balance_after_paise == d.totals.grand_total_paise

    conn = get_conn()
    assert conn.execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 1
    assert conn.execute(
        "SELECT COUNT(*) FROM events WHERE kind = 'stamped'").fetchone()[0] == 1
    assert conn.execute(
        "SELECT khata_balance FROM parties WHERE id = 'ramesh-hardware'"
    ).fetchone()[0] == d.totals.grand_total_paise
    assert (pdf.INVOICE_DIR / "junia" / f"{s1.number}.pdf").exists()

    s2 = stamping.stamp(d.draft_id)                   # HAAN dobara
    assert s2.number == s1.number
    assert s2.already_stamped
    assert conn.execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 1
    assert conn.execute(
        "SELECT COUNT(*) FROM events WHERE kind = 'stamped'").fetchone()[0] == 1


def test_questions_block_the_stamp():
    d = extract.hear("Zorawar ko 5 bag 100 pe udhaar")
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)


def test_void_refuses_after_stamp():
    d = extract.hear("Ramesh ko 40 bag 380 pe udhaar")
    stamping.stamp(d.draft_id)
    with pytest.raises(DraftError):
        stamping.void(d.draft_id)


def test_open_draft_voids_twice_without_complaint():
    d = extract.hear("Ramesh ko 40 bag 380 pe udhaar")
    stamping.void(d.draft_id)
    stamping.void(d.draft_id)                         # NAHI dobara: fine
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)
