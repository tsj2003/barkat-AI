"""WhatsApp hisaab and is-mahine pulse. Forwardable Hindi, not a GSTR."""
from __future__ import annotations

from datetime import date

from app import extract, khata, stamping
from app.gst import format_rs


def _stamp(text: str):
    d = extract.hear(text)
    return stamping.stamp(d.draft_id)


def test_whatsapp_hisaab_lena_has_shop_and_wa_link():
    s = _stamp("Ramesh ko 40 bag 380 pe udhaar")
    out = khata.whatsapp_hisaab("ramesh-hardware", "Junia Trading Corporation")
    assert out.party_id == "ramesh-hardware"
    assert "Junia Trading Corporation" in out.text
    assert "Unse lena:" in out.text
    assert format_rs(s.grand_total_paise) in out.text
    assert s.number in out.text
    assert "GSTR nahi" in out.text
    assert out.wa_url.startswith("https://wa.me/?text=")
    assert "khata_balance" not in out.text


def test_whatsapp_hisaab_cash_is_saaf():
    _stamp("Gupta ji 2 box 1500 cash")
    out = khata.whatsapp_hisaab("gupta-traders", "Junia")
    assert "Hisaab saaf." in out.text
    assert "Unse lena:" not in out.text


def test_month_pulse_counts_this_months_sales():
    s = _stamp("Ramesh ko 4 bag 380 pe udhaar")
    p = khata.month_pulse()
    assert p.month == date.today().strftime("%Y-%m")
    assert p.becha_paise >= s.grand_total_paise
    assert p.lena_paise >= s.grand_total_paise
    assert p.khareeda_paise >= 0
