"""Shop-facing e-invoice and e-way status for one stamped bill.

GENERATED only after a provider payload is stored. A missing IRP
login stays NOT_APPLICABLE or PENDING. Timeout stays UNKNOWN.
E-way is offered only when the bill is over ₹50,000 and goods move.
"""
from __future__ import annotations

from decimal import Decimal

from app import db, sarkar
from app.compliance import provider
from app.gst_returns import EWAY_THRESHOLD_PAISE
from app.settings import settings

_UNAVAILABLE = ("IRP_UNAVAILABLE", "EWB_UNAVAILABLE", "credentials")


class DocumentError(Exception):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def _rupees(paise: int) -> float:
    return float(f"{Decimal(int(paise)) / Decimal(100):.2f}")


def _row(number: str):
    row = db.get_conn().execute(
        "SELECT i.id, i.number, i.kind, i.dated, i.grand_total_paise,"
        " i.taxable_paise, i.cgst_paise, i.sgst_paise, i.igst_paise,"
        " i.lines_json, COALESCE(p.name, '') AS party_name,"
        " COALESCE(p.gstin, '') AS party_gstin,"
        " COALESCE(p.place, '') AS party_place,"
        " COALESCE(p.state_code, '') AS party_state"
        " FROM instruments i LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.number = ?",
        (number,),
    ).fetchone()
    if row is None:
        raise sarkar.SarkarError(f"bill nahi mila: {number}")
    return row


def _shop():
    row = db.get_conn().execute(
        "SELECT gstin, legal_name, city, address1, pincode, state_code"
        " FROM shop WHERE id = 1"
    ).fetchone()
    return row


def _latest_job(number: str, job_type: str) -> dict | None:
    row = db.get_conn().execute(
        "SELECT * FROM compliance_jobs WHERE number = ? AND job_type = ?"
        " ORDER BY id DESC LIMIT 1",
        (number, job_type),
    ).fetchone()
    return dict(row) if row else None


def _latest_slip(instrument_id: int) -> dict | None:
    row = db.get_conn().execute(
        "SELECT vehicle, transporter, from_place, to_place, distance_km"
        " FROM eway_slips WHERE instrument_id = ? ORDER BY id DESC LIMIT 1",
        (instrument_id,),
    ).fetchone()
    return dict(row) if row else None


def eway_configured() -> bool:
    path = (getattr(settings, "irp_ewb_path", "") or "").strip()
    return bool(path) and provider.callable_now()


def _portal_state(value: str, source: str, job: dict | None,
                  configured: bool) -> tuple[str, str]:
    """Map a stored result to a shop status. SUCCESS without a value is not GENERATED."""
    if (value or "").strip() and source == "irp_provider":
        return "GENERATED", "generated"
    if job is None:
        if not configured:
            return "NOT_APPLICABLE", "provider_not_configured"
        return "PENDING", "pending"
    status = job.get("status") or ""
    msg = job.get("error_message") or ""
    if status == "UNKNOWN":
        return "UNKNOWN", "unknown"
    if status == "PROCESSING":
        return "PROCESSING", "pending"
    if status == "QUEUED":
        return "PENDING", "pending"
    if status == "SUCCESS":
        return "FAILED", "no_provider_payload"
    if status == "FAILED":
        if "EWB_NOT_APPLICABLE" in msg:
            return "NOT_APPLICABLE", "under_threshold"
        if any(code in msg for code in _UNAVAILABLE) or not configured:
            return "PENDING", "provider_not_configured"
        return "FAILED", "failed"
    return "PENDING", "pending"


def eway_job_payload(number: str) -> dict:
    """Transport document for the provider. No khata, stock, bank, or profit."""
    row = _row(number)
    shop = _shop()
    slip = _latest_slip(int(row["id"])) or {}
    shop_code = ((shop["state_code"] if shop else "") or "07").strip() or "07"
    party_gstin = (row["party_gstin"] or "").strip().upper()
    pos = party_gstin[:2] if len(party_gstin) >= 2 and party_gstin[:2].isdigit() else (
        (row["party_state"] or "").strip() or shop_code)
    vehicle = (slip.get("vehicle") or "").strip().upper()
    transporter = (slip.get("transporter") or "").strip()
    transporter_id = transporter.upper() if len(transporter) == 15 else ""
    transporter_name = "" if transporter_id else transporter
    items = []
    try:
        import json
        raw_lines = json.loads(row["lines_json"] or "[]")
    except json.JSONDecodeError:
        raw_lines = []
    for ln in raw_lines:
        if not isinstance(ln, dict):
            continue
        sku = ln.get("sku") if isinstance(ln.get("sku"), dict) else {}
        items.append({
            "productName": str(sku.get("name") or ln.get("raw_name") or "")[:100],
            "hsnCode": str(sku.get("hsn") or "")[:8],
            "quantity": ln.get("qty") or 0,
            "qtyUnit": sku.get("unit") or "NOS",
            "taxableAmount": _rupees(int(ln.get("taxable_paise") or 0)),
            "cgstAmount": _rupees(int(ln.get("cgst_paise") or 0)),
            "sgstAmount": _rupees(int(ln.get("sgst_paise") or 0)),
            "igstAmount": _rupees(int(ln.get("igst_paise") or 0)),
        })
    pin_digits = "".join(ch for ch in str((shop["pincode"] if shop else "") or "") if ch.isdigit())
    pincode = int(pin_digits) if len(pin_digits) == 6 else 0
    return {
        "supplyType": "O",
        "subSupplyType": "1",
        "docType": "INV",
        "docNo": row["number"],
        "docDate": _dmy(row["dated"]),
        "fromGstin": ((shop["gstin"] if shop else "") or "").strip().upper(),
        "fromTrdName": (shop["legal_name"] if shop else "") or "",
        "fromAddr1": (shop["address1"] if shop else "") or (shop["city"] if shop else "") or "Address",
        "fromPlace": (slip.get("from_place") or (shop["city"] if shop else "") or ""),
        "fromPincode": pincode,
        "fromStateCode": shop_code,
        "toGstin": party_gstin if len(party_gstin) == 15 else "URP",
        "toTrdName": row["party_name"] or "Buyer",
        "toAddr1": (slip.get("to_place") or row["party_place"] or "Ship to"),
        "toPlace": (slip.get("to_place") or row["party_place"] or ""),
        "toPincode": pincode,
        "toStateCode": pos,
        "transDistance": int(round(float(slip.get("distance_km") or 0))),
        "vehicleNo": vehicle,
        "transporterId": transporter_id,
        "transporterName": transporter_name,
        "totInvValue": _rupees(int(row["grand_total_paise"] or 0)),
        "totalValue": _rupees(int(row["taxable_paise"] or 0)),
        "cgstValue": _rupees(int(row["cgst_paise"] or 0)),
        "sgstValue": _rupees(int(row["sgst_paise"] or 0)),
        "igstValue": _rupees(int(row["igst_paise"] or 0)),
        "itemList": items,
        "_grand_paise": int(row["grand_total_paise"] or 0),
    }


def _dmy(iso: str) -> str:
    parts = (iso or "").split("-")
    if len(parts) != 3:
        return iso or ""
    year, mon, day = parts
    return f"{day}/{mon}/{year}"


def view(number: str, *, moving_goods: bool = False) -> dict:
    row = _row(number)
    ext = sarkar.of_instrument(int(row["id"]))
    grand = int(row["grand_total_paise"] or 0)
    kind = row["kind"]
    over = kind == "sale" and grand > EWAY_THRESHOLD_PAISE
    einvoice_on = provider.callable_now()
    eway_on = eway_configured()
    einvoice_job = _latest_job(number, "EINVOICE_GENERATE")
    eway_job = _latest_job(number, "EWB_GENERATE")
    if kind in ("sale", "return"):
        e_status, e_code = _portal_state(
            ext.get("irn") or "", ext.get("source") or "", einvoice_job, einvoice_on)
        e_offer = True
    else:
        e_status, e_code, e_offer = "NOT_APPLICABLE", "not_sale", False
    official_ewb = bool((ext.get("ewb_number") or "").strip()) and ext.get("source") == "irp_provider"
    if official_ewb:
        w_status, w_code = "GENERATED", "generated"
        w_offer = False
        show = True
    elif not over:
        w_status, w_code = "NOT_APPLICABLE", "under_threshold"
        w_offer = False
        show = False
    else:
        show = True
        w_offer = bool(moving_goods)
        if not moving_goods and eway_job is None:
            w_status, w_code = "NOT_APPLICABLE", "ask_movement"
        else:
            w_status, w_code = _portal_state(
                ext.get("ewb_number") or "", ext.get("source") or "", eway_job, eway_on)
            if not moving_goods and w_status != "GENERATED":
                w_offer = False
    signed = (ext.get("signed_qr") or "").strip()
    qr_ok = e_status == "GENERATED" and bool(signed)
    shop = _shop()
    return {
        "number": number,
        "provider_configured": bool(einvoice_on),
        "eway_configured": bool(eway_on),
        "einvoice": {
            "status": e_status,
            "offer": e_offer,
            "detail_code": e_code,
            "irn": (ext.get("irn") or "") if e_status == "GENERATED" else "",
            "ack_no": (ext.get("ack_no") or "") if e_status == "GENERATED" else "",
            "ack_date": (ext.get("ack_date") or "") if e_status == "GENERATED" else "",
            "signed_qr_present": qr_ok,
            "qr_url": f"/api/einvoice/{number}/qr.png" if qr_ok else "",
        },
        "eway": {
            "status": w_status,
            "offer": w_offer and over,
            "show": show,
            "over_threshold": over,
            "threshold_paise": EWAY_THRESHOLD_PAISE,
            "grand_total_paise": grand,
            "detail_code": w_code,
            "ewb_number": (ext.get("ewb_number") or "") if w_status == "GENERATED" else "",
            "ewb_date": (ext.get("ewb_date") or "") if w_status == "GENERATED" else "",
            "defaults": {
                "ship_to": row["party_place"] or "",
                "from_place": (shop["city"] if shop else "") or "",
                "distance_km": 0,
            },
        },
    }


def request_einvoice(number: str) -> dict:
    row = _row(number)
    if row["kind"] not in ("sale", "return"):
        raise DocumentError("e-invoice sale ya return par")
    from app import audit
    from app.compliance import jobs
    audit.record("", "einvoice.generate", "instrument", number, {"queued": True})
    jobs.enqueue("EINVOICE_GENERATE", number)
    return view(number)


def request_ewb(number: str, *, moving_goods: bool, vehicle: str = "",
                transporter: str = "", distance_km: float = 0,
                ship_to: str = "") -> dict:
    row = _row(number)
    grand = int(row["grand_total_paise"] or 0)
    over = row["kind"] == "sale" and grand > EWAY_THRESHOLD_PAISE
    if not moving_goods or not over:
        return view(number, moving_goods=bool(moving_goods) and over)
    vehicle = (vehicle or "").strip().upper()
    transporter = (transporter or "").strip()
    if not vehicle and not transporter:
        raise DocumentError("gaadi number ya transporter likho")
    sarkar.remember_transport(
        number, vehicle=vehicle, transporter=transporter,
        to_place=ship_to, distance_km=distance_km,
    )
    from app import audit
    from app.compliance import jobs
    audit.record("", "eway.generate", "instrument", number, {"moving_goods": True})
    jobs.enqueue("EWB_GENERATE", number)
    return view(number, moving_goods=True)
