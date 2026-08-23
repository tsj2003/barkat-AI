"""Money math lives here and only here. The model never touches it.

Everything is INTEGER PAISE. Floats are admitted at the door (a spoken rate
like 379.50), converted via Decimal, and never seen again.
Delhi party (state 07) -> CGST + SGST halves; anyone else -> IGST.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.models import Totals

ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight",
    "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen",
    "Sixteen", "Seventeen", "Eighteen", "Nineteen",
]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy",
        "Eighty", "Ninety"]


def _d(x) -> Decimal:
    return Decimal(str(x))


def to_paise(rupees: float | int | str) -> int:
    return int((_d(rupees) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def line_taxable_paise(qty: float, rate: float) -> int:
    return int(((_d(qty) * _d(rate)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def gst_on(taxable_paise: int, gst_rate: float) -> int:
    return int(
        (_d(taxable_paise) * _d(gst_rate) / 100).quantize(Decimal("1"),
                                                          rounding=ROUND_HALF_UP)
    )


def split_gst(taxable_paise: int, gst_rate: float,
              party_state_code: str, shop_state_code: str) -> tuple[int, int, int]:
    """Returns (cgst_paise, sgst_paise, igst_paise). An odd paisa goes to SGST."""
    tax = gst_on(taxable_paise, gst_rate)
    if (party_state_code or "07") == shop_state_code:
        cgst = tax // 2
        return cgst, tax - cgst, 0
    return 0, 0, tax


def totals_for(lines: list[tuple[int, float]], party_state_code: str,
               shop_state_code: str = "07") -> Totals:
    """lines: [(taxable_paise, gst_rate), ...] — the only input allowed."""
    t = Totals()
    for taxable, rate in lines:
        cgst, sgst, igst = split_gst(taxable, rate, party_state_code, shop_state_code)
        t.taxable_paise += taxable
        t.cgst_paise += cgst
        t.sgst_paise += sgst
        t.igst_paise += igst
    exact = t.taxable_paise + t.cgst_paise + t.sgst_paise + t.igst_paise
    grand_rupees = (_d(exact) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    t.grand_total_paise = int(grand_rupees * 100)
    t.round_off_paise = t.grand_total_paise - exact
    return t


# ------------------------------------------------------------ presentation


def indian_group(n: int) -> str:
    """1793600 -> '17,93,600' — lakh/crore grouping a Delhi pad expects."""
    s = str(abs(n))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ("- " if n < 0 else "") + ",".join([*groups, tail])


def format_rs(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    rupees = abs(paise) // 100
    p = abs(paise) % 100
    base = f"₹{indian_group(rupees)}"
    return f"{sign}{base}.{p:02d}" if p else f"{sign}{base}"


def _two(n: int) -> str:
    if n < 20:
        return ONES[n]
    tens, one = divmod(n, 10)
    return (TENS[tens] + (" " + ONES[one] if one else "")).strip()


def _three(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(f"{ONES[hundreds]} Hundred")
    if rest:
        parts.append(_two(rest))
    return " ".join(parts)


def num_to_words(n: int) -> str:
    if n == 0:
        return "Zero"
    crore, rest = divmod(n, 10**7)
    lakh, rest = divmod(rest, 10**5)
    thousand, hundred = divmod(rest, 10**3)
    parts = []
    if crore:
        parts.append(f"{_two(crore)} Crore")
    if lakh:
        parts.append(f"{_two(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two(thousand)} Thousand")
    if hundred:
        parts.append(_three(hundred))
    return " ".join(parts)


def amount_in_words(paise: int) -> str:
    rupees, p = divmod(abs(paise), 100)
    words = f"Rupees {num_to_words(rupees)}"
    if p:
        words += f" and Paise {_two(p)}"
    return words + " Only"
