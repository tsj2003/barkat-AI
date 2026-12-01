"""दिब्बीया: counted cash must be explained by stamped cash, same night."""
from __future__ import annotations

from datetime import date

from app import daybook, extract, stamping
from app.db import get_conn
from app.gst import to_paise


def _stamp(text: str):
    d = extract.hear(text)
    return stamping.stamp(d.draft_id)


def test_book_cash_counts_only_cash_sales():
    cash = _stamp("Gupta ji 2 box 1500 cash")
    udhaar = _stamp("Ramesh ko 40 bag 380 pe udhaar")
    bank = _stamp("Gupta ji 3 box 900 pe bank")

    t = daybook.status()
    assert t.cash_paise == cash.grand_total_paise
    assert t.udhaar_paise == udhaar.grand_total_paise
    assert t.bank_paise == bank.grand_total_paise
    assert t.count == 3
    assert t.closed_today is False
    assert t.last_close is None


def test_close_records_difference_and_event_once():
    _stamp("Gupta ji 2 box 1500 cash")                # book cash 3000.00 (inclusive)
    out = daybook.close(2998.50, "ek note phata hua hai")
    assert out.cash_stamped_paise == to_paise(3000)
    assert out.counted_cash_paise == to_paise(2998.50)
    assert out.difference_paise == to_paise(2998.50) - to_paise(3000)
    assert not out.already_closed

    conn = get_conn()
    assert conn.execute(
        "SELECT COUNT(*) FROM events WHERE kind = 'day_closed'").fetchone()[0] == 1

    again = daybook.close(99999, "dobara ginti")      # ek din, ek close
    assert again.already_closed
    assert again.counted_cash_paise == out.counted_cash_paise
    assert again.note == "ek note phata hua hai"       # history not rewritten
    assert conn.execute("SELECT COUNT(*) FROM day_closes").fetchone()[0] == 1
    assert conn.execute(
        "SELECT COUNT(*) FROM events WHERE kind = 'day_closed'").fetchone()[0] == 1

    t = daybook.status()
    assert t.closed_today is True
    assert t.last_close is not None and t.last_close.dated == t.date


def test_cash_return_takes_back_from_drawer():
    _stamp("Gupta ji 2 box 1500 cash")
    ret = _stamp("return 1 box Gupta ji 1500 pe cash")
    t = daybook.status()
    assert t.cash_paise == to_paise(3000) - ret.grand_total_paise


def test_empty_day_closes_at_zero_difference():
    out = daybook.close(0)
    assert out.cash_stamped_paise == 0
    assert out.difference_paise == 0


def test_bill_register_lists_the_day_and_void_burns_no_number():
    a = _stamp("Gupta ji 2 box 1500 cash")
    b = _stamp("Ramesh ko 40 bag 380 pe udhaar")
    reg = stamping.day_bills(date.today().isoformat())
    assert reg.count == 2
    numbers = {x.number for x in reg.bills}
    assert numbers == {a.number, b.number}
    by_num = {x.number: x for x in reg.bills}
    assert by_num[a.number].pdf_url.endswith(f"{a.number}.pdf")
    assert by_num[b.number].pay_mode == "udhaar"

    # voided drafts never reach the register and never burn a number
    dead = extract.hear("Ramesh ko 1 bag 100 pe cash")
    stamping.void(dead.draft_id)
    c = _stamp("Gupta ji 1 box 900 bank")
    assert c.number.endswith("-00003")            # sequence unbroken, no gap
    reg2 = stamping.day_bills(date.today().isoformat())
    assert reg2.count == 3
    assert c.number in {x.number for x in reg2.bills}   # voided one absent
