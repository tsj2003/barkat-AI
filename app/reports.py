"""Reports from canonical instruments / stock / khata.

Never invent charts. Tenant isolation is the doorkeeper book.
Quotations are not sales and never appear here.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta
from typing import Any

from app import db, khata, observability, stock as stockmod
from app.cache_redis import get_json, set_json


KINDS = ("sales", "stock", "outstanding", "gst")


class ReportError(Exception):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def _parse_day(raw: str, fallback: str) -> str:
    t = (raw or "").strip()[:10]
    if len(t) == 10 and t[4] == "-" and t[7] == "-":
        date.fromisoformat(t)
        return t
    return fallback


def _month_bounds(month: str | None) -> tuple[str, str]:
    today = date.today()
    if month and len(month) >= 7 and month[4] == "-":
        y, m = int(month[:4]), int(month[5:7])
        start = date(y, m, 1)
        if m == 12:
            end = date(y, 12, 31)
        else:
            end = date(y, m + 1, 1) - timedelta(days=1)
        return start.isoformat(), end.isoformat()
    start = today.replace(day=1)
    return start.isoformat(), today.isoformat()


def _sales(date_from: str, date_to: str) -> dict[str, Any]:
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT i.id, i.number, i.dated, i.kind, i.pay_mode,"
        " i.taxable_paise, i.cgst_paise, i.sgst_paise, i.igst_paise,"
        " i.round_off_paise, i.grand_total_paise, i.party_id,"
        " COALESCE(p.name, '') AS party_name"
        " FROM instruments i LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.kind IN ('sale', 'return')"
        " AND i.dated >= ? AND i.dated <= ?"
        " ORDER BY i.dated ASC, i.id ASC",
        (date_from, date_to),
    ).fetchall()
    out_rows = []
    totals = {
        "taxable_paise": 0, "cgst_paise": 0, "sgst_paise": 0,
        "igst_paise": 0, "grand_total_paise": 0, "bill_count": 0,
        "return_count": 0, "return_paise": 0,
    }
    for r in rows:
        sign = -1 if r["kind"] == "return" else 1
        grand = int(r["grand_total_paise"] or 0) * sign
        taxable = int(r["taxable_paise"] or 0) * sign
        row = {
            "instrument_id": int(r["id"]),
            "number": r["number"],
            "dated": r["dated"],
            "kind": r["kind"],
            "pay_mode": r["pay_mode"],
            "party_id": r["party_id"],
            "party_name": r["party_name"] or "—",
            "taxable_paise": taxable,
            "cgst_paise": int(r["cgst_paise"] or 0) * sign,
            "sgst_paise": int(r["sgst_paise"] or 0) * sign,
            "igst_paise": int(r["igst_paise"] or 0) * sign,
            "grand_total_paise": grand,
        }
        out_rows.append(row)
        totals["taxable_paise"] += taxable
        totals["cgst_paise"] += int(r["cgst_paise"] or 0) * sign
        totals["sgst_paise"] += int(r["sgst_paise"] or 0) * sign
        totals["igst_paise"] += int(r["igst_paise"] or 0) * sign
        totals["grand_total_paise"] += grand
        if r["kind"] == "return":
            totals["return_count"] += 1
            totals["return_paise"] += int(r["grand_total_paise"] or 0)
        else:
            totals["bill_count"] += 1
    return {"kind": "sales", "from": date_from, "to": date_to,
            "totals": totals, "rows": out_rows}


def _stock() -> dict[str, Any]:
    cards = stockmod.stock_cards(db.get_conn())
    rows = []
    value = 0
    low = 0
    for c in cards:
        qty = float(c.get("qty") or 0)
        reorder = float(c.get("reorder_qty") or 0)
        sourced = bool(c.get("value_sourced"))
        vp = int(c.get("value_paise") or 0) if sourced else 0
        value += vp
        is_low = (reorder > 0 and qty <= reorder) or (reorder <= 0 and qty <= 0)
        if is_low:
            low += 1
        rows.append({
            "sku_id": c.get("id"),
            "name": c.get("name"),
            "qty": qty,
            "unit": c.get("unit") or "",
            "reorder_qty": reorder,
            "barcode": c.get("barcode") or "",
            "value_paise": vp if sourced else None,
            "value_sourced": sourced,
            "low": is_low,
        })
    return {
        "kind": "stock",
        "totals": {
            "sku_count": len(rows),
            "low_stock_count": low,
            "value_paise": value,
        },
        "rows": rows,
    }


def _outstanding() -> dict[str, Any]:
    summary = khata.summary()
    rows = []
    lena = 0
    dena = 0
    for p in summary.parties:
        bal = int(p.balance_paise or 0)
        if bal == 0:
            continue
        if bal > 0:
            lena += bal
        else:
            dena += -bal
        rows.append({
            "party_id": p.party_id,
            "name": p.name,
            "place": p.place or "",
            "balance_paise": bal,
        })
    rows.sort(key=lambda r: abs(r["balance_paise"]), reverse=True)
    return {
        "kind": "outstanding",
        "totals": {
            "lena_paise": lena,
            "dena_paise": dena,
            "party_count": len(rows),
            "total_balance_paise": int(summary.total_balance_paise or 0),
        },
        "rows": rows,
    }


def _gst(date_from: str, date_to: str) -> dict[str, Any]:
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT i.number, i.dated, i.kind, i.taxable_paise, i.cgst_paise,"
        " i.sgst_paise, i.igst_paise, i.grand_total_paise, i.lines_json,"
        " COALESCE(p.name, '') AS party_name, COALESCE(p.gstin, '') AS gstin"
        " FROM instruments i LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.kind IN ('sale', 'return')"
        " AND i.dated >= ? AND i.dated <= ?"
        " ORDER BY i.dated ASC, i.id ASC",
        (date_from, date_to),
    ).fetchall()
    by_hsn: dict[str, dict[str, int]] = {}
    docs = []
    totals = {
        "taxable_paise": 0, "cgst_paise": 0, "sgst_paise": 0,
        "igst_paise": 0, "grand_total_paise": 0,
    }
    for r in rows:
        sign = -1 if r["kind"] == "return" else 1
        taxable = int(r["taxable_paise"] or 0) * sign
        cgst = int(r["cgst_paise"] or 0) * sign
        sgst = int(r["sgst_paise"] or 0) * sign
        igst = int(r["igst_paise"] or 0) * sign
        grand = int(r["grand_total_paise"] or 0) * sign
        totals["taxable_paise"] += taxable
        totals["cgst_paise"] += cgst
        totals["sgst_paise"] += sgst
        totals["igst_paise"] += igst
        totals["grand_total_paise"] += grand
        hsns: list[str] = []
        try:
            for ln in json.loads(r["lines_json"] or "[]"):
                h = ((ln.get("sku") or {}).get("hsn") or ln.get("hsn") or "").strip()
                if h:
                    hsns.append(h)
                    bucket = by_hsn.setdefault(h, {
                        "hsn": h, "taxable_paise": 0, "cgst_paise": 0,
                        "sgst_paise": 0, "igst_paise": 0, "grand_total_paise": 0,
                    })
                    line_tax = int(ln.get("taxable_paise") or 0) * sign
                    bucket["taxable_paise"] += line_tax
                    bucket["cgst_paise"] += int(ln.get("cgst_paise") or 0) * sign
                    bucket["sgst_paise"] += int(ln.get("sgst_paise") or 0) * sign
                    bucket["igst_paise"] += int(ln.get("igst_paise") or 0) * sign
                    bucket["grand_total_paise"] += int(
                        ln.get("line_total_paise") or 0) * sign
        except (TypeError, json.JSONDecodeError):
            pass
        docs.append({
            "number": r["number"],
            "dated": r["dated"],
            "kind": r["kind"],
            "party_name": r["party_name"] or "—",
            "gstin": r["gstin"] or "",
            "hsn": ", ".join(sorted(set(hsns))),
            "taxable_paise": taxable,
            "cgst_paise": cgst,
            "sgst_paise": sgst,
            "igst_paise": igst,
            "grand_total_paise": grand,
        })
    hsn_rows = sorted(by_hsn.values(), key=lambda x: x["hsn"])
    return {
        "kind": "gst",
        "from": date_from,
        "to": date_to,
        "totals": totals,
        "rows": docs,
        "by_hsn": hsn_rows,
    }


def build(kind: str, date_from: str = "", date_to: str = "",
          month: str = "", business_id: str = "") -> dict[str, Any]:
    k = (kind or "sales").strip().lower()
    if k not in KINDS:
        raise ReportError(f"report '{kind}' nahi — sales/stock/outstanding/gst")
    start, end = _month_bounds(month or None)
    start = _parse_day(date_from, start)
    end = _parse_day(date_to, end)
    if start > end:
        raise ReportError("from date to se pehle honi chahiye")
    cache_key = ""
    if business_id:
        cache_key = f"reports:{business_id}:{k}:{start}:{end}"
        hit = get_json(cache_key)
        if hit is not None:
            observability.inc("reports_cache_hits")
            return hit
    observability.inc("reports_cache_misses")
    with observability.timer("reports_query"):
        if k == "sales":
            payload = _sales(start, end)
        elif k == "stock":
            payload = _stock()
        elif k == "outstanding":
            payload = _outstanding()
        else:
            payload = _gst(start, end)
    payload["source"] = "instruments"
    payload["includes_quotations"] = False
    if cache_key:
        set_json(cache_key, payload, ttl_seconds=20)
    return payload


_CSV_HIDDEN = ("party_id", "instrument_id", "sku_id")


def _paise_to_rupees_str(paise: int) -> str:
    """Exact paise/100 for shop CSV — no float, no 'paise' label."""
    sign = "-" if paise < 0 else ""
    n = abs(int(paise))
    rupees, leftover = divmod(n, 100)
    return f"{sign}{rupees}.{leftover:02d}"


def _csv_header(key: str) -> str:
    if key == "paise" or key.endswith("_paise"):
        return key[: -len("_paise")] if key.endswith("_paise") else key
    return key


def to_csv(payload: dict) -> str:
    """Shop-facing CSV: money columns are rupees (2 decimals), headers without paise.

    JSON reports keep integer paise. CA exports (/api/ca/*) are a separate contract.
    """
    buf = io.StringIO()
    rows = payload.get("rows") or []
    if not rows:
        buf.write("empty\n")
        return buf.getvalue()
    keys = [k for k in rows[0].keys() if k not in _CSV_HIDDEN]
    fieldnames = [_csv_header(k) for k in keys]
    w = csv.DictWriter(buf, fieldnames=fieldnames)
    w.writeheader()
    for r in rows:
        out = {}
        for k in keys:
            h = _csv_header(k)
            v = r.get(k, "")
            if k == "paise" or k.endswith("_paise"):
                out[h] = "" if v in (None, "") else _paise_to_rupees_str(int(v))
            elif v is None:
                out[h] = ""
            else:
                out[h] = v
        w.writerow(out)
    return buf.getvalue()
