"""e-Invoice JSON + e-Way slip — dukaan ka pack, sarkar ka portal nahi.

IRN Bol nahi mangwata. JSON CA / IRP par khud chadhe. e-Way yahan
gaadi-number wala paper hai, NIC login nahi.
"""
from __future__ import annotations

import json
from pathlib import Path

from app import db, gst, pdf, shop as shop_row


class SarkarError(Exception):
    pass


def _pin(raw) -> int | None:
    try:
        return int(str(raw or "").strip()) or None
    except ValueError:
        return None


def _instrument(number: str):
    row = db.get_conn().execute(
        "SELECT i.*, p.name AS party_name, p.gstin AS party_gstin,"
        " p.place AS party_place, p.state_code AS party_state"
        " FROM instruments i LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.number = ?", (number,),
    ).fetchone()
    if row is None:
        raise SarkarError(f"bill nahi mila: {number}")
    return row


def einvoice_json(number: str) -> dict:
    """IRP-shaped pack. IRN / signed QR yahan nahi — jhooth nahi."""
    r = _instrument(number)
    if r["kind"] not in ("sale", "return"):
        raise SarkarError("e-invoice sirf sale/return par")
    sh = shop_row.current()
    lines = json.loads(r["lines_json"] or "[]")
    b2b = bool((r["party_gstin"] or "").strip())
    items = []
    for i, ln in enumerate(lines, start=1):
        sku = ln.get("sku") or {}
        items.append({
            "SlNo": str(i),
            "PrdDesc": sku.get("name") or ln.get("raw_name") or "",
            "HsnCd": (sku.get("hsn") or "").strip(),
            "Qty": ln.get("qty") or 0,
            "Unit": sku.get("unit") or "NOS",
            "UnitPrice": ln.get("rate") or 0,
            "GstRt": sku.get("gst_rate") or 0,
            "AssAmt": (ln.get("taxable_paise") or 0) / 100,
            "CgstAmt": (ln.get("cgst_paise") or 0) / 100,
            "SgstAmt": (ln.get("sgst_paise") or 0) / 100,
            "IgstAmt": (ln.get("igst_paise") or 0) / 100,
            "TotAmt": (ln.get("line_total_paise") or 0) / 100,
        })
    d, m, y = r["dated"].split("-")[2], r["dated"].split("-")[1], r["dated"].split("-")[0]
    return {
        "Version": "1.1",
        "TranDtls": {"TaxSch": "GST", "SupTyp": "B2B" if b2b else "B2C",
                     "RegRev": "N", "EcmGstin": None},
        "DocDtls": {"Typ": "INV" if r["kind"] == "sale" else "CRN",
                    "No": r["number"], "Dt": f"{d}/{m}/{y}"},
        "SellerDtls": {
            "Gstin": (sh["gstin"] or "").strip(),
            "LglNm": sh["legal_name"] or "",
            "Addr1": sh["address1"] or "",
            "Loc": sh["city"] or "",
            "Pin": _pin(sh["pincode"]),
            "Stcd": sh["state_code"] or "07",
        },
        "BuyerDtls": {
            "Gstin": (r["party_gstin"] or "").strip() or None,
            "LglNm": r["party_name"] or "",
            "Addr1": r["party_place"] or "",
            "Stcd": r["party_state"] or sh["state_code"] or "07",
        },
        "ItemList": items,
        "ValDtls": {
            "AssVal": r["taxable_paise"] / 100,
            "CgstVal": r["cgst_paise"] / 100,
            "SgstVal": r["sgst_paise"] / 100,
            "IgstVal": r["igst_paise"] / 100,
            "TotInvVal": r["grand_total_paise"] / 100,
        },
        "_bol": ("Unsigned e-Invoice JSON — IRP par register nahi."
                 " IRN Bol nahi mangwata. CA/owner khud chadhaye."),
        "_external": of_instrument(r["id"]),
    }


def remember_transport(number: str, vehicle: str = "", transporter: str = "",
                       from_place: str = "", to_place: str = "",
                       distance_km: float = 0) -> dict:
    """Store vehicle / transporter for a later EWB call. No EWB number."""
    vehicle = (vehicle or "").strip().upper()
    transporter = (transporter or "").strip()
    if not vehicle and not transporter:
        raise SarkarError("gaadi ya transporter likho")
    r = _instrument(number)
    if r["kind"] != "sale":
        raise SarkarError("e-way sale bill par")
    sh = shop_row.current()
    from_place = (from_place or (sh["city"] if sh else "") or "").strip()
    to_place = (to_place or r["party_place"] or "").strip()
    with db.tx() as c:
        c.execute(
            "INSERT INTO eway_slips (instrument_id, vehicle, transporter,"
            " from_place, to_place, distance_km, pdf_path)"
            " VALUES (?, ?, ?, ?, ?, ?, '')",
            (r["id"], vehicle, transporter, from_place, to_place,
             float(distance_km or 0)),
        )
    return {
        "number": number, "vehicle": vehicle, "transporter": transporter,
        "from_place": from_place, "to_place": to_place,
        "distance_km": float(distance_km or 0), "ewb_number": "",
    }


def save_eway(number: str, vehicle: str, transporter: str = "",
              from_place: str = "", to_place: str = "",
              distance_km: float = 0) -> dict:
    vehicle = (vehicle or "").strip().upper()
    if not vehicle:
        raise SarkarError("gaadi number likho")
    r = _instrument(number)
    if r["kind"] != "sale":
        raise SarkarError("e-way sale bill par")
    sh = shop_row.current()
    from_place = (from_place or sh["city"] or "").strip()
    to_place = (to_place or r["party_place"] or "").strip()
    path = _draw_eway(r, sh, vehicle, transporter, from_place, to_place,
                      distance_km)
    rel = f"/invoices/{sh['slug'] or 'junia'}/{Path(path).name}"
    with db.tx() as c:
        c.execute(
            "INSERT INTO eway_slips (instrument_id, vehicle, transporter,"
            " from_place, to_place, distance_km, pdf_path)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (r["id"], vehicle, (transporter or "").strip(), from_place,
             to_place, float(distance_km or 0), rel),
        )
    return {"pdf_url": rel, "vehicle": vehicle, "number": number}


def _draw_eway(r, sh, vehicle: str, transporter: str, frm: str, to: str,
               km: float) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas as rl_canvas

    slug = sh["slug"] or "junia"
    out_dir = pdf.INVOICE_DIR / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{r['number']}-eway.pdf"
    c = rl_canvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    y = H - 50
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, "E-WAY PREPARATION SLIP")
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(40, y, "E-Way Bill preparation data — not a government-issued EWB.")
    y -= 28
    c.setFont("Helvetica-Bold", 11)
    c.drawString(40, y, sh["legal_name"] or "")
    y -= 16
    c.setFont("Helvetica", 10)
    for line in (
        f"Bill: {r['number']}  Date: {r['dated']}",
        f"Party: {r['party_name'] or ''}",
        f"From: {frm}",
        f"To: {to}",
        f"Vehicle: {vehicle}",
        f"Transporter: {transporter or '—'}",
        f"Distance: {km:g} km" if km else "Distance: —",
        f"Value: {gst.format_rs(r['grand_total_paise'])}",
    ):
        c.drawString(40, y, line)
        y -= 16
    ext = of_instrument(r["id"])
    if ext.get("ewb_number"):
        y -= 8
        c.setFont("Helvetica-Bold", 10)
        c.drawString(40, y, f"EWB (portal se, imported): {ext['ewb_number']}")
        y -= 14
        c.setFont("Helvetica", 9)
        if ext.get("ewb_date"):
            c.drawString(40, y, f"EWB date: {ext['ewb_date']}")
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(40, 40, "Bol e-way slip — EWB number sarkar deta hai, Bol nahi.")
    c.showPage()
    c.save()
    return path


def of_instrument(instrument_id: int) -> dict:
    row = db.get_conn().execute(
        "SELECT * FROM external_compliance WHERE instrument_id = ?",
        (instrument_id,),
    ).fetchone()
    if row is None:
        return {"status": "NOT_SUBMITTED", "source": "", "irn": "",
                "ack_no": "", "ack_date": "", "signed_qr": "",
                "ewb_number": "", "ewb_date": ""}
    return {
        "status": row["status"], "source": row["source"],
        "irn": row["irn"] or "", "ack_no": row["ack_no"] or "",
        "ack_date": row["ack_date"] or "",
        "signed_qr": row["signed_qr"] or "",
        "ewb_number": row["ewb_number"] or "",
        "ewb_date": row["ewb_date"] or "",
        "imported_at": row["imported_at"],
    }


def of_number(number: str) -> dict:
    r = _instrument(number)
    out = of_instrument(r["id"])
    out["number"] = number
    return out


def _upsert(instrument_id: int, source: str = "user_import", **fields) -> dict:
    cur = of_instrument(instrument_id)
    merged = {**cur, **{k: v for k, v in fields.items() if v is not None}}
    src = (source or merged.get("source") or "user_import").strip()
    has_irn = bool((merged.get("irn") or "").strip())
    has_ewb = bool((merged.get("ewb_number") or "").strip())
    if has_irn and has_ewb:
        status = "EXTERNAL_BOTH_IMPORTED"
    elif has_irn:
        status = "EXTERNAL_IRN_IMPORTED"
    elif has_ewb:
        status = "EXTERNAL_EWB_IMPORTED"
    else:
        status = "NOT_SUBMITTED"
    with db.tx() as c:
        c.execute(
            "INSERT INTO external_compliance"
            " (instrument_id, status, irn, ack_no, ack_date, signed_qr,"
            "  ewb_number, ewb_date, source)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(instrument_id) DO UPDATE SET"
            " status=excluded.status, irn=excluded.irn, ack_no=excluded.ack_no,"
            " ack_date=excluded.ack_date, signed_qr=excluded.signed_qr,"
            " ewb_number=excluded.ewb_number, ewb_date=excluded.ewb_date,"
            " source=excluded.source,"
            " imported_at=datetime('now', 'localtime')",
            (instrument_id, status,
             (merged.get("irn") or "").strip(),
             (merged.get("ack_no") or "").strip(),
             (merged.get("ack_date") or "").strip(),
             (merged.get("signed_qr") or "").strip(),
             (merged.get("ewb_number") or "").strip(),
             (merged.get("ewb_date") or "").strip(),
             src),
        )
    return of_instrument(instrument_id)


def persist_official(number: str, irn: str, ack_no: str = "", ack_date: str = "",
                     signed_qr: str = "") -> dict:
    """Provider ne diya — Bol ghadta nahi. Khali IRN reject."""
    irn = (irn or "").strip()
    if len(irn) < 8:
        raise SarkarError("official IRN khali")
    r = _instrument(number)
    out = _upsert(r["id"], source="irp_provider", irn=irn, ack_no=ack_no,
                  ack_date=ack_date, signed_qr=signed_qr)
    pdf.annotate_imported_irn(
        r["pdf_path"] or "", irn, ack_no, ack_date, out.get("ewb_number") or "",
        signed_qr=signed_qr, origin="irp_provider")
    return {"number": number, "source": "irp_provider", **out}


def persist_official_ewb(number: str, ewb_number: str, ewb_date: str = "") -> dict:
    ewb_number = (ewb_number or "").strip()
    if len(ewb_number) < 4:
        raise SarkarError("official EWB khali")
    r = _instrument(number)
    out = _upsert(r["id"], source="irp_provider", ewb_number=ewb_number,
                  ewb_date=ewb_date)
    pdf.annotate_imported_irn(
        r["pdf_path"] or "", out.get("irn") or "", out.get("ack_no") or "",
        out.get("ack_date") or "", ewb_number,
        signed_qr=out.get("signed_qr") or "", origin="irp_provider")
    return {"number": number, "source": "irp_provider", **out}


def import_irn(number: str, irn: str, ack_no: str = "", ack_date: str = "",
               signed_qr: str = "") -> dict:
    """CA/owner ne portal se IRN liya — Bol ghadta nahi, sirf chipkata hai."""
    irn = (irn or "").strip()
    if len(irn) < 8:
        raise SarkarError("IRN likho (portal/CA se — Bol nahi ghadta)")
    r = _instrument(number)
    if r["kind"] not in ("sale", "return"):
        raise SarkarError("IRN sirf sale/return par")
    out = _upsert(r["id"], irn=irn, ack_no=ack_no, ack_date=ack_date,
                  signed_qr=signed_qr)
    pdf.annotate_imported_irn(
        r["pdf_path"] or "", irn, ack_no, ack_date, out.get("ewb_number") or "")
    return {"number": number, "source": "user_import", **out}


def official_qr_png(number: str) -> bytes:
    """PNG of the IRP signed-QR string. Refuses unless the provider stored one."""
    ext = of_number(number)
    if ext.get("source") != "irp_provider":
        raise SarkarError("signed QR nahi — IRP ne nahi diya")
    raw = (ext.get("signed_qr") or "").strip()
    if not raw or not (ext.get("irn") or "").strip():
        raise SarkarError("signed QR nahi — IRP ne nahi diya")
    return pdf.signed_qr_png(raw)


def import_ewb(number: str, ewb_number: str, ewb_date: str = "") -> dict:
    ewb_number = (ewb_number or "").strip()
    if len(ewb_number) < 4:
        raise SarkarError("EWB number portal se likho — Bol nahi ghadta")
    r = _instrument(number)
    out = _upsert(r["id"], ewb_number=ewb_number, ewb_date=ewb_date)
    pdf.annotate_imported_irn(
        r["pdf_path"] or "", out.get("irn") or "", out.get("ack_no") or "",
        out.get("ack_date") or "", ewb_number)
    return {"number": number, "source": "user_import", **out}
