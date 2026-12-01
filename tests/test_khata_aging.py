"""खाता: har debit, har credit — aur purana hisaab apni umar ke hisaab se."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import extract, khata, stamping
from app.db import get_conn


def _stamp(text: str):
    d = extract.hear(text)
    return stamping.stamp(d.draft_id)


def _backdate(number: str, days: int):
    old = (date.today() - timedelta(days=days)).isoformat()
    c = get_conn()
    c.execute("UPDATE instruments SET dated = ? WHERE number = ?", (old, number))
    c.commit()


def _paise(rupees: int) -> int:
    return rupees * 100


def test_aging_buckets_and_fifo_return_credit():
    a = _stamp("Ramesh ko 40 bag 380 pe udhaar")       # 15,200
    _backdate(a.number, 90)                            # 60+
    b = _stamp("Ramesh ko 10 bag 300 pe udhaar")       # 3,000
    _backdate(b.number, 40)                            # 31-60
    c = _stamp("Ramesh ko 5 box 200 pe udhaar")        # 1,000
    _backdate(c.number, 20)                            # 8-30
    d = _stamp("Ramesh ko 2 box 1500 pe udhaar")       # 3,000, aaj
    ret = _stamp("return 1 box Ramesh 1500 pe cash")   # credit 1,500

    led = khata.ledger("ramesh-hardware")
    # credit eats the OLDEST bill first; grand totals are GST-inclusive
    assert led.aging == {"0-7": d.grand_total_paise,
                         "8-30": c.grand_total_paise,
                         "31-60": b.grand_total_paise,
                         "60+": a.grand_total_paise - ret.grand_total_paise}
    assert sum(led.aging.values()) == led.outstanding_udhaar_paise

    total = (a.grand_total_paise + b.grand_total_paise + c.grand_total_paise
             + d.grand_total_paise - ret.grand_total_paise)
    assert led.balance_paise == total                  # running khata matches

    # ledger lines carry invoice numbers and the running balance chain
    assert len(led.lines) == 5
    assert {ln.number for ln in led.lines} >= {a.number, b.number, d.number}
    assert led.lines[-1].balance_after_paise == total
    assert all(
        ln.number.split("-")[0][0].isalpha() and ln.number.split("-")[-1].isdigit()
        for ln in led.lines
    )


def test_cash_bills_never_touch_the_khata():
    """Counter par cash wasooli hui? To khata nahi hilta — trust sirf
    udhaar ka hisaab hai. Cash bill na balance badalta hai, na ledger
    line likhta hai (wo Bills/GST register me hai)."""
    g = _stamp("Gupta ji 2 box 1500 cash")
    led = khata.ledger("gupta-traders")
    assert led.balance_paise == 0
    assert led.lines == []                             # no khata line either
    assert led.outstanding_udhaar_paise == 0
    assert led.aging == {"0-7": 0, "8-30": 0, "31-60": 0, "60+": 0}

    # udhaar wala hi khata chalta hai
    u = _stamp("Gupta ji 1 box 1500 pe udhaar")
    led = khata.ledger("gupta-traders")
    assert led.balance_paise == u.grand_total_paise
    assert [ln.number for ln in led.lines] == [u.number]


def test_summary_lists_party_last_bill_and_totals():
    s = _stamp("Ramesh ko 4 bag 380 pe udhaar")
    out = khata.summary()
    row = next(r for r in out.parties if r.party_id == "ramesh-hardware")
    assert row.last_bill_number == s.number
    assert row.balance_paise == s.grand_total_paise
    assert row.name == "Ramesh Hardware"
    assert out.total_balance_paise == sum(
        r.balance_paise for r in out.parties)


def test_missing_party_is_a_keyerror():
    with pytest.raises(KeyError):
        khata.ledger("koi-nahi")


def test_receipt_settlements_age_on_open_amounts():
    from app import stamping as st
    d = extract.hear("Ramesh ko 40 bag 380 pe udhaar")
    a = st.stamp(d.draft_id)                       # grand, udhaar
    d2 = extract.hear("Ramesh ne 5000 diye")
    st.stamp(d2.draft_id)                          # pavti strikes oldest

    led = khata.ledger("ramesh-hardware")
    open_amt = a.grand_total_paise - 500000        # settled part leaves aging
    assert led.outstanding_udhaar_paise == open_amt
    assert led.aging["0-7"] == open_amt            # remainder keeps its bucket
