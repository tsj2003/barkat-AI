"""The paper — GST trade invoice a party accepts on WhatsApp.

Formats (shop.invoice_paper):
  a4_classic   — myBillBook-style A4 tax invoice (default)
  thermal_3inch — ~80mm thermal receipt strip

Core Helvetica only (offline shop PC). Devanagari lives on the counter.
Never invent IRN / signed government QR. UPI payment QR is separate.
"""
from __future__ import annotations

import io
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from urllib.parse import urlencode

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas as rl_canvas

import segno  # QR ZAROORI — import fail = stamp fail

from app import gst
from app.models import DraftOut
from app.settings import settings

INVOICE_DIR = Path(__file__).resolve().parent.parent / "invoices"

UPI_KINDS = ("sale", "receipt")
BOL_GROWTH_FOOTER = "Made with Barkat — Voice-first Business OS for Indian Businesses"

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
    "bank": "UPI / BANK",
}

# New Bill "Cash" chip embeds this in notes so PDF can show CASH BILL;
# blank payment selection leaves it out (cash bookkeeping, no banner).
PAY_MARK_CASH = "[pay:cash]"

# A4 multi-page: keep items above this Y on continuation pages.
_A4_Y_CONTINUE = 72.0
# Need this much free space before drawing totals + seal footer.
_A4_Y_TOTALS_NEED = 240.0


def _pay_banner(draft: DraftOut) -> str | None:
    """Payment label on paper. Blank New Bill selection → no banner."""
    pm = draft.pay_mode or ""
    if pm == "udhaar":
        return PAY_LABELS["udhaar"]
    if pm == "bank":
        return PAY_LABELS["bank"]
    if pm == "cash" and PAY_MARK_CASH in (draft.notes or ""):
        return PAY_LABELS["cash"]
    return None


INK = HexColor("#111111")
GREY = HexColor("#666666")
SN_GREY = HexColor("#555555")  # item pe S/N — pehle bahut halka tha, dikhta nahi tha
RED = HexColor("#B3261E")
GOLD = HexColor("#C5A059")
GOLD_LIGHT = HexColor("#ECE8DC")
RULE = HexColor("#999999")

M = 40  # A4 margin
THERMAL_W = 226.77  # 80mm
_QR_SIDE = 80
_QR_SIDE_T = 64

DEFAULT_TERMS = (
    "1. Goods once sold, no return.\n"
    "2. Interest @18% p.a. on overdue udhaar.\n"
    "3. Subject to {city} jurisdiction.\n"
    "{paper}"
)


def _serials_per_line(draft: DraftOut) -> list[list[str]]:
    """Har line ka S/N usi line pe.

    Prefer DraftLine.serials (New Bill pad). Warna draft.serials pool:
    serial-track pe qty; baaki named lines pe order me baanto — sab pehli
    line pe dump mat karo.
    """
    per_line = [
        [(s or "").strip() for s in (getattr(ln, "serials", None) or [])
         if (s or "").strip()]
        for ln in draft.lines
    ]
    if any(per_line):
        return per_line

    pool = [(s or "").strip() for s in (draft.serials or []) if (s or "").strip()]
    assigned: list[list[str]] = [[] for _ in draft.lines]
    for i, ln in enumerate(draft.lines):
        if (ln.sku.track or "") == "serial" and ln.qty:
            n = max(int(abs(ln.qty)), 0)
            assigned[i] = pool[:n]
            pool = pool[n:]
    if not pool:
        return assigned

    named = [
        i for i, ln in enumerate(draft.lines)
        if (ln.sku.name or ln.raw_name or "").strip()
    ]
    if not named:
        if assigned:
            assigned[0].extend(pool)
        return assigned

    # Ek hi named line (stock_in / voice) → saare serials usi pe.
    if len(named) == 1:
        assigned[named[0]].extend(pool)
        return assigned

    # Kai lines: pehle khali lines pe 1-1, baaki aakhri named pe.
    for i in named:
        if not pool:
            break
        if assigned[i]:
            continue
        assigned[i].append(pool.pop(0))
    if pool:
        assigned[named[-1]].extend(pool)
    return assigned


def _fmt(paise: int) -> str:
    rupees, p = divmod(abs(paise), 100)
    sign = "-" if paise < 0 else ""
    return f"{sign}{gst.indian_group(rupees)}.{p:02d}"


def _paper_rate_paise(ln, draft: DraftOut) -> int | None:
    """Unit rate printed on the invoice.

    GST-inclusive line: pre-GST (taxable ÷ qty). Amount stays what the
    customer pays. Exclusive / kachcha: the entered rate.
    """
    if ln.rate is None:
        return None
    qty = float(ln.qty or 0)
    gst_rate = float(getattr(ln.sku, "gst_rate", 0) or 0)
    inclusive = bool(getattr(draft, "tax_inclusive", True))
    gst_bill = bool(getattr(draft, "gst_bill", True))
    if gst_bill and inclusive and gst_rate > 0 and qty:
        taxable = int(getattr(ln, "taxable_paise", 0) or 0)
        if taxable <= 0:
            _tot, taxable = gst.inclusive_from_line(
                qty, float(ln.rate), gst_rate,
                float(getattr(ln, "discount", 0) or 0))
        unit = (Decimal(taxable) / Decimal(str(qty))).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP)
        return int(unit)
    return int(round(float(ln.rate) * 100))


def _ship_fields(draft: DraftOut) -> tuple[str, str]:
    """SHIP TO name + address. Same-as-bill copies the full BILL TO block."""
    ship_same = bool(getattr(draft, "ship_same_as_bill", True))
    ship_name = (getattr(draft, "ship_name", "") or "").strip()
    ship_place = (getattr(draft, "ship_place", "") or "").strip()
    bill_name = party_display_name(draft.party, 34)
    bill_place = (draft.party.place or "").strip()
    if ship_same or (not ship_name and not ship_place):
        return bill_name, bill_place
    return (ship_name or bill_name), ship_place


def _date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}-{m}-{y}"


def _shop_get(sh, key: str, default=""):
    try:
        v = sh[key]
        return default if v is None else v
    except (KeyError, IndexError, TypeError):
        return default


def display_invoice_number(number: str) -> str:
    """A1-2026 → A1 for the paper face; vouchers keep full string."""
    s = (number or "").strip()
    if "-" in s:
        head, tail = s.rsplit("-", 1)
        if tail.isdigit() and len(tail) == 4 and head and head[0].isalpha():
            return head
    return s


def party_display_name(party, max_len: int = 34) -> str:
    """Salutation + name for BILL TO / SHIP TO (e.g. 'Dr. Sharma')."""
    sal = (getattr(party, "salutation", None) or "").strip()
    name = (getattr(party, "name", None) or "").strip()
    if sal and name:
        # Avoid "Mr. Mr Sharma" if name already starts with salutation
        low = name.lower()
        if not low.startswith(sal.lower().rstrip(".")):
            full = f"{sal} {name}"
        else:
            full = name
    else:
        full = name or sal
    return full[:max_len]


def _a4_border(c, W: float, H: float) -> None:
    c.setLineWidth(1.4)
    c.setStrokeColor(GOLD)
    c.rect(M - 14, 22, W - 2 * (M - 14), H - 44, stroke=1, fill=0)
    c.setStrokeColor(INK)


def _a4_cols(W: float):
    cols = [("No.", 26), ("Items", 0), ("HSN", 44),
            ("Qty", 52), ("Rate", 68), ("Tax%", 34), ("Amount", 70)]
    fixed = sum(w for _, w in cols if w)
    desc_w = (W - 2 * M) - fixed
    xs, x = {}, M
    for label, w in cols:
        xs[label] = (x, x + (w or desc_w))
        x += (w or desc_w)
    return cols, xs


def _a4_draw_table_head(c, y: float, cols, xs, head_h: float = 16,
                        aliases: dict | None = None) -> float:
    aliases = aliases or {}
    c.setFillColor(GOLD)
    c.rect(M, y - head_h, xs[cols[-1][0]][1] - M, head_h, stroke=0, fill=1)
    c.setFillColor(HexColor("#FFFFFF"))
    right_cols = {"Qty", "Rate", "Amount", "No.", "Tax%"}
    for label, _ in cols:
        shown = aliases.get(label, label)
        c.setFont("Helvetica-Bold", 7 if len(shown) > 6 else 8)
        x0, x1 = xs[label]
        if label in right_cols:
            c.drawRightString(x1 - 4, y - 11, shown)
        else:
            c.drawString(x0 + 4, y - 11, shown)
    c.setFillColor(INK)
    return y - head_h


def _a4_close_table(c, table_top: float, table_bottom: float,
                    cols, xs, head_h: float = 16) -> None:
    c.setLineWidth(0.7)
    c.setStrokeColor(RULE)
    c.rect(M, table_bottom, xs[cols[-1][0]][1] - M, table_top - table_bottom,
           stroke=1, fill=0)
    for label, _w in cols[:-1]:
        xb = xs[label][1]
        c.line(xb, table_bottom, xb, table_top)
    c.line(M, table_top - head_h, xs[cols[-1][0]][1], table_top - head_h)
    c.setStrokeColor(INK)


def _a4_continue_banner(c, W: float, y: float, page_no: int) -> None:
    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(GREY)
    c.drawCentredString(W / 2, y, f"Continued on next page…  ·  Page {page_no}")
    c.setFillColor(INK)


def _a4_cont_header(c, W: float, H: float, number: str, dated: str,
                    legal: str, page_no: int) -> float:
    """Compact header for page 2+ — invoice identity without full shop block."""
    _a4_border(c, W, H)
    y = H - 36
    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(HexColor("#8B6914"))
    c.drawString(M, y, legal[:40])
    c.setFillColor(INK)
    c.setFont("Helvetica", 8)
    c.drawRightString(W - M, y, f"Page {page_no}")
    y -= 14
    c.setFont("Courier-Bold", 10)
    c.drawString(M, y, display_invoice_number(number))
    c.setFont("Helvetica", 8)
    c.drawRightString(W - M, y, f"Date: {_date(dated)}")
    y -= 8
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.0)
    c.line(M, y, W - M, y)
    c.setStrokeColor(INK)
    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(GREY)
    c.drawString(M, y - 12, "TAX INVOICE (continued)")
    c.setFillColor(INK)
    return y - 28


def _draw_growth_footer(c, page_w: float, y: float = 8.0) -> None:
    """Viral free-billing line — not an ad. Grey 7pt, bottom-right both papers."""
    c.setFont("Helvetica", 7)
    c.setFillColor(GREY)
    c.drawRightString(page_w - 14, y, BOL_GROWTH_FOOTER)
    c.setFillColor(INK)


def _paper_of(sh) -> str:
    p = str(_shop_get(sh, "invoice_paper", "a4_classic") or "a4_classic").lower()
    return p if p in ("a4_classic", "thermal_3inch") else "a4_classic"


def _doc_title(draft: DraftOut) -> str:
    title = TITLES.get(draft.kind, "TAX INVOICE")
    if draft.kind == "sale" and not draft.gst_bill:
        return "BILL"
    return title


def _terms_lines(sh, draft: DraftOut) -> list[str]:
    city_j = (_shop_get(sh, "city") or settings.junia_city or "Delhi")
    paper = ("Computer generated tax invoice." if draft.gst_bill
             else "Computer generated bill. This is not a GST tax invoice.")
    raw = (_shop_get(sh, "invoice_terms") or "").strip()
    if not raw:
        raw = DEFAULT_TERMS.format(city=city_j, paper=paper)
    else:
        raw = raw.replace("{city}", city_j).replace("{paper}", paper)
    return [ln.strip() for ln in raw.splitlines() if ln.strip()][:8]


def _has_bank(sh) -> bool:
    return bool(
        (_shop_get(sh, "bank_name") or "").strip()
        or (_shop_get(sh, "bank_account_no") or "").strip()
        or (_shop_get(sh, "bank_ifsc") or "").strip()
    )


def _account_line(sh) -> str:
    """A/C line using Indian bank abbreviations: CA / CC / SB A/c."""
    from app.shop import normalize_account_type
    ac = (_shop_get(sh, "bank_account_no") or "").strip()
    if not ac:
        return ""
    kind = normalize_account_type(_shop_get(sh, "bank_account_type"))
    prefix = {"ca": "CA A/C", "cc": "CC A/C", "sb": "SB A/C"}.get(kind)
    if prefix:
        return f"{prefix}: {ac}"
    return f"A/C: {ac}"


def _wrap(text: str, font: str, size: float, width: float,
          max_lines: int = 4) -> list[str]:
    """Word-wrap for invoice paper. Never silently slice mid-word."""
    raw = (text or "").strip()
    if not raw or width <= 12:
        return []
    lines = simpleSplit(raw, font, size, width)
    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    last = (kept[-1] or "").rstrip()
    if last and not last.endswith("…"):
        kept[-1] = (last[:-1] if len(last) > 1 else last) + "…"
    return kept


def _show_received(draft: DraftOut) -> bool:
    """Received / Balance Due only when payment is explicit (not blank chip)."""
    if draft.kind not in ("sale", "purchase"):
        return False
    pm = draft.pay_mode or ""
    if pm in ("udhaar", "bank"):
        return True
    return pm == "cash" and PAY_MARK_CASH in (draft.notes or "")


def _has_upi(sh) -> bool:
    return bool(
        (_shop_get(sh, "upi_id") or "").strip()
        or ((_shop_get(sh, "upi_qr_path") or "").strip()
            and Path(_shop_get(sh, "upi_qr_path") or "").exists())
    )


def _draw_right_wrapped(c, x_right: float, y: float, lines: list[str],
                        step: float = 10) -> float:
    """Right-aligned block; returns y after the last line."""
    for line in lines:
        c.drawRightString(x_right, y, line)
        y -= step
    return y


def _hsn_agg(draft: DraftOut) -> dict[tuple, dict]:
    agg: dict[tuple, dict] = {}
    for ln in draft.lines:
        key = (ln.sku.hsn or "—", float(ln.sku.gst_rate))
        a = agg.setdefault(key, {"hsn": key[0], "rate": key[1],
                                 "taxable": 0, "cgst": 0, "sgst": 0, "igst": 0})
        a["taxable"] += ln.taxable_paise
    igst_bill = bool(draft.totals.igst_paise)
    for a in agg.values():
        if igst_bill:
            a["igst"] = gst.gst_on(a["taxable"], a["rate"])
            a["cgst"] = a["sgst"] = 0
        else:
            half = float(a["rate"]) / 2.0
            a["cgst"] = gst.gst_on(a["taxable"], half)
            a["sgst"] = a["cgst"]
            a["igst"] = 0
    return agg


def _totals_rows(draft: DraftOut) -> list[tuple[str, int]]:
    t = draft.totals
    rates = {float(ln.sku.gst_rate) for ln in draft.lines if ln.rate is not None}
    one_rate = next(iter(rates)) if len(rates) == 1 else None
    half = gst.half_label(one_rate) if one_rate is not None else None
    rows: list[tuple[str, int]] = [("Taxable Value", t.taxable_paise)]
    if t.igst_paise:
        ig_l = f"IGST {one_rate:g}%" if one_rate is not None else "IGST"
        rows.append((ig_l, t.igst_paise))
    else:
        if t.cgst_paise:
            rows.append((f"CGST {half}%" if half else "CGST", t.cgst_paise))
        if t.sgst_paise:
            rows.append((f"SGST {half}%" if half else "SGST", t.sgst_paise))
    if t.round_off_paise:
        rows.append(("Round Off", t.round_off_paise))
    return rows


def _received_balance(draft: DraftOut) -> tuple[int, int, str]:
    grand = draft.totals.grand_total_paise
    received = draft.paid_paise if draft.paid_paise else (
        grand if draft.pay_mode in ("cash", "bank") else 0)
    balance = grand - received
    recv_lbl = "Received"
    if received:
        recv_lbl = ("Received (UPI / Bank)" if draft.paid_mode == "bank"
                    else "Received (Cash)")
    return received, balance, recv_lbl


def _imported_compliance(number: str) -> dict:
    empty = {"irn": "", "ack_no": "", "ack_date": "", "ewb_number": ""}
    try:
        from app import db
        inst = db.get_conn().execute(
            "SELECT id FROM instruments WHERE number = ?", (number,)
        ).fetchone()
        if not inst:
            return empty
        row = db.get_conn().execute(
            "SELECT irn, ack_no, ack_date, ewb_number FROM external_compliance"
            " WHERE instrument_id = ?", (inst["id"],)
        ).fetchone()
        if not row:
            return empty
        return {"irn": row["irn"] or "", "ack_no": row["ack_no"] or "",
                "ack_date": row["ack_date"] or "",
                "ewb_number": row["ewb_number"] or ""}
    except Exception:  # noqa: BLE001
        return empty


def _draw_imported_irn_line(c: rl_canvas.Canvas, number: str,
                            x: float = M, y: float = 28) -> None:
    ext = _imported_compliance(number)
    bits = []
    if ext["irn"]:
        bits.append(f"IRN: {ext['irn'][:40]} (Portal/CA se, Bol nahi)")
        if ext["ack_no"]:
            bits.append(f"Ack {ext['ack_no']}")
    if ext["ewb_number"]:
        bits.append(f"EWB No: {ext['ewb_number']} (Portal/CA se, Bol nahi)")
    if not bits:
        return
    c.setFont("Helvetica", 7)
    c.setFillColor(GREY)
    c.drawString(x, y, " · ".join(bits))
    c.setFillColor(INK)


def signed_qr_png(payload: str) -> bytes:
    """QR of an IRP SignedQR string. Empty payload is not a government QR."""
    payload = (payload or "").strip()
    if len(payload) < 8:
        raise ValueError("signed QR empty")
    qr = segno.make(payload, error="l")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=4, border=1)
    return buf.getvalue()


def annotate_imported_irn(pdf_web_path: str, irn: str, ack_no: str = "",
                          ack_date: str = "", ewb_number: str = "",
                          signed_qr: str = "", origin: str = "") -> None:
    """Pehle se chhapa bill — IRN line chipkao. QR sirf IRP ke signed string se."""
    if not pdf_web_path or not (irn or ewb_number):
        return
    name = Path(pdf_web_path).name
    slug = Path(pdf_web_path).parts[-2] if "/" in pdf_web_path else "junia"
    path = INVOICE_DIR / slug / name
    if not path.exists():
        path = INVOICE_DIR / name
    if not path.exists():
        return
    from pypdf import PdfReader, PdfWriter
    try:
        base = PdfReader(str(path))
        page0 = base.pages[0]
        pw = float(page0.mediabox.width)
        ph = float(page0.mediabox.height)
    except Exception:  # noqa: BLE001
        return
    overlay = io.BytesIO()
    oc = rl_canvas.Canvas(overlay, pagesize=(pw, ph))
    oc.setFont("Helvetica", 7)
    oc.setFillColor(GREY)
    who = "IRP" if origin == "irp_provider" else "Portal/CA se, Bol nahi"
    bits = []
    if irn:
        bits.append(f"IRN: {irn[:40]} ({who})")
        if ack_no:
            bits.append(f"Ack {ack_no}")
        if ack_date:
            bits.append(ack_date)
    if ewb_number:
        bits.append(f"EWB No: {ewb_number} ({who})")
    if not bits and not (origin == "irp_provider" and signed_qr):
        return
    margin = 12 if pw < 300 else M
    if origin == "irp_provider" and (signed_qr or "").strip():
        try:
            from reportlab.lib.utils import ImageReader
            png = signed_qr_png(signed_qr)
            size = 48 if pw < 300 else 72
            oc.drawImage(
                ImageReader(io.BytesIO(png)),
                pw - margin - size, 28, width=size, height=size, mask="auto",
            )
            oc.setFont("Helvetica", 6)
            oc.setFillColor(GREY)
            oc.drawRightString(pw - margin, 20, "IRP signed QR")
            oc.setFont("Helvetica", 7)
        except Exception:  # noqa: BLE001 — text IRN remains; no invented QR
            pass
    if bits:
        oc.drawString(margin, 18, " · ".join(bits)[:180])
    oc.save()
    overlay.seek(0)
    try:
        stamp = PdfReader(overlay)
        out = PdfWriter()
        page = base.pages[0]
        page.merge_page(stamp.pages[0])
        out.add_page(page)
        for p in base.pages[1:]:
            out.add_page(p)
        with path.open("wb") as f:
            out.write(f)
    except Exception:  # noqa: BLE001
        pass


def web_url(slug: str, number: str) -> str:
    return f"/invoices/{slug}/{number}.pdf"


def upi_payload(sh, number: str, total_paise: int) -> str:
    return "upi://pay?" + urlencode({
        "pa": (_shop_get(sh, "upi_id") or "").strip(),
        "pn": (_shop_get(sh, "legal_name") or settings.junia_legal_name)[:40],
        "am": f"{Decimal(total_paise) / 100:.2f}",
        "cu": "INR",
        "tn": number[:50],
    })


def upi_qr_png(pa: str, pn: str = "Shop", *, amount_paise: int | None = None,
               note: str = "") -> bytes:
    """Same UPI QR the bill uses — PNG bytes for preview / PDF."""
    pa = (pa or "").strip()
    if not pa or "@" not in pa:
        raise ValueError("valid UPI ID chahiye (jaise naam@upi)")
    q: dict[str, str] = {"pa": pa, "pn": (pn or "Shop")[:40], "cu": "INR"}
    if amount_paise is not None and amount_paise > 0:
        q["am"] = f"{Decimal(amount_paise) / 100:.2f}"
    if note:
        q["tn"] = note[:50]
    payload = "upi://pay?" + urlencode(q)
    qr = segno.make(payload, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=8, border=2)
    return buf.getvalue()


def _draw_upi_qr(c: rl_canvas.Canvas, sh, number: str, total_paise: int,
                 *, page_w: float, x0: float | None = None, y0: float = 34,
                 side: float = _QR_SIDE) -> None:
    from reportlab.lib.utils import ImageReader

    upi = (_shop_get(sh, "upi_id") or "").strip()
    qr_photo = (_shop_get(sh, "upi_qr_path") or "").strip()
    if x0 is None:
        x0 = page_w - (M if page_w > 300 else 12) - side
    caption = ""
    if upi:
        buf = io.BytesIO(upi_qr_png(
            upi,
            pn=(_shop_get(sh, "legal_name") or settings.junia_legal_name),
            amount_paise=total_paise,
            note=number,
        ))
        img = ImageReader(buf)
        caption = upi
    elif qr_photo and Path(qr_photo).exists():
        try:
            img = ImageReader(qr_photo)
        except Exception:  # noqa: BLE001
            return
        caption = "business QR"
    else:
        return
    c.drawImage(img, x0, y0, width=side, height=side,
                preserveAspectRatio=True, mask="auto")
    c.setFillColor(GREY)
    c.setFont("Helvetica-Bold", 6.5 if side < 70 else 7.5)
    c.drawCentredString(x0 + side / 2, y0 + side + 5, "SCAN & PAY · UPI")
    c.setFont("Courier", 6 if side < 70 else 7.5)
    c.drawCentredString(x0 + side / 2, y0 - 9, caption[:28])
    c.setFillColor(INK)


# ================================================================= A4 classic


def render_a4_classic(number: str, dated: str, draft: DraftOut,
                      sh, path: Path) -> Path:
    c = rl_canvas.Canvas(str(path), pagesize=A4)
    W, H = A4

    c.setLineWidth(1.4)
    c.setStrokeColor(GOLD)
    c.rect(M - 14, 22, W - 2 * (M - 14), H - 44, stroke=1, fill=0)
    c.setStrokeColor(INK)

    legal = _shop_get(sh, "legal_name") or settings.junia_legal_name
    city_line = ", ".join(x for x in (
        _shop_get(sh, "city") or settings.junia_city,
        (_shop_get(sh, "pincode") or "")) if x) + " India"

    logo_path = _shop_get(sh, "logo_path") or ""
    if logo_path and Path(logo_path).exists():
        try:
            from reportlab.lib.utils import ImageReader
            c.drawImage(ImageReader(logo_path), W - M - 64, H - 100,
                        width=64, height=64, preserveAspectRatio=True,
                        mask="auto")
        except Exception:  # noqa: BLE001
            pass

    y = H - 40
    c.setFont("Helvetica-Bold", 16)
    c.setFillColor(HexColor("#8B6914"))
    c.drawString(M, y, legal)
    c.setFillColor(INK)
    y -= 13
    c.setFont("Helvetica", 8.5)
    trade = _shop_get(sh, "trade_name") or ""
    if trade and trade != legal:
        c.drawString(M, y, f"Trading as: {trade}")
        y -= 11
    for line in (_shop_get(sh, "address1"), _shop_get(sh, "address2")):
        if line:
            c.drawString(M, y, line)
            y -= 11
    c.drawString(M, y, city_line)
    y -= 11
    contact = " · ".join(x for x in (
        f"Mobile: {_shop_get(sh, 'phone')}" if _shop_get(sh, "phone") else "",
        f"Email: {_shop_get(sh, 'email')}" if _shop_get(sh, "email") else "") if x)
    if contact:
        c.drawString(M, y, contact)
        y -= 11
    c.setFont("Helvetica-Bold", 9)
    pan = _shop_get(sh, "pan") or ""
    c.drawString(M, y, f"GSTIN: {_shop_get(sh, 'gstin') or '______________'}"
                 + (f"   ·   PAN: {pan}" if pan else ""))
    y -= 11
    shop_st = _shop_get(sh, "state_code") or "07"
    c.setFont("Helvetica", 8.5)
    c.drawString(M, y, f"State: {gst.state_label(shop_st)}")
    y -= 10
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.2)
    c.line(M, y, W - M, y)
    c.setStrokeColor(INK)

    y -= 22
    meta_x = W - M
    c.setFont("Helvetica-Bold", 13)
    title = _doc_title(draft)
    c.drawRightString(meta_x, y, title)
    c.setFont("Courier-Bold", 11)
    c.drawRightString(meta_x, y - 16, display_invoice_number(number))
    c.setFont("Helvetica", 8.5)
    c.drawRightString(meta_x, y - 29, f"Invoice Date: {_date(dated)}")
    pos_place = _shop_get(sh, "city") or settings.junia_city
    party_st = gst.supply_state(
        draft.party.gstin, draft.party.state_code, shop_st)
    intra = party_st == shop_st
    if intra:
        pos = f"Place of Supply: {gst.state_label(party_st)}"
        if pos_place:
            pos += f" · {pos_place}"
    else:
        pos = f"Place of Supply: {gst.state_label(party_st)} · Inter-State"
    c.drawRightString(meta_x, y - 41, pos)
    c.drawRightString(meta_x, y - 53, "Reverse Charge: No")

    # BILL TO + SHIP TO. Same-as-bill copies the full billing address —
    # never a city/state stub.
    ship_name, ship_place = _ship_fields(draft)
    place = (draft.party.place or "").strip()

    c.setFont("Helvetica", 7.5)
    c.drawString(M, y, "BILL TO")
    c.drawString(M + 210, y, "SHIP TO")
    c.setFont("Helvetica-Bold", 11)
    c.drawString(M, y - 14, party_display_name(draft.party, 28))
    c.drawString(M + 210, y - 14, (ship_name or party_display_name(draft.party, 28))[:28])
    c.setFont("Helvetica", 8)
    yy = y - 26
    col_w = 196.0
    place_lines = _wrap(place, "Helvetica", 8, col_w, 4)
    ship_lines = _wrap(ship_place, "Helvetica", 8, col_w, 4)
    addr_rows = max(len(place_lines), len(ship_lines), 1)
    for i in range(addr_rows):
        if i < len(place_lines):
            c.drawString(M, yy, place_lines[i])
        if i < len(ship_lines):
            c.drawString(M + 210, yy, ship_lines[i])
        yy -= 10
    gstin = (draft.party.gstin or "").strip()
    if gstin:
        gtxt = f"GSTIN: {gstin}"[:42]
        c.drawString(M, yy, gtxt)
        c.drawString(M + 210, yy, gtxt)
        yy -= 10
    c.drawString(M, yy, f"Place of Supply: {gst.state_label(party_st)}")
    yy -= 10

    pay_text = _pay_banner(draft)
    if pay_text:
        c.setFillColor(RED if draft.pay_mode == "udhaar" else INK)
        c.setFont("Helvetica-Bold", 11)
        c.drawRightString(meta_x, y - 65, pay_text)
        c.setFillColor(INK)

    extra_addr = max(0, addr_rows - 1) * 10
    y -= 78 + extra_addr
    cols, xs = _a4_cols(W)
    head_h = 16
    rate_alias = {"Rate": "Rate (Excl.)"} if draft.gst_bill else {}
    right_cols = {"Qty", "Rate", "Amount", "No.", "Tax%"}
    FOOTER_ZONE = 252 if _has_bank(sh) else 236
    CONT_BOTTOM = 48

    table_top = y
    y = _a4_draw_table_head(c, y, cols, xs, head_h, aliases=rate_alias)
    page_no = 1
    row_h = 18
    line_sns = _serials_per_line(draft)

    def _draw_line_row(ln, i: int, y_cur: float) -> tuple[float, float]:
        sns = line_sns[i - 1] if i - 1 < len(line_sns) else []
        this_h = 32 if sns else row_h
        unit = (ln.sku.unit or "PCS").strip().upper() or "PCS"
        qty_txt = f"{ln.qty:g} {unit}"
        rate_p = _paper_rate_paise(ln, draft)
        rate_txt = _fmt(rate_p) if rate_p is not None else "?"
        vals = {"No.": str(i), "Items": ln.sku.name,
                "HSN": ln.sku.hsn or "—", "Qty": qty_txt,
                "Rate": rate_txt,
                "Tax%": f"{ln.sku.gst_rate:g}%",
                "Amount": _fmt(ln.line_total_paise)}
        name_y = y_cur - 11 if sns else y_cur - 13
        for label, _ in cols:
            v = vals[label]
            x0, x1 = xs[label]
            right = label in right_cols
            c.setFont("Helvetica-Bold" if label in ("No.", "Amount")
                      else "Helvetica", 8.5)
            if right:
                c.drawRightString(x1 - 4, name_y, v)
            else:
                c.drawString(x0 + 4, name_y, v)
        if sns:
            sn_txt = "S/N: " + ", ".join(sns)
            if len(sn_txt) > 48:
                sn_txt = sn_txt[:46] + "…"
            x0, _x1 = xs["Items"]
            c.setFont("Helvetica", 7)
            c.setFillColor(SN_GREY)
            c.drawString(x0 + 4, y_cur - 22, sn_txt)
            c.setFillColor(INK)
        c.setLineWidth(0.4)
        c.setStrokeColor(HexColor("#BBBBBB"))
        c.line(M, y_cur - this_h + 5, W - M, y_cur - this_h + 5)
        c.setStrokeColor(INK)
        return y_cur - this_h, this_h

    for i, ln in enumerate(draft.lines, start=1):
        sns = line_sns[i - 1] if i - 1 < len(line_sns) else []
        this_h = 32 if sns else row_h
        # Leave room for footer on last chunk; otherwise continue pages.
        floor = FOOTER_ZONE if i == len(draft.lines) else CONT_BOTTOM
        if y - this_h < floor and i > 1:
            _a4_close_table(c, table_top, y + 5, cols, xs, head_h)
            _a4_continue_banner(c, W, max(y - 6, 28), page_no)
            _draw_growth_footer(c, W, y=8)
            c.showPage()
            page_no += 1
            y = _a4_cont_header(c, W, H, number, dated, legal, page_no)
            table_top = y
            y = _a4_draw_table_head(c, y, cols, xs, head_h, aliases=rate_alias)
        y, _ = _draw_line_row(ln, i, y)

    table_bottom = y + 5
    _a4_close_table(c, table_top, table_bottom, cols, xs, head_h)

    # Closing block (tax + totals + seal) needs room — spill to next page if needed.
    if y < FOOTER_ZONE + 20:
        _draw_growth_footer(c, W, y=8)
        c.showPage()
        page_no += 1
        y = _a4_cont_header(c, W, H, number, dated, legal, page_no)

    y -= 8
    agg = _hsn_agg(draft)
    if agg and draft.kind in ("sale", "return") and draft.gst_bill:
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(M, y, "TAX SUMMARY (HSN)")
        y -= 4
        has_igst = any(a["igst"] for a in agg.values())
        if has_igst:
            hcols = [("HSN", 70), ("Taxable", 80), ("CGST", 70), ("SGST", 70),
                     ("IGST", 80), ("Tax", 70)]
        else:
            hcols = [("HSN", 70), ("Taxable", 90), ("CGST", 100), ("SGST", 100),
                     ("Tax", 80)]
        hx, x = {}, M
        for lab, w in hcols:
            hx[lab] = (x, x + w)
            x += w
        summary_w = min(W - 2 * M, sum(w for _, w in hcols))
        c.setFillColor(GOLD_LIGHT)
        c.rect(M, y - 14, summary_w, 14, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 7)
        for lab, _w in hcols:
            x0, x1 = hx[lab]
            if lab == "HSN":
                c.drawString(x0 + 3, y - 10, lab)
            else:
                c.drawRightString(x1 - 4, y - 10, lab)
        y -= 14
        for a in agg.values():
            half = gst.half_label(a["rate"])
            c.setFont("Helvetica", 7.5)
            c.drawString(hx["HSN"][0] + 3, y - 11, str(a["hsn"]))
            c.drawRightString(hx["Taxable"][1] - 4, y - 11, _fmt(a["taxable"]))
            cgst_l = f"{half}%  {_fmt(a['cgst'])}" if a["cgst"] else "-"
            sgst_l = f"{half}%  {_fmt(a['sgst'])}" if a["sgst"] else "-"
            c.drawRightString(hx["CGST"][1] - 4, y - 11, cgst_l)
            c.drawRightString(hx["SGST"][1] - 4, y - 11, sgst_l)
            if has_igst:
                igst_l = (f"{a['rate']:g}%  {_fmt(a['igst'])}"
                          if a["igst"] else "-")
                c.drawRightString(hx["IGST"][1] - 4, y - 11, igst_l)
            c.drawRightString(hx["Tax"][1] - 4, y - 11,
                              _fmt(a["cgst"] + a["sgst"] + a["igst"]))
            y -= 13

    y -= 10
    ty = y
    c.setFont("Helvetica", 9)
    for label, amount in _totals_rows(draft):
        c.drawString(W - M - 200, ty - 12, label)
        c.drawRightString(W - M, ty - 12, _fmt(amount))
        ty -= 15
    ty -= 20
    c.setFillColor(GOLD)
    c.rect(W - M - 230, ty - 6, 230, 20, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 11.5)
    c.drawString(W - M - 200, ty, "TOTAL")
    c.drawRightString(W - M, ty, _fmt(draft.totals.grand_total_paise))

    if _show_received(draft):
        received, balance, recv_lbl = _received_balance(draft)
        ty -= 22
        c.setFont("Helvetica", 9)
        c.drawString(W - M - 200, ty, recv_lbl)
        c.drawRightString(W - M, ty, _fmt(received))
        ty -= 14
        if balance:
            c.setFillColor(RED)
        c.setFont("Helvetica-Bold" if balance else "Helvetica", 9)
        c.drawString(W - M - 200, ty, "Balance Due")
        c.drawRightString(W - M, ty, _fmt(balance))
        c.setFillColor(INK)

    fy = 168 if _has_bank(sh) else 150
    words_y = min(y - 18, ty - 30)
    words_y = max(words_y, fy + 64)
    c.setFont("Helvetica-Oblique", 8.5)
    words = gst.amount_in_words(draft.totals.grand_total_paise)
    word_lines = _wrap(words, "Helvetica-Oblique", 8.5, 300, 2) or [words]
    wy = words_y
    for wl in word_lines:
        c.drawString(M, wy, wl)
        wy -= 11

    # Bank | Terms | Sign — hard column edges so nothing paints over the other.
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.8)
    c.line(M, fy + 52, W - M, fy + 52)
    c.setStrokeColor(INK)

    has_bank = _has_bank(sh)
    qr_right = bool(draft.kind in UPI_KINDS and _has_upi(sh))
    sign_w = 178.0
    bank_w = 168.0 if has_bank else 0.0
    gap = 12.0 if has_bank else 0.0
    terms_x = M + bank_w + gap
    terms_w = max(110.0, (W - M - sign_w - 12) - (bank_w + gap))
    terms_floor = (122 if qr_right else 48)
    sign_right = W - M

    if has_bank:
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(M, fy + 38, "BANK DETAILS")
        by = fy + 26
        ac_line = _account_line(sh)
        if ac_line:
            c.setFont("Helvetica-Bold", 8)
            for line in _wrap(ac_line, "Helvetica-Bold", 8, bank_w, 2):
                c.drawString(M, by, line)
                by -= 10
        c.setFont("Helvetica", 7)
        for lab, key in (("Name", "bank_account_name"), ("Bank", "bank_name"),
                         ("IFSC", "bank_ifsc")):
            val = (_shop_get(sh, key) or "").strip()
            if not val:
                continue
            for line in _wrap(f"{lab}: {val}", "Helvetica", 7, bank_w, 3):
                if by < terms_floor:
                    break
                c.drawString(M, by, line)
                by -= 9

    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(terms_x, fy + 38, "TERMS AND CONDITIONS")
    c.setFont("Helvetica", 7)
    c.setFillColor(GREY)
    ty2 = fy + 26
    for raw in _terms_lines(sh, draft):
        for line in _wrap(raw, "Helvetica", 7, terms_w, 2):
            if ty2 < terms_floor + 14:
                break
            c.drawString(terms_x, ty2, line)
            ty2 -= 9
        if ty2 < terms_floor + 14:
            break
    c.setFillColor(INK)

    # Right column: shop name on top, stamp gap, signatory lower (not over terms).
    c.setFont("Helvetica", 8)
    for_lines = _wrap(f"For {legal}", "Helvetica", 8, sign_w, 2) or [f"For {legal}"]
    _draw_right_wrapped(c, sign_right, fy + 40, for_lines, 10)
    c.setFont("Helvetica", 7)
    sig_lines = _wrap("Authorised Signatory", "Helvetica", 7, sign_w, 1)
    sig_lines += _wrap(f"for {legal}", "Helvetica", 7, sign_w, 2)
    if not sig_lines:
        sig_lines = [f"Authorised Signatory for {legal}"]
    # Sit the sign block under the terms, above the UPI QR when present.
    sig_h = 10 * len(sig_lines)
    sig_top = max(terms_floor + sig_h + 4, 58)
    if qr_right:
        sig_top = max(sig_top, 118 + sig_h)
    _draw_right_wrapped(c, sign_right, sig_top, sig_lines, 10)

    if draft.kind == "return":
        c.setFillColor(RED)
        c.setFont("Helvetica-Bold", 8.2)
        c.drawString(M, 36, "Return: khata CREDIT hua hai.")
        c.setFillColor(INK)

    if draft.kind in UPI_KINDS:
        _draw_upi_qr(c, sh, number, draft.totals.grand_total_paise,
                     page_w=W, y0=34, side=_QR_SIDE)

    _draw_imported_irn_line(c, number, x=M, y=22)
    _draw_growth_footer(c, W, y=8)

    c.setTitle(number)
    c.showPage()
    c.save()
    return path


# ============================================================== Thermal 3"


def _thermal_height(draft: DraftOut, sh) -> float:
    h = 220.0
    h += 14 * 6
    h += 36
    h += 28
    h += 16 + len(draft.lines) * 28
    if draft.party.place:
        h += 24
    if draft.batch_code or draft.expiry:
        h += 10 * len(draft.lines)
    if draft.serials:
        h += 10 * len(draft.lines)
    h += 90
    h += 12 * len(_terms_lines(sh, draft))
    if draft.kind in UPI_KINDS:
        h += 90
    h += 16  # Made with Barkat footer
    return max(h, 480.0)


def render_thermal_3inch(number: str, dated: str, draft: DraftOut,
                         sh, path: Path) -> Path:
    W = THERMAL_W
    H = _thermal_height(draft, sh)
    m = 10
    c = rl_canvas.Canvas(str(path), pagesize=(W, H))

    legal = _shop_get(sh, "legal_name") or settings.junia_legal_name
    y = H - 16
    mid = W / 2

    logo_path = _shop_get(sh, "logo_path") or ""
    if logo_path and Path(logo_path).exists():
        try:
            from reportlab.lib.utils import ImageReader
            c.drawImage(ImageReader(logo_path), mid - 22, y - 36,
                        width=44, height=44, preserveAspectRatio=True,
                        mask="auto")
            y -= 48
        except Exception:  # noqa: BLE001
            pass

    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(mid, y, legal[:32])
    y -= 11
    c.setFont("Helvetica", 7)
    gstin = _shop_get(sh, "gstin") or ""
    if gstin:
        c.drawCentredString(mid, y, f"GSTIN: {gstin}")
        y -= 9
    phone = _shop_get(sh, "phone") or ""
    if phone:
        c.drawCentredString(mid, y, f"Ph: {phone}")
        y -= 9
    email = _shop_get(sh, "email") or ""
    if email:
        c.drawCentredString(mid, y, email[:36])
        y -= 9
    city = _shop_get(sh, "city") or ""
    if city:
        c.drawCentredString(mid, y, city[:36])
        y -= 9

    y -= 4
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.line(m, y, W - m, y)
    y -= 12
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(mid, y, _doc_title(draft))
    y -= 12
    c.setFont("Helvetica", 7)
    c.drawString(m, y, f"Invoice No : {display_invoice_number(number)}")
    y -= 9
    c.drawString(m, y, f"Date : {_date(dated)}")
    try:
        tnow = datetime.now().strftime("%H:%M")
        c.drawRightString(W - m, y, f"Time : {tnow}")
    except Exception:  # noqa: BLE001
        pass
    y -= 4
    c.line(m, y, W - m, y)
    y -= 11

    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(m, y, "Bill To")
    y -= 9
    c.setFont("Helvetica-Bold", 8)
    c.drawString(m, y, party_display_name(draft.party, 34))
    y -= 9
    c.setFont("Helvetica", 7)
    if draft.party.place:
        tw = W - 2 * m
        for line in _wrap(draft.party.place, "Helvetica", 7, tw, 4):
            c.drawString(m, y, line)
            y -= 8
    if (draft.party.gstin or "").strip():
        c.drawString(m, y, f"GSTIN: {draft.party.gstin.strip()}")
        y -= 8
    party_st = gst.supply_state(
        draft.party.gstin, draft.party.state_code,
        _shop_get(sh, "state_code") or "07")
    c.drawString(m, y, f"PoS: {gst.state_label(party_st)}"[:40])
    y -= 8
    ship_name, ship_place = _ship_fields(draft)
    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(m, y, "Ship To")
    y -= 8
    c.setFont("Helvetica", 7)
    if ship_name:
        c.drawString(m, y, ship_name[:34])
        y -= 8
    if ship_place:
        tw = W - 2 * m
        for line in _wrap(ship_place, "Helvetica", 7, tw, 4):
            c.drawString(m, y, line)
            y -= 8

    pay_text = _pay_banner(draft)
    if pay_text:
        c.setFillColor(RED if draft.pay_mode == "udhaar" else INK)
        c.setFont("Helvetica-Bold", 7)
        c.drawString(m, y, pay_text)
        c.setFillColor(INK)
        y -= 6
    c.line(m, y, W - m, y)
    y -= 10

    c.setFont("Helvetica-Bold", 7)
    c.drawString(m, y, "#")
    c.drawString(m + 12, y, "Item")
    c.drawRightString(W - m - 70, y, "Qty")
    c.drawRightString(W - m - 36, y, "Rate")
    c.drawRightString(W - m, y, "Amt")
    y -= 3
    c.line(m, y, W - m, y)
    y -= 10

    line_sns = _serials_per_line(draft)
    for i, ln in enumerate(draft.lines, start=1):
        c.setFont("Helvetica-Bold", 7)
        c.drawString(m, y, str(i))
        name = (ln.sku.name or ln.raw_name or "")[:22]
        c.drawString(m + 12, y, name)
        qty_txt = f"{ln.qty:g} {(ln.sku.unit or 'PCS').strip().upper() or 'PCS'}"
        rate_p = _paper_rate_paise(ln, draft)
        rate_txt = _fmt(rate_p) if rate_p is not None else "?"
        c.setFont("Helvetica", 7)
        c.drawRightString(W - m - 70, y, qty_txt)
        c.drawRightString(W - m - 36, y, rate_txt)
        c.drawRightString(W - m, y, _fmt(ln.line_total_paise))
        y -= 9
        bits = []
        if ln.sku.hsn:
            bits.append(f"HSN: {ln.sku.hsn}")
        if draft.batch_code:
            bits.append(f"Batch: {draft.batch_code}")
        if draft.expiry:
            bits.append(f"Exp: {draft.expiry}")
        if ln.sku.gst_rate and draft.gst_bill:
            bits.append(f"GST: {ln.sku.gst_rate:g}%")
        if bits:
            c.setFont("Helvetica", 6)
            c.setFillColor(GREY)
            c.drawString(m + 12, y, " · ".join(bits)[:40])
            c.setFillColor(INK)
            y -= 8
        sns = line_sns[i - 1] if i - 1 < len(line_sns) else []
        if sns:
            sn_txt = "S/N: " + ", ".join(sns)
            if len(sn_txt) > 36:
                sn_txt = sn_txt[:34] + "…"
            c.setFont("Helvetica", 6.5)
            c.setFillColor(SN_GREY)
            c.drawString(m + 12, y, sn_txt)
            c.setFillColor(INK)
            y -= 8
        y -= 2

    y -= 2
    c.line(m, y, W - m, y)
    y -= 11
    c.setFont("Helvetica", 7.5)
    for label, amount in _totals_rows(draft):
        c.drawString(m, y, label)
        c.drawRightString(W - m, y, _fmt(amount))
        y -= 10
    c.setFont("Helvetica-Bold", 9)
    c.drawString(m, y, "Total")
    c.drawRightString(W - m, y, _fmt(draft.totals.grand_total_paise))
    y -= 11

    if _show_received(draft):
        received, balance, recv_lbl = _received_balance(draft)
        c.setFont("Helvetica", 7.5)
        c.drawString(m, y, recv_lbl)
        c.drawRightString(W - m, y, _fmt(received))
        y -= 9
        c.setFont("Helvetica-Bold" if balance else "Helvetica", 7.5)
        if balance:
            c.setFillColor(RED)
        c.drawString(m, y, "Balance Due")
        c.drawRightString(W - m, y, _fmt(balance))
        c.setFillColor(INK)
        y -= 10

    c.setFont("Helvetica-Oblique", 6.5)
    words = gst.amount_in_words(draft.totals.grand_total_paise)
    while words:
        chunk = words[:38]
        c.drawString(m, y, chunk)
        words = words[38:]
        y -= 8

    y -= 4
    c.line(m, y, W - m, y)
    y -= 10
    c.setFont("Helvetica", 6)
    c.setFillColor(GREY)
    for line in _terms_lines(sh, draft)[:3]:
        c.drawString(m, y, line[:42])
        y -= 8
    c.setFillColor(INK)

    ac_line = _account_line(sh)
    if ac_line:
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(m, y, ac_line[:42])
        y -= 8
    c.setFont("Helvetica", 6.5)
    c.drawRightString(W - m, y, f"For {legal[:24]}")
    y -= 28  # gap for seal / sign on thermal strip
    c.drawRightString(W - m, y, f"Authorised Signatory for {legal[:22]}")
    y -= 10

    if draft.kind in UPI_KINDS:
        y -= 6
        qr_y = max(24, y - _QR_SIDE_T - 8)
        _draw_upi_qr(c, sh, number, draft.totals.grand_total_paise,
                     page_w=W, x0=(W - _QR_SIDE_T) / 2, y0=qr_y,
                     side=_QR_SIDE_T)

    _draw_imported_irn_line(c, number, x=m, y=14)
    _draw_growth_footer(c, W, y=4)

    c.setTitle(number)
    c.showPage()
    c.save()
    return path


# =================================================================== public


def render(number: str, dated: str, draft: DraftOut) -> Path:
    """Dispatch to A4 classic or thermal 3\" from shop.invoice_paper."""
    from app import db, shop  # late: stamp calls render inside its tx

    conn = db.get_conn()
    sh = shop.current(conn)
    slug = _shop_get(sh, "slug") or "junia"
    out_dir = INVOICE_DIR / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{number}.pdf"
    paper = _paper_of(sh)
    if paper == "thermal_3inch":
        return render_thermal_3inch(number, dated, draft, sh, path)
    return render_a4_classic(number, dated, draft, sh, path)
