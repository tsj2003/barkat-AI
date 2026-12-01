"""Sarvam Document AI for a stock photo, a purchase bill, or a serial label.

The photo is the only thing sent. Khata, profit, and bank details stay here.
A field is kept only when Sarvam is confident. The shopkeeper still confirms
before any stock quantity changes.
"""
from __future__ import annotations

import json
import time

import httpx

from app.settings import settings

_SCHEMA = {
    "type": "object",
    "properties": {
        "product_name": {
            "type": "string",
            "description": "Product name printed on the pack or the bill line",
        },
        "brand": {
            "type": "string",
            "description": "Brand printed on the pack or the bill",
        },
        "qty": {
            "type": "number",
            "description": "Quantity of this product printed on the photo",
        },
        "unit": {
            "type": "string",
            "description": "Unit such as pcs, box, kg, or bag",
        },
        "rate": {
            "type": "number",
            "description": "Price or MRP in rupees, only if printed",
        },
        "hsn": {
            "type": "string",
            "description": "HSN or SAC code, digits only",
        },
        "barcode": {
            "type": "string",
            "description": "Barcode or EAN digits printed on the pack",
        },
        "serials": {
            "type": "array",
            "items": {
                "type": "string",
                "description": "One serial or IMEI printed on the label",
            },
            "description": "Serial or IMEI numbers printed, one each",
        },
        "batch": {
            "type": "string",
            "description": "Batch or lot number printed on the pack",
        },
        "expiry": {
            "type": "string",
            "description": "Expiry date as printed",
        },
        "lines": {
            "type": "array",
            "description": (
                "Each product row printed on a purchase bill: name, quantity, "
                "rate in rupees, and HSN only when that row shows them. "
                "Leave empty for a single product photo. Do not add a row "
                "that is not printed."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "product_name": {
                        "type": "string",
                        "description": "Item name printed on this bill row",
                    },
                    "qty": {
                        "type": "number",
                        "description": "Quantity printed on this bill row",
                    },
                    "unit": {
                        "type": "string",
                        "description": "Unit printed on this row, such as pcs or kg",
                    },
                    "rate": {
                        "type": "number",
                        "description": "Unit price in rupees printed on this row",
                    },
                    "hsn": {
                        "type": "string",
                        "description": "HSN digits printed on this row",
                    },
                    "barcode": {
                        "type": "string",
                        "description": "Barcode digits printed on this row",
                    },
                },
            },
        },
    },
}

_KEEP_AT = 0.85
_SERIAL_AT = 0.92


def _file_part(image: bytes, filename: str) -> tuple[str, bytes, str]:
    if image[:8] == b"\x89PNG\r\n\x1a\n":
        return "stock.png", image, "image/png"
    name = filename if filename.lower().endswith((".jpg", ".jpeg")) else "stock.jpg"
    return name, image, "image/jpeg"


def extract_stock_photo(image: bytes, filename: str = "stock.jpg") -> dict | None:
    """Structured stock fields, or None when Sarvam is off or does not answer.

    The wire is the photo plus this schema (what to read). No ledger,
    balances, or credentials go with it. `mode=basic` is the fast invoice
    read: one pass over the printed fields.
    """
    key = (settings.sarvam_api_key or "").strip()
    if not key or not image:
        return None
    root = (settings.sarvam_base_url or "https://api.sarvam.ai").rstrip("/")
    headers = {"api-subscription-key": key}
    part = _file_part(image, filename)
    try:
        started = httpx.post(
            f"{root}/doc-ai/v1/job/extract",
            headers=headers,
            files={"file": part},
            data={
                "language": "hi-IN",
                "output_format": "json",
                "mode": "basic",
                "schema": json.dumps(_SCHEMA),
            },
            timeout=25.0,
        )
    except httpx.HTTPError:
        return None
    if started.status_code >= 400:
        return None
    job_id = str((started.json() or {}).get("job_id") or "")
    if not job_id:
        return None
    body = _wait_result(root, headers, job_id)
    if not body:
        return None
    return _fields_from_result(body)


def _wait_result(root: str, headers: dict, job_id: str) -> dict | None:
    deadline = time.monotonic() + 22.0
    status_url = f"{root}/doc-ai/v1/job/{job_id}/status"
    result_url = f"{root}/doc-ai/v1/job/{job_id}/results"
    while time.monotonic() < deadline:
        try:
            status = httpx.get(status_url, headers=headers, timeout=10.0)
        except httpx.HTTPError:
            return None
        if status.status_code >= 400:
            return None
        state = str((status.json() or {}).get("status") or "").lower()
        if state in ("failed", "rejected"):
            return None
        if state in ("completed", "partially_completed"):
            try:
                got = httpx.get(result_url, headers=headers, timeout=15.0)
            except httpx.HTTPError:
                return None
            if got.status_code >= 400:
                return None
            return got.json() or {}
        time.sleep(0.7)
    return None


def _confidence(annotations: dict, key: str) -> float | None:
    node = annotations.get(key) if isinstance(annotations, dict) else None
    if isinstance(node, dict) and node.get("confidence") is not None:
        try:
            return float(node["confidence"])
        except (TypeError, ValueError):
            return None
    if isinstance(node, list) and node and isinstance(node[0], dict):
        try:
            return float(node[0].get("confidence"))
        except (TypeError, ValueError):
            return None
    return None


def _sure(annotations: dict, key: str, bar: float) -> bool:
    score = _confidence(annotations, key)
    return score is not None and score >= bar


def _num(value) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num:  # NaN
        return None
    return num


def _bill_lines(data: dict, notes: dict) -> list[dict]:
    """Rows Sarvam returned. A missing name is dropped. Nothing is filled in."""
    raw_lines = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(raw_lines, list):
        return []
    ann = notes.get("lines") if isinstance(notes, dict) else None
    if not isinstance(ann, list):
        ann = []
    out: list[dict] = []
    seen: set[str] = set()
    for i, row in enumerate(raw_lines[:40]):
        if not isinstance(row, dict):
            continue
        line_notes = ann[i] if i < len(ann) and isinstance(ann[i], dict) else {}
        name = str(row.get("product_name") or "").strip()[:60]
        if len(name) < 2 or not any(ch.isalpha() for ch in name):
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        unsure: list[str] = []
        if not _sure(line_notes, "product_name", _KEEP_AT):
            unsure.append("name")
        qty = 0.0
        if row.get("qty") not in (None, "", 0):
            parsed = _num(row.get("qty"))
            if parsed is not None and 0 < parsed <= 9999:
                qty = parsed
            if not _sure(line_notes, "qty", _KEEP_AT):
                unsure.append("qty")
        elif not _sure(line_notes, "qty", _KEEP_AT):
            unsure.append("qty")
        rate = None
        if row.get("rate") not in (None, "", 0):
            parsed = _num(row.get("rate"))
            if parsed is not None and parsed > 0:
                rate = parsed
            if not _sure(line_notes, "rate", _KEEP_AT):
                unsure.append("rate")
        hsn = "".join(ch for ch in str(row.get("hsn") or "") if ch.isdigit())[:8]
        if hsn and len(hsn) not in (4, 6, 8):
            hsn = ""
        if hsn and not _sure(line_notes, "hsn", _KEEP_AT):
            unsure.append("hsn")
        barcode = "".join(ch for ch in str(row.get("barcode") or "") if ch.isdigit())
        if len(barcode) not in (8, 12, 13):
            barcode = ""
        unit = str(row.get("unit") or "").strip()[:12]
        item = {
            "raw_name": name,
            "qty": qty,
            "hsn": hsn,
            "barcode": barcode,
            "unit": unit,
            "uncertain": sorted(set(unsure)),
        }
        if rate is not None:
            item["rate"] = rate
        out.append(item)
    return out


def _fields_from_result(body: dict) -> dict | None:
    results = body.get("results") if isinstance(body, dict) else None
    if not isinstance(results, dict):
        results = body if isinstance(body, dict) else {}
    data = results.get("result") if isinstance(results.get("result"), dict) else results
    if not isinstance(data, dict):
        return None
    notes = results.get("annotations") if isinstance(results.get("annotations"), dict) else {}
    uncertain: list[str] = []

    def text_field(key: str, limit: int = 80) -> str:
        value = str(data.get(key) or "").strip()
        if not value:
            return ""
        if _sure(notes, key, _KEEP_AT):
            return value[:limit]
        uncertain.append(key)
        return value[:limit]

    name = text_field("product_name", 60)
    brand = text_field("brand", 40)
    hsn = "".join(ch for ch in text_field("hsn", 8) if ch.isdigit())
    if hsn and len(hsn) not in (4, 6, 8):
        hsn = ""
        uncertain.append("hsn")
    barcode = "".join(ch for ch in text_field("barcode", 14) if ch.isdigit())
    if barcode and len(barcode) not in (8, 12, 13):
        barcode = ""
    qty = 0.0
    if _sure(notes, "qty", _KEEP_AT):
        try:
            qty = float(data.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if qty < 0:
            qty = 0.0
    elif data.get("qty") not in (None, "", 0):
        uncertain.append("qty")
    rate = None
    if _sure(notes, "rate", _KEEP_AT):
        try:
            rate = float(data.get("rate"))
        except (TypeError, ValueError):
            rate = None
        if rate is not None and rate <= 0:
            rate = None
    elif data.get("rate") not in (None, "", 0):
        uncertain.append("rate")

    serials: list[str] = []
    for code in data.get("serials") or []:
        token = str(code or "").strip()
        if not token or len(token) < 4 or len(token) > 40:
            continue
        if _sure(notes, "serials", _SERIAL_AT):
            if token not in serials:
                serials.append(token)
        else:
            uncertain.append("serials")
    if qty <= 0 and serials:
        qty = float(len(serials))

    parsed_lines = _bill_lines(data, notes)
    for row in parsed_lines:
        for key in row.get("uncertain") or []:
            if key not in uncertain:
                uncertain.append(key)
    if parsed_lines:
        name = parsed_lines[0]["raw_name"]
        qty = float(parsed_lines[0]["qty"] or 0)
        if parsed_lines[0].get("hsn"):
            hsn = parsed_lines[0]["hsn"]
        rate = parsed_lines[0].get("rate")
        if parsed_lines[0].get("barcode"):
            barcode = parsed_lines[0]["barcode"]
    lines_raw = [name, brand, hsn, barcode, *serials]
    if parsed_lines:
        lines_raw = [row["raw_name"] for row in parsed_lines] + lines_raw
    raw = "\n".join(bit for bit in lines_raw if bit)
    if not raw and qty <= 0 and not parsed_lines:
        return None
    fields = {
        "raw_text": raw,
        "raw_name": name,
        "brand": brand,
        "qty": qty,
        "hsn": hsn,
        "ean": barcode,
        "barcode": barcode,
        "serials": serials,
        "batch_code": text_field("batch", 24),
        "expiry": text_field("expiry", 20),
        "rate": rate,
        "unit": text_field("unit", 12),
        "model": "",
        "kind": "bill" if parsed_lines else "product",
    }
    if parsed_lines:
        fields["lines"] = parsed_lines
    return {
        "fields": fields,
        "raw": raw,
        "uncertain": sorted(set(uncertain)),
        "source": "sarvam",
    }
