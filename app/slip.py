"""58 mm counter slip. Totals are copied off the stamped bill.

ESC/POS text is ASCII (Rs) because cheap 58 mm heads garble ₹.
The JSON preview keeps integer paise so the screen can format rupees.
"""
from __future__ import annotations

from app import payments, shop as shop_mod, stamping
from app.models import SlipLineOut, SlipOut
from app.pdf import UPI_KINDS, upi_payload

_WIDTH = 32


def _rs(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    rupees = abs(paise) // 100
    paisa = abs(paise) % 100
    return f"{sign}Rs {rupees}.{paisa:02d}"


def _ascii(text: str) -> str:
    return (text or "").encode("ascii", "replace").decode("ascii")


def _row(label: str, value: str) -> str:
    label = _ascii(label)[:18]
    value = _ascii(value)
    gap = _WIDTH - len(label) - len(value)
    if gap < 1:
        return f"{label}\n{value:>{_WIDTH}}"
    return label + (" " * gap) + value


def view(instrument_id: int) -> SlipOut:
    bill = stamping.get_bill(instrument_id)
    sh = shop_mod.current()
    draft = bill.draft
    totals = draft.totals
    upi = ""
    upi_id = (sh["upi_id"] if "upi_id" in sh.keys() else "") or ""
    if draft.kind in UPI_KINDS and "@" in upi_id:
        upi = upi_payload(sh, bill.number, bill.grand_total_paise)
    slug = ((sh["slug"] if "slug" in sh.keys() else "") or "").strip() or "junia"
    status = "none"
    if upi:
        status = payments.ensure_pending(
            bill.instrument_id, bill.number, slug,
            bill.grand_total_paise, upi,
        )
    lines = [
        SlipLineOut(
            name=ln.sku.name or ln.raw_name or "Item",
            qty=str(ln.qty),
            amount_paise=ln.line_total_paise,
        )
        for ln in draft.lines
    ]
    shop_name = (sh["legal_name"] if "legal_name" in sh.keys() else "") or ""
    return SlipOut(
        instrument_id=bill.instrument_id,
        number=bill.number,
        dated=bill.dated,
        shop_name=shop_name,
        pay_mode=bill.pay_mode,
        lines=lines,
        taxable_paise=totals.taxable_paise,
        cgst_paise=totals.cgst_paise,
        sgst_paise=totals.sgst_paise,
        igst_paise=totals.igst_paise,
        round_off_paise=totals.round_off_paise,
        grand_total_paise=bill.grand_total_paise,
        upi_uri=upi,
        payment_status=status,
        payment_confirmed=status == "paid",
    )


def encode(slip: SlipOut) -> bytes:
    """ESC/POS for a 58 mm, 32-column head. Ends with a partial cut."""
    out: list[str] = []
    out.append(_ascii(slip.shop_name or "Barkat")[:_WIDTH])
    out.append(_ascii(slip.number))
    out.append(_ascii(slip.dated))
    out.append("-" * _WIDTH)
    for ln in slip.lines:
        name = _ascii(ln.name)[:_WIDTH]
        out.append(name)
        out.append(_row(f"x {ln.qty}", _rs(ln.amount_paise)))
    out.append("-" * _WIDTH)
    out.append(_row("Taxable", _rs(slip.taxable_paise)))
    if slip.cgst_paise:
        out.append(_row("CGST", _rs(slip.cgst_paise)))
    if slip.sgst_paise:
        out.append(_row("SGST", _rs(slip.sgst_paise)))
    if slip.igst_paise:
        out.append(_row("IGST", _rs(slip.igst_paise)))
    if slip.round_off_paise:
        out.append(_row("Round off", _rs(slip.round_off_paise)))
    out.append(_row("TOTAL", _rs(slip.grand_total_paise)))
    out.append(_ascii(slip.pay_mode))
    if slip.upi_uri:
        out.append("UPI — customer pays")
        out.append(_rs(slip.grand_total_paise))
        # Printers wrap long URIs; keep the amount on its own line above.
        out.append(_ascii(slip.upi_uri)[:180])
        if not slip.payment_confirmed:
            out.append("Not confirmed by Barkat")
    out.append("Barkat")
    body = "\n".join(out) + "\n\n\n"
    return (
        b"\x1b\x40"          # init
        b"\x1b\x61\x00"      # left
        b"\x1b\x45\x01"      # bold
        + body.encode("ascii", "replace")
        + b"\x1b\x45\x00"
        + b"\x1d\x56\x00"    # partial cut
    )
