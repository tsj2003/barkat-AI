"""Letter invoice series A1…A9999 → B1, and PDF face number."""
from __future__ import annotations

from app.pdf import display_invoice_number
from app.stamping import _letter_invoice_number


def test_letter_series_a_then_b():
    assert _letter_invoice_number(1) == "A1"
    assert _letter_invoice_number(2) == "A2"
    assert _letter_invoice_number(5) == "A5"
    assert _letter_invoice_number(9999) == "A9999"
    assert _letter_invoice_number(10000) == "B1"
    assert _letter_invoice_number(10001) == "B2"


def test_display_strips_fy_suffix():
    assert display_invoice_number("A1-2026") == "A1"
    assert display_invoice_number("B12-2027") == "B12"
    assert display_invoice_number("JUNIA-P-2026-00001") == "JUNIA-P-2026-00001"
