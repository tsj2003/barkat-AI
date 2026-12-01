"""Money math lives here and only here. The model never touches it.

Everything is INTEGER PAISE. Floats are admitted at the door (a spoken rate
like 379.50), converted via Decimal, and never seen again.
Same-state (B2C walk-in = shop state) -> CGST + SGST halves; else IGST.

GST 2.0 (22 Sep 2025): slabs 0 / 5 / 18 / 40. Intra-state 18% = CGST 9%
+ SGST 9%, cut from the spoken bhav when tax_inclusive is on.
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


# GST 2.0 — 12% and 28% slabs are gone. Pad offers these; money still
# accepts any rate the owner types (manual).
GST_SLABS = (0.0, 5.0, 18.0, 40.0)

STATE_NAMES: dict[str, str] = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab",
    "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana", "07": "Delhi",
    "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam",
    "19": "West Bengal", "20": "Jharkhand", "21": "Odisha",
    "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra & Nagar Haveli", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman & Nicobar", "36": "Telangana",
    "37": "Andhra Pradesh", "38": "Ladakh",
}


def gstin_state(gstin: str) -> str:
    """First two of a GSTIN are the state code. Empty / junk → ''."""
    g = (gstin or "").strip().upper()
    if len(g) >= 2 and g[:2].isdigit():
        return g[:2]
    return ""


def supply_state(party_gstin: str = "", party_state: str = "",
                 shop_state: str = "07") -> str:
    """Place of supply for the stamp.

    B2B (party GSTIN) → GSTIN prefix.
    Else explicit `party_state` when caller passes a PoS override.
    Else shop state (B2C walk-in = intra-state CGST+SGST).
    """
    gs = gstin_state(party_gstin)
    if gs:
        return gs
    ps = (party_state or "").strip()
    if len(ps) >= 2 and ps[:2].isdigit():
        return ps[:2]
    return (shop_state or "07")


def state_label(code: str) -> str:
    c = (code or "07").strip()
    return f"{STATE_NAMES.get(c, 'India')} ({c})"


def half_label(gst_rate: float) -> str:
    """18 → '9'; 5 → '2.5' — pad/PDF CGST/SGST % text."""
    h = float(gst_rate) / 2.0
    if h == int(h):
        return str(int(h))
    return f"{h:g}"


def split_gst(taxable_paise: int, gst_rate: float,
              party_state_code: str, shop_state_code: str) -> tuple[int, int, int]:
    """Returns (cgst_paise, sgst_paise, igst_paise). An odd paisa goes to SGST."""
    tax = gst_on(taxable_paise, gst_rate)
    return split_collected(tax, party_state_code, shop_state_code)


def split_collected(gst_paise: int, party_state_code: str,
                    shop_state_code: str) -> tuple[int, int, int]:
    """Split a already-collected GST amount (inclusive identity)."""
    if (party_state_code or shop_state_code) == shop_state_code:
        cgst = gst_paise // 2
        return cgst, gst_paise - cgst, 0
    return 0, 0, gst_paise


def split_even_halves(taxable_paise: int, gst_rate: float,
                      party_state_code: str,
                      shop_state_code: str) -> tuple[int, int, int]:
    """CGST and SGST are the same ½-rate rounding. Leftover paisa is round-off.

    Exclusive `split_gst` still gives an odd paisa to SGST. Printed tax-inclusive
    invoices equalize the two halves so 9% + 9% match the tax summary.
    """
    if not gst_rate:
        return 0, 0, 0
    if (party_state_code or shop_state_code) == shop_state_code:
        half = float(gst_rate) / 2.0
        cgst = gst_on(taxable_paise, half)
        return cgst, cgst, 0
    return 0, 0, gst_on(taxable_paise, gst_rate)


def allocate_even_halves(line_taxables: list[int], gst_rate: float,
                         party_state_code: str,
                         shop_state_code: str) -> list[tuple[int, int, int]]:
    """Per-line even halves; last line absorbs group rounding so sums match."""
    out = [split_even_halves(t, gst_rate, party_state_code, shop_state_code)
           for t in line_taxables]
    if not out:
        return out
    target = split_even_halves(
        sum(line_taxables), gst_rate, party_state_code, shop_state_code)
    sum_c = sum(x[0] for x in out)
    sum_s = sum(x[1] for x in out)
    sum_i = sum(x[2] for x in out)
    lc, ls, li = out[-1]
    out[-1] = (lc + target[0] - sum_c, ls + target[1] - sum_s,
               li + target[2] - sum_i)
    return out


def integer_qty(qty: float) -> int | None:
    """Whole pieces (1, 3, 9) — not 1.5 kg. None if not a positive integer."""
    q = _d(qty)
    if q <= 0:
        return None
    if q == q.to_integral_value():
        return int(q)
    return None


def exclusive_from_inclusive(total_paise: int, gst_rate: float) -> int:
    """Reverse GST: printed Rate (Excl.) for one inclusive amount."""
    total = max(0, int(total_paise))
    if not gst_rate:
        return total
    return int(((_d(total) * 100) / (100 + _d(gst_rate)))
               .quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _identity_round_off(t: Totals) -> Totals:
    t.round_off_paise = t.grand_total_paise - (
        t.taxable_paise + t.cgst_paise + t.sgst_paise + t.igst_paise)
    return t


def totals_from_inclusive_lines(lines: list[tuple[int, int, float]],
                                party_state_code: str,
                                shop_state_code: str = "07") -> Totals:
    """(taxable_paise, line_total_paise, gst_rate). Taxable is already Rate×Qty.

    CGST/SGST are ½-rate of each GST slab's taxable total, so mixed 5%/18%
    does not take 9% of the whole bill. Round Off holds the leftover paisa.
    """
    t = Totals()
    by_rate: dict[float, int] = {}
    for taxable, total, rate in lines:
        t.taxable_paise += int(taxable)
        t.grand_total_paise += int(total)
        r = float(rate)
        by_rate[r] = by_rate.get(r, 0) + int(taxable)
    for rate, taxable in by_rate.items():
        cgst, sgst, igst = split_even_halves(
            taxable, rate, party_state_code, shop_state_code)
        t.cgst_paise += cgst
        t.sgst_paise += sgst
        t.igst_paise += igst
    return _identity_round_off(t)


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


# ------------------------------------------------------------- INCLUSIVE --
# Indian counter default: jo bhav bola, WAHI customer deta hai. GST usi
# bhav ke andar se nikalta hai (tax-inclusive pricing). Paper par sab
# dikhta hai: taxable, CGST, SGST/IGST, round off, grand — aur identity
# kabhi nahi tootti: taxable + gst + round_off == grand (integer paise).

def line_net_paise(qty: float, rate: float, discount_rupees: float = 0) -> int:
    """qty × rate minus chhoot, never below zero. Integer paise."""
    gross = line_taxable_paise(qty, rate)
    disc = to_paise(discount_rupees or 0)
    return max(0, gross - max(0, disc))


def inclusive_from_total(total_paise: int, gst_rate: float) -> tuple[int, int]:
    """(line_total_paise, taxable_paise) from already-net KUL."""
    total = max(0, int(total_paise))
    return total, exclusive_from_inclusive(total, gst_rate)


def inclusive_from_line(qty: float, rate: float, gst_rate: float,
                        discount_rupees: float = 0) -> tuple[int, int]:
    """(line_total_paise, taxable_paise). line_total = jo customer dega
    (qty × bola hua bhav − chhoot).

    Integer qty, no chhoot: exclusive unit is reversed from the unit
    inclusive rate, then taxable = unit × qty so printed Rate × Qty
    equals the tax-summary taxable (no leftover 1–2 paise).
    """
    disc = to_paise(discount_rupees or 0)
    n = integer_qty(qty)
    if n is not None and disc == 0:
        unit_incl = to_paise(rate)
        unit_excl = exclusive_from_inclusive(unit_incl, gst_rate)
        return unit_incl * n, unit_excl * n
    return inclusive_from_total(line_net_paise(qty, rate, discount_rupees),
                                gst_rate)


def totals_inclusive(lines: list[tuple[int, float]], party_state_code: str,
                     shop_state_code: str = "07") -> Totals:
    """lines: [(line_total_paise — jo customer dega, gst_rate), ...].
    KUL = lines ka jod. GST andar se. CGST = SGST; leftover paisa → Round Off.
    """
    return totals_from_inclusive_lines(
        [(exclusive_from_inclusive(int(total), float(rate)), int(total), float(rate))
         for total, rate in lines],
        party_state_code, shop_state_code)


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
