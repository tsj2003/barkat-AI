"""CA ka register — sirf sale aur sale-return, mahine ka, CSV ready."""
from __future__ import annotations

from datetime import date

from app import extract, gstreg, stamping
from app.db import get_conn


def _stamp(text: str):
    d = extract.hear(text)
    return stamping.stamp(d.draft_id)


def _backdate(number: str, iso_date: str):
    c = get_conn()
    c.execute("UPDATE instruments SET dated = ? WHERE number = ?",
              (iso_date, number))
    c.commit()


def test_register_lists_sales_and_returns_of_the_month():
    this_month = date.today().isoformat()[:7]
    a = _stamp("Ramesh ko 40 bag 380 pe udhaar")
    b = _stamp("return 1 box Gupta ji 1500 pe cash")
    rcpt = _stamp("Ramesh ne 5000 diye")            # receipt never appears

    rows = gstreg.month_rows(this_month)
    numbers = [r["number"] for r in rows]
    assert a.number in numbers and b.number in numbers
    assert rcpt.number not in numbers
    assert all(r["kind"] in ("sale", "return") for r in rows)

    row_a = next(r for r in rows if r["number"] == a.number)
    assert row_a["party"] == "Ramesh Hardware"
    assert row_a["taxable_paise"] == d_taxable(a)
    assert row_a["cgst_paise"] == row_a["sgst_paise"]
    assert (row_a["taxable_paise"] + row_a["cgst_paise"] + row_a["sgst_paise"]
            + row_a["igst_paise"] + row_a["round_off_paise"]
            == a.grand_total_paise)

    totals = gstreg.month_totals(rows)
    assert totals["grand_total_paise"] == sum(
        r["grand_total_paise"] for r in rows)


def d_taxable(stamp_out):
    c = get_conn()
    return c.execute("SELECT taxable_paise FROM instruments WHERE id = ?",
                     (stamp_out.instrument_id,)).fetchone()[0]


def test_other_month_rows_do_not_leak_in():
    a = _stamp("Gupta ji 2 box 1500 cash")
    _backdate(a.number, "2020-01-15")
    rows = gstreg.month_rows(date.today().isoformat()[:7])
    assert all(r["number"] != a.number for r in rows)
    old = gstreg.month_rows("2020-01")
    assert [r["number"] for r in old] == [a.number]


def test_csv_has_header_rupee_strings_and_only_this_month():
    a = _stamp("Gupta ji 2 box 1500 cash")
    csv_text = gstreg.month_csv(date.today().isoformat()[:7])
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("Number,Date,Kind,Party,GSTIN,HSN")
    assert len(lines) == 2
    assert a.number in lines[1]
    assert f"{a.grand_total_paise / 100:.2f}".rstrip("0").rstrip(".") \
        in lines[1] or f"{a.grand_total_paise // 100}.00" in lines[1]
