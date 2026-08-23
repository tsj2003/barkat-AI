"""The paper. An A4 trade invoice a party accepts on WhatsApp, not a US receipt.

Core Helvetica only (offline shop PC), so: Romanized Hindi labels and "Rs."
here — Devanagari lives on the counter screen where the browser owns fonts.
The raw spoken line is printed on the face so fights end.
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas as rl_canvas

from app import gst
from app.models import DraftOut
from app.settings import settings

INVOICE_DIR = Path(__file__).resolve().parent.parent / "invoices"

# Paper faces by kind. Receipts are PAVTI, purchases are OUR record of what
# we bought (never their tax invoice), payments/contra need no paper.
TITLES = {
    "sale": "TAX INVOICE",
    "return": "RETURN / CREDIT NOTE",
    "receipt": "PAVTI / RECEIPT",
    "purchase": "PURCHASE BILL / KHAREED",
    "purchase_return": "PURCHASE RETURN / KHAREED VAPAS",
}
PAY_LABELS = {
    "cash": "CASH BILL",
    "udhaar": "UDHAAR — KHATE PAR",
    "bank": "BANK TRANSFER",
}

INK = HexColor("#111111")
GREY = HexColor("#666666")
RED = HexColor("#B3261E")

M = 40  # margin


def _fmt(paise: int) -> str:
    rupees, p = divmod(abs(paise), 100)
    sign = "-" if paise < 0 else ""
    return f"{sign}{gst.indian_group(rupees)}.{p:02d}"


def _date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}-{m}-{y}"


def render(number: str, dated: str, draft: DraftOut) -> Path:
    from app import db, shop   # late import: stamp calls render inside its tx

    sh = shop.current(db.get_conn())
    INVOICE_DIR.mkdir(exist_ok=True)
    path = INVOICE_DIR / f"{number}.pdf"
    c = rl_canvas.Canvas(str(path), pagesize=A4)
    W, H = A4

    # ---- header --------------------------------------------------------
    y = H - 46
    c.setFont("Helvetica-Bold", 17)
    c.drawCentredString(W / 2, y, sh["legal_name"] or settings.junia_legal_name)
    y -= 14
    c.setFont("Helvetica", 8.5)
    sub = f"{sh['city'] or settings.junia_city} · State Code {sh['state_code'] or '07'}"
    if sh["phone"]:
        sub += f" · Ph: {sh['phone']}"
    sub += f" · GSTIN: {sh['gstin'] or '______________'}"
    c.drawCentredString(W / 2, y, sub)
    y -= 10
    c.setLineWidth(1.2)
    c.line(M, y, W - M, y)

    # ---- party block + document block -----------------------------------
    y -= 24
    c.setFont("Helvetica", 7.5)
    c.drawString(M, y, "BILL TO / PARTY")
    c.setFont("Helvetica-Bold", 13)
    c.drawString(M, y - 15, draft.party.name)
    c.setFont("Helvetica", 9)
    meta = []
    if draft.party.place:
        meta.append(draft.party.place)
    if draft.party.gstin:
        meta.append(f"GSTIN: {draft.party.gstin}")
    c.drawString(M, y - 27, " · ".join(meta))

    title = TITLES.get(draft.kind, "TAX INVOICE")
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(W - M, y, title)
    c.setFont("Courier-Bold", 11)
    c.drawRightString(W - M, y - 16, number)
    c.setFont("Helvetica", 9)
    c.drawRightString(W - M, y - 29, f"Date: {_date(dated)}")

    pay_text = PAY_LABELS.get(draft.pay_mode, draft.pay_mode.upper())
    c.setFillColor(RED if draft.pay_mode == "udhaar" else INK)
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(W - M, y - 44, pay_text)
    c.setFillColor(INK)

    # Rule 46(n): place of supply with State name/code — printed always, not
    # just for inter-State, because the CA sleeps better.
    pos_place = draft.party.place or sh["city"] or settings.junia_city
    if (draft.party.state_code or "07") == (sh["state_code"] or "07"):
        pos = f"Place of Supply: {pos_place} · State Code {sh['state_code'] or '07'}"
    else:
        pos = (f"Place of Supply: State Code {draft.party.state_code or '07'}"
               " · Inter-State")
    c.setFont("Helvetica", 8)
    c.drawString(M, y - 38, pos)

    # ---- items table (money slips get one bold rakam line instead) --------
    y -= 52
    if not draft.lines:
        rakam_label = {
            "receipt": "MILA", "payment": "DIYA", "contra": "RAKAM",
        }.get(draft.kind, "RAKAM")
        c.setFont("Helvetica-Bold", 14)
        c.drawString(M + 10, y - 16,
                     f"{rakam_label}: {_fmt(draft.totals.grand_total_paise)}")
        if draft.kind == "receipt":
            c.setFont("Helvetica-Oblique", 9)
            c.drawString(M + 10, y - 34, "Received with thanks / prapt hua.")
        y -= 44
    else:
        cols = [("Sr", 26), ("Particulars", None), ("HSN", 58),
                ("Qty", 64), ("Rate", 78), ("Amount", 92)]
        x_edges, x = [], W - M
        for _, w in reversed(cols):
            x_edges.append((x - (w or 0), x))
            x -= (w or 0)
        x_edges.reverse()

        head_h = 18
        c.setFillColor(HexColor("#ECE8DC"))
        c.rect(M, y - head_h, W - 2 * M, head_h, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 8.5)
        right_cols = {"Qty", "Rate", "Amount"}
        for (label, _), (x0, x1) in zip(cols, x_edges):
            if label in right_cols:
                c.drawRightString(x1 - 5, y - 13, label)
            else:
                c.drawString(x0 + 5, y - 13, label)
        y -= head_h

        row_h = 20
        for i, ln in enumerate(draft.lines, start=1):
            qty_txt = f"{ln.qty:g} {ln.sku.unit}".strip()
            rate_txt = _fmt(round(ln.rate * 100)) if ln.rate is not None else "?"
            vals = [str(i), ln.sku.name, ln.sku.hsn or "-", qty_txt,
                    rate_txt, _fmt(ln.taxable_paise)]   # GST lives in the breakup only
            for col_i, (v, (x0, x1)) in enumerate(zip(vals, x_edges)):
                right = col_i >= 3                       # Qty | Rate | Amount
                c.setFont("Helvetica-Bold" if right else "Helvetica", 9.5)
                if right:
                    c.drawRightString(x1 - 5, y - 14, v)
                else:
                    c.drawString(x0 + 5, y - 14, v)
            c.setLineWidth(0.4)
            c.setStrokeColor(HexColor("#BBBBBB"))
            c.line(M, y - row_h + 6, W - M, y - row_h + 6)
            c.setStrokeColor(INK)
            y -= row_h

    # ---- totals ----------------------------------------------------------
    y -= 8
    ty = y
    rows: list[tuple[str, int]] = (
        [] if not draft.lines else [("Taxable", draft.totals.taxable_paise)])
    by_rate: dict[float, list[int]] = {}
    for ln in draft.lines:
        if ln.rate is None:
            continue
        cg, sg, ig = gst.split_gst(ln.taxable_paise, ln.sku.gst_rate,
                                   draft.party.state_code or "07",
                                   sh["state_code"] or "07")
        acc = by_rate.setdefault(ln.sku.gst_rate, [0, 0, 0])
        acc[0] += cg
        acc[1] += sg
        acc[2] += ig
    for rate in sorted(by_rate):
        cg, sg, ig = by_rate[rate]
        half = f"{rate / 2:g}%"
        if ig:
            rows.append((f"IGST @ {rate:g}%", ig))
        else:
            rows.append((f"CGST @ {half}", cg))
            rows.append((f"SGST @ {half}", sg))
    if draft.lines:
        rows.append(("Round Off", draft.totals.round_off_paise))

    c.setFont("Helvetica", 9.5)
    for label, amount in rows:
        c.drawRightString(W - M - 100, ty - 12, label)
        c.drawRightString(W - M, ty - 12, _fmt(amount))
        ty -= 15
    c.setLineWidth(1.4)
    c.rect(W - M - 230, ty - 22, 230, 24)
    c.setFont("Helvetica-Bold", 11.5)
    c.drawRightString(W - M - 100, ty - 15, "GRAND TOTAL / KUL")
    c.drawRightString(W - M - 8, ty - 15, _fmt(draft.totals.grand_total_paise))

    words_y = min(y - 16, ty - 34)
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(M, words_y, gst.amount_in_words(draft.totals.grand_total_paise))

    # ---- the face-saving footer -------------------------------------------
    fy = 92
    c.setLineWidth(0.8)
    c.line(M, fy + 40, W - M, fy + 40)
    # Rule 46(q): signature block, right side of the same rule.
    c.setFont("Helvetica", 8)
    c.drawRightString(W - M, fy + 34, f"For {settings.junia_legal_name}")
    c.setFont("Helvetica", 7.5)
    c.drawRightString(W - M, fy + 4, "Authorised Signatory")
    c.setFont("Helvetica", 7.2)
    c.drawString(
        M, fy + 28,
        "Stamped from a spoken sauda; confirmed by a human before issue "
        "(HAAN). Raw line printed on the face so fights end:",
    )
    c.setFont("Helvetica-Oblique", 8.2)
    c.drawString(M, fy + 17, f'"{draft.spoken}"')
    if draft.kind == "return":
        c.setFillColor(RED)
        c.setFont("Helvetica-Bold", 8.2)
        c.drawString(M, fy + 6, "Return: khata CREDIT hua hai.")
        c.setFillColor(INK)

    c.setTitle(number)
    c.showPage()
    c.save()
    return path
