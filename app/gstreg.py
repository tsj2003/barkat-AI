"""GST / CA register — the one artifact the munim WhatsApps to the CA.

Every SALE and SALE RETURN of a month: number, date, party, GSTIN, HSN,
taxable, CGST/SGST/IGST, grand. CSV for the CA's own software; we do not
file anything anywhere.
"""
from __future__ import annotations

import csv
import io
import json

from app import db


def month_rows(month: str) -> list[dict]:
    """month = 'YYYY-MM'. Rows are instruments; HSN comes from lines_json."""
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT i.*, p.name AS party_name, p.gstin AS party_gstin"
        " FROM instruments i LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.kind IN ('sale', 'return') AND i.dated LIKE ?"
        " ORDER BY i.dated ASC, i.id ASC",
        (f"{month}-%",),
    ).fetchall()
    out = []
    for r in rows:
        hsns = sorted({ln["sku"]["hsn"] for ln in json.loads(r["lines_json"])
                       if ln.get("sku", {}).get("hsn")} - {""})
        out.append({
            "number": r["number"],
            "dated": r["dated"],
            "kind": r["kind"],
            "party": r["party_name"] or "(?)",
            "gstin": r["party_gstin"] or "",
            "hsn": ", ".join(hsns),
            "taxable_paise": r["taxable_paise"],
            "cgst_paise": r["cgst_paise"],
            "sgst_paise": r["sgst_paise"],
            "igst_paise": r["igst_paise"],
            "round_off_paise": r["round_off_paise"] or 0,
            "grand_total_paise": r["grand_total_paise"],
        })
    return out


def month_totals(rows: list[dict]) -> dict:
    keys = ("taxable_paise", "cgst_paise", "sgst_paise",
            "igst_paise", "round_off_paise", "grand_total_paise")
    return {k: sum(r[k] for r in rows) for k in keys}


def month_csv(month: str) -> str:
    """CSV in rupees-with-paise strings a CA can open without crying."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Number", "Date", "Kind", "Party", "GSTIN", "HSN",
                "Taxable", "CGST", "SGST", "IGST", "Round Off", "Grand Total"])
    for r in month_rows(month):
        w.writerow([
            r["number"], r["dated"], r["kind"], r["party"], r["gstin"],
            r["hsn"],
            *(f"{r[k] / 100:.2f}" for k in (
                "taxable_paise", "cgst_paise", "sgst_paise",
                "igst_paise", "round_off_paise", "grand_total_paise")),
        ])
    return buf.getvalue()
