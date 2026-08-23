from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


TWOPLACE = Decimal("0.01")


def money(value: float | int | str | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(TWOPLACE, rounding=ROUND_HALF_UP)


def line_amounts(qty: float, rate: float, gst_rate: float) -> tuple[Decimal, Decimal, Decimal]:
    taxable = money(Decimal(str(qty)) * Decimal(str(rate)))
    gst_amount = money(taxable * Decimal(str(gst_rate)) / Decimal("100"))
    return taxable, gst_amount, money(taxable + gst_amount)


def gst_split(gst_amount: Decimal, intra_state: bool) -> tuple[Decimal, Decimal, Decimal]:
    """Return (cgst, sgst, igst)."""
    if intra_state:
        half = money(gst_amount / 2)
        # Keep the leftover paisa on SGST so halves sum to gst_amount.
        return half, money(gst_amount - half), money(0)
    return money(0), money(0), money(gst_amount)


def is_intra_delhi(party_place: str, shop_state_code: str = "07") -> bool:
    place = (party_place or "").strip().lower()
    if shop_state_code != "07":
        return False
    if not place:
        return True
    return place in {"delhi", "new delhi", "ncr", "dl"}
