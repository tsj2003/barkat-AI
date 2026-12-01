"""नकद-बैंक — cash bank mein gaya to dibiya halki, bank bhari. Khata chup."""
from __future__ import annotations

import pytest

from app import daybook, extract, stamping
from app.db import get_conn
from app.extract import DraftError


def _stamp(text: str):
    d = extract.hear(text)
    return stamping.stamp(d.draft_id), d


def test_deposit_moves_cash_to_bank_and_touches_no_khata():
    sale, _ = _stamp("Gupta ji 2 box 1500 cash")            # drawer: 3,540
    dep, d = _stamp("pachas hazaar bank mein dale")
    assert dep.kind == "contra"
    assert "-C-" in dep.number                              # contra series
    assert dep.pdf_url == ""                                # no paper for contra
    assert dep.khata is None                                # khata untouched

    c = get_conn()
    khata_rows = c.execute("SELECT COUNT(*) FROM khata_lines").fetchone()[0]
    assert khata_rows == 0                    # cash sale + contra: no trust lines

    t = stamping.today()
    # book cash = sale in, deposit out; bank = deposit in
    assert t.cash_paise == sale.grand_total_paise - 5000000
    assert t.bank_paise == 5000000


def test_withdrawal_moves_bank_to_cash():
    dep, _ = _stamp("bees hazaar bank se nikaale")
    t = stamping.today()
    assert t.cash_paise == 2000000 and t.bank_paise == -2000000


def test_dibiya_close_sees_contra_effects():
    sale, _ = _stamp("Gupta ji 2 box 1500 cash")
    _stamp("das hazaar bank mein dale")
    out = daybook.close(sale.grand_total_paise / 100 - 10000)   # counted matches
    assert out.cash_stamped_paise == sale.grand_total_paise - 1000000
    assert out.difference_paise == 0


def test_contra_needs_an_amount():
    d = extract.hear("bank mein dale")
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)
