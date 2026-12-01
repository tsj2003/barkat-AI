"""GST return files from stamped bills. Not a second tax engine.

GSTR-1 JSON / spreadsheet and the GSTR-3B summary copy paise already
stored on instruments. GSTR-2B is a file the government portal gives
the shop — this module only matches that file to purchase bills.

Nothing here reads khata balances, stock on hand, profit, or bank
accounts. Those stay in the tenant database.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from xml.sax.saxutils import escape as xml_escape

from app import gst

# E-way bill: consignment value over ₹50,000. Integer paise.
EWAY_THRESHOLD_PAISE = 5_000_000
# GSTR-1 B2C large: inter-state invoice over ₹2,50,000.
B2CL_THRESHOLD_PAISE = 25_000_000

_OUTWARD = ("sale", "return")
_MARK_L = "@@M@@"
_MARK_R = "@@M@@"
_UQC = {
    "pcs": "NOS", "pc": "NOS", "nos": "NOS", "piece": "NOS", "pieces": "NOS",
    "bag": "BAG", "bags": "BAG", "kg": "KGS", "kgs": "KGS", "mtr": "MTR",
    "box": "BOX", "doz": "DOZ", "set": "SET",
}


class GstReturnError(Exception):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def require_month(month: str) -> str:
    month = (month or "").strip()
    if len(month) != 7 or month[4] != "-":
        raise GstReturnError("month YYYY-MM likho")
    year, mon = month.split("-")
    if not (year.isdigit() and mon.isdigit() and 1 <= int(mon) <= 12):
        raise GstReturnError("month YYYY-MM likho")
    return month


def rupees(paise: int) -> float:
    """Two-decimal rupees from integer paise. Portal files only."""
    text = f"{Decimal(int(paise)) / Decimal(100):.2f}"
    return float(text)


def _m(paise: int) -> str:
    return f"{_MARK_L}{Decimal(int(paise)) / Decimal(100):.2f}{_MARK_R}"


def _dumps(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, indent=2)
    return raw.replace(f'"{_MARK_L}', "").replace(f'{_MARK_R}"', "")


def _paise_of(value) -> int:
    if value is None or value == "":
        return 0
    return int((Decimal(str(value)) * Decimal(100)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP))


def _month_fp(month: str) -> str:
    year, mon = month.split("-")
    return f"{mon}{year}"


def _portal_date(iso: str) -> str:
    year, mon, day = (iso or "1970-01-01").split("-")
    return f"{day}-{mon}-{year}"


def _sheet_date(iso: str) -> str:
    import datetime
    try:
        return datetime.date.fromisoformat(iso).strftime("%d-%b-%Y")
    except ValueError:
        return iso


def _pos_label(code: str) -> str:
    code = (code or "07").strip()
    name = gst.STATE_NAMES.get(code, "Other Territory")
    return f"{code}-{name}"


def _uqc(unit: str) -> str:
    key = (unit or "").strip().lower()
    if not key:
        return "NOS"
    return _UQC.get(key, key.upper()[:3] or "NOS")


def _norm_inv(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper())


def _source_bill(sauda_json: str) -> str:
    if not sauda_json:
        return ""
    try:
        data = json.loads(sauda_json)
    except json.JSONDecodeError:
        return ""
    return str(data.get("source_bill_no") or "").strip()


def _shop(conn) -> dict:
    row = conn.execute(
        "SELECT gstin, state_code, legal_name, city, address1, pincode"
        " FROM shop WHERE id = 1"
    ).fetchone()
    if row is None:
        return {"gstin": "", "state_code": "07", "legal_name": "",
                "city": "", "address1": "", "pincode": ""}
    return {
        "gstin": (row["gstin"] or "").strip().upper(),
        "state_code": (row["state_code"] or "07").strip() or "07",
        "legal_name": row["legal_name"] or "",
        "city": row["city"] or "",
        "address1": row["address1"] or "",
        "pincode": row["pincode"] or "",
    }


def _load(conn, month: str, kinds: tuple[str, ...]) -> list:
    marks = ",".join("?" * len(kinds))
    return conn.execute(
        f"SELECT i.number, i.dated, i.kind, i.taxable_paise, i.cgst_paise,"
        f" i.sgst_paise, i.igst_paise, i.grand_total_paise, i.lines_json,"
        f" COALESCE(p.name, '') AS party_name,"
        f" COALESCE(p.gstin, '') AS party_gstin,"
        f" COALESCE(p.state_code, '') AS party_state,"
        f" COALESCE(p.place, '') AS party_place,"
        f" COALESCE(d.sauda_json, '') AS sauda_json"
        f" FROM instruments i"
        f" LEFT JOIN parties p ON p.id = i.party_id"
        f" LEFT JOIN drafts d ON d.id = i.draft_id"
        f" WHERE i.kind IN ({marks}) AND i.dated LIKE ?"
        f" ORDER BY i.dated, i.number",
        (*kinds, month + "%"),
    ).fetchall()


def _pos(row, shop_code: str) -> str:
    gstin = (row["party_gstin"] or "").strip().upper()
    if len(gstin) >= 2 and gstin[:2].isdigit():
        return gstin[:2]
    state = (row["party_state"] or "").strip()
    if len(state) >= 2 and state[:2].isdigit():
        return state[:2]
    return shop_code or "07"


def _rate_num(raw) -> float:
    try:
        rate = float(raw)
    except (TypeError, ValueError):
        rate = 0.0
    if abs(rate - round(rate)) < 1e-9:
        return float(int(round(rate)))
    return float(f"{rate:.2f}")


def _fit_lines(row, sign: int) -> list[dict]:
    """Line paise, then the last line absorbs the header difference.

    Header paise on the instrument are the book. We do not recompute GST.
    """
    header = {
        "taxable": int(row["taxable_paise"] or 0) * sign,
        "cgst": int(row["cgst_paise"] or 0) * sign,
        "sgst": int(row["sgst_paise"] or 0) * sign,
        "igst": int(row["igst_paise"] or 0) * sign,
    }
    lines: list[dict] = []
    try:
        raw_lines = json.loads(row["lines_json"] or "[]")
    except json.JSONDecodeError:
        raw_lines = []
    for ln in raw_lines:
        if not isinstance(ln, dict):
            continue
        sku = ln.get("sku") if isinstance(ln.get("sku"), dict) else {}
        lines.append({
            "hsn": str((sku.get("hsn") or ln.get("hsn") or "")).strip(),
            "desc": str(sku.get("name") or ln.get("raw_name") or "")[:30],
            "qty": float(ln.get("qty") or 0) * sign,
            "unit": _uqc(str(sku.get("unit") or ln.get("unit") or "")),
            "rate": _rate_num(sku.get("gst_rate") if sku.get("gst_rate") is not None
                              else ln.get("gst_rate")),
            "taxable": int(ln.get("taxable_paise") or 0) * sign,
            "cgst": int(ln.get("cgst_paise") or 0) * sign,
            "sgst": int(ln.get("sgst_paise") or 0) * sign,
            "igst": int(ln.get("igst_paise") or 0) * sign,
        })
    if not lines:
        lines.append({
            "hsn": "", "desc": "", "qty": 0, "unit": "NOS", "rate": 0,
            "taxable": 0, "cgst": 0, "sgst": 0, "igst": 0,
        })
    for key in ("taxable", "cgst", "sgst", "igst"):
        delta = header[key] - sum(int(ln[key]) for ln in lines)
        if delta:
            lines[-1][key] = int(lines[-1][key]) + delta
    return lines


def _by_rate(lines: list[dict]) -> list[dict]:
    acc: dict[float, dict] = {}
    for ln in lines:
        rate = ln["rate"]
        bucket = acc.setdefault(rate, {
            "rate": rate, "taxable": 0, "cgst": 0, "sgst": 0, "igst": 0,
            "qty": 0.0, "hsn": "", "desc": "", "unit": "NOS",
        })
        bucket["taxable"] += int(ln["taxable"])
        bucket["cgst"] += int(ln["cgst"])
        bucket["sgst"] += int(ln["sgst"])
        bucket["igst"] += int(ln["igst"])
        bucket["qty"] += float(ln["qty"])
        if not bucket["hsn"] and ln["hsn"]:
            bucket["hsn"] = ln["hsn"]
        if not bucket["desc"] and ln["desc"]:
            bucket["desc"] = ln["desc"]
        if ln["unit"]:
            bucket["unit"] = ln["unit"]
    return list(acc.values())


def _abs_rates(rates: list[dict]) -> list[dict]:
    out = []
    for rate in rates:
        out.append({
            "rate": rate["rate"],
            "taxable_paise": abs(int(rate["taxable"])),
            "cgst_paise": abs(int(rate["cgst"])),
            "sgst_paise": abs(int(rate["sgst"])),
            "igst_paise": abs(int(rate["igst"])),
            "qty": abs(float(rate["qty"])),
            "hsn": rate.get("hsn") or "",
            "desc": rate.get("desc") or "",
            "unit": rate.get("unit") or "NOS",
        })
    return out


def _money_block(taxable: int, cgst: int, sgst: int, igst: int, grand: int) -> dict:
    return {
        "taxable_paise": int(taxable),
        "cgst_paise": int(cgst),
        "sgst_paise": int(sgst),
        "igst_paise": int(igst),
        "grand_total_paise": int(grand),
    }


def _add(block: dict, row: dict, sign: int = 1) -> None:
    block["taxable_paise"] += int(row["taxable_paise"] or 0) * sign
    block["cgst_paise"] += int(row["cgst_paise"] or 0) * sign
    block["sgst_paise"] += int(row["sgst_paise"] or 0) * sign
    block["igst_paise"] += int(row["igst_paise"] or 0) * sign
    block["grand_total_paise"] += int(row["grand_total_paise"] or 0) * sign


def summary(conn, month: str) -> dict:
    """B2B, B2C, HSN, purchases, and a 3B summary. Paise, not rupees."""
    month = require_month(month)
    shop = _shop(conn)
    shop_code = shop["state_code"]
    b2b: list[dict] = []
    b2cl: list[dict] = []
    credit_notes: list[dict] = []
    b2c_acc: dict[tuple, dict] = {}
    hsn_acc: dict[tuple, dict] = {}
    outward = _money_block(0, 0, 0, 0, 0)
    nil = _money_block(0, 0, 0, 0, 0)

    for row in _load(conn, month, _OUTWARD):
        sign = -1 if row["kind"] == "return" else 1
        gstin = (row["party_gstin"] or "").strip().upper()
        pos = _pos(row, shop_code)
        grand = int(row["grand_total_paise"] or 0)
        tax = (int(row["cgst_paise"] or 0) + int(row["sgst_paise"] or 0)
               + int(row["igst_paise"] or 0))
        target = outward if tax else nil
        _add(target, row, sign)
        lines = _fit_lines(row, sign)
        rates = _by_rate(lines)
        for ln in lines:
            key = (ln["hsn"] or "—", ln["rate"], ln["unit"])
            bucket = hsn_acc.setdefault(key, {
                "hsn": ln["hsn"] or "—", "rate": ln["rate"], "uqc": ln["unit"],
                "desc": ln["desc"], "qty": 0.0,
                "taxable_paise": 0, "cgst_paise": 0, "sgst_paise": 0,
                "igst_paise": 0,
            })
            bucket["qty"] += float(ln["qty"])
            bucket["taxable_paise"] += int(ln["taxable"])
            bucket["cgst_paise"] += int(ln["cgst"])
            bucket["sgst_paise"] += int(ln["sgst"])
            bucket["igst_paise"] += int(ln["igst"])
            if not bucket["desc"] and ln["desc"]:
                bucket["desc"] = ln["desc"]
        registered = len(gstin) == 15
        inter = pos != shop_code
        if row["kind"] == "return" and registered:
            section = "cdnr"
        elif row["kind"] == "return":
            section = "cdnur"
        elif registered:
            section = "b2b"
        elif inter and grand > B2CL_THRESHOLD_PAISE:
            section = "b2cl"
        else:
            section = "b2c"
        head = {
            "number": row["number"],
            "dated": row["dated"],
            "party": row["party_name"] or "—",
            "gstin": gstin,
            "pos": pos,
            "pos_label": _pos_label(pos),
            "taxable_paise": abs(int(row["taxable_paise"] or 0)),
            "cgst_paise": abs(int(row["cgst_paise"] or 0)),
            "sgst_paise": abs(int(row["sgst_paise"] or 0)),
            "igst_paise": abs(int(row["igst_paise"] or 0)),
            "grand_total_paise": abs(grand),
            "rates": _abs_rates(rates),
        }
        if section == "b2b":
            b2b.append(head)
        elif section == "b2cl":
            b2cl.append(head)
        elif section in ("cdnr", "cdnur"):
            head["note_type"] = "C"
            head["section"] = section
            credit_notes.append(head)
        else:
            supply = "INTER" if inter else "INTRA"
            for rate in rates:
                key = (pos, rate["rate"], supply)
                bucket = b2c_acc.setdefault(key, {
                    "pos": pos, "pos_label": _pos_label(pos),
                    "rate": rate["rate"], "supply": supply,
                    "taxable_paise": 0, "cgst_paise": 0, "sgst_paise": 0,
                    "igst_paise": 0,
                })
                bucket["taxable_paise"] += int(rate["taxable"])
                bucket["cgst_paise"] += int(rate["cgst"])
                bucket["sgst_paise"] += int(rate["sgst"])
                bucket["igst_paise"] += int(rate["igst"])

    purchases = []
    itc = _money_block(0, 0, 0, 0, 0)
    for row in _load(conn, month, ("purchase", "purchase_return")):
        sign = -1 if row["kind"] == "purchase_return" else 1
        _add(itc, row, sign)
        gstin = (row["party_gstin"] or "").strip().upper()
        purchases.append({
            "number": row["number"],
            "dated": row["dated"],
            "kind": row["kind"],
            "party": row["party_name"] or "—",
            "gstin": gstin,
            "source_bill_no": _source_bill(row["sauda_json"]),
            "taxable_paise": int(row["taxable_paise"] or 0) * sign,
            "cgst_paise": int(row["cgst_paise"] or 0) * sign,
            "sgst_paise": int(row["sgst_paise"] or 0) * sign,
            "igst_paise": int(row["igst_paise"] or 0) * sign,
            "grand_total_paise": int(row["grand_total_paise"] or 0) * sign,
        })

    hsn_rows = sorted(hsn_acc.values(), key=lambda r: (r["hsn"], r["rate"]))
    for row in hsn_rows:
        qty = row["qty"]
        row["qty"] = int(qty) if abs(qty - round(qty)) < 1e-6 else round(qty, 3)
    b2c = sorted(b2c_acc.values(), key=lambda r: (r["pos"], r["rate"]))
    return {
        "month": month,
        "fp": _month_fp(month),
        "gstin": shop["gstin"],
        "privacy": "return_only",
        "gstr2b": "import_only",
        "b2b": b2b,
        "b2c": b2c,
        "b2cl": b2cl,
        "credit_notes": credit_notes,
        "hsn": hsn_rows,
        "purchases": purchases,
        "gstr3b": {
            "outward_taxable_paise": outward,
            "outward_nil_paise": nil,
            "itc_books_paise": itc,
            "itc_is_gstr2b": False,
        },
    }


def _itm(rate: dict, num: int) -> dict:
    return {
        "num": num,
        "itm_det": {
            "rt": rate["rate"],
            "txval": _m(rate["taxable_paise"]),
            "iamt": _m(rate["igst_paise"]),
            "camt": _m(rate["cgst_paise"]),
            "samt": _m(rate["sgst_paise"]),
            "csamt": _m(0),
        },
    }


def gstr1_portal(conn, month: str) -> dict:
    """GST offline-tool GSTR-1 JSON. Upload file — not the shop book."""
    data = summary(conn, month)
    out: dict = {
        "gstin": data["gstin"],
        "fp": data["fp"],
        "gt": 0,
        "cur_gt": 0,
    }
    b2b_groups: dict[str, list] = {}
    for doc in data["b2b"]:
        inv = {
            "inum": doc["number"],
            "idt": _portal_date(doc["dated"]),
            "val": _m(doc["grand_total_paise"]),
            "pos": doc["pos"],
            "rchrg": "N",
            "inv_typ": "R",
            "itms": [_itm(rate, i) for i, rate in enumerate(doc["rates"], start=1)]
            or [_itm({
                "rate": 0, "taxable_paise": doc["taxable_paise"],
                "igst_paise": doc["igst_paise"], "cgst_paise": doc["cgst_paise"],
                "sgst_paise": doc["sgst_paise"],
            }, 1)],
        }
        b2b_groups.setdefault(doc["gstin"], []).append(inv)
    if b2b_groups:
        out["b2b"] = [{"ctin": ctin, "inv": invs}
                      for ctin, invs in b2b_groups.items()]
    if data["b2cl"]:
        by_pos: dict[str, list] = {}
        for doc in data["b2cl"]:
            by_pos.setdefault(doc["pos"], []).append({
                "inum": doc["number"],
                "idt": _portal_date(doc["dated"]),
                "val": _m(doc["grand_total_paise"]),
                "itms": [_itm(rate, i) for i, rate in enumerate(doc["rates"], start=1)],
            })
        out["b2cl"] = [{"pos": pos, "inv": invs} for pos, invs in by_pos.items()]
    if data["b2c"]:
        out["b2cs"] = [{
            "sply_ty": row["supply"],
            "rt": row["rate"],
            "typ": "OE",
            "pos": row["pos"],
            "txval": _m(row["taxable_paise"]),
            "iamt": _m(row["igst_paise"]),
            "camt": _m(row["cgst_paise"]),
            "samt": _m(row["sgst_paise"]),
            "csamt": _m(0),
        } for row in data["b2c"]]
    cdnr: dict[str, list] = {}
    cdnur = []
    for doc in data["credit_notes"]:
        note = {
            "ntty": "C",
            "nt_num": doc["number"],
            "nt_dt": _portal_date(doc["dated"]),
            "pos": doc["pos"],
            "rchrg": "N",
            "val": _m(doc["grand_total_paise"]),
            "itms": [_itm(rate, i) for i, rate in enumerate(doc["rates"], start=1)],
        }
        if doc["section"] == "cdnr":
            note["inv_typ"] = "R"
            cdnr.setdefault(doc["gstin"], []).append(note)
        else:
            note["typ"] = "B2CS"
            cdnur.append(note)
    if cdnr:
        out["cdnr"] = [{"ctin": ctin, "nt": notes} for ctin, notes in cdnr.items()]
    if cdnur:
        out["cdnur"] = cdnur
    if data["hsn"]:
        out["hsn"] = {"data": [{
            "num": i,
            "hsn_sc": row["hsn"] if row["hsn"] != "—" else "",
            "desc": row["desc"],
            "uqc": row["uqc"],
            "qty": row["qty"],
            "rt": row["rate"],
            "txval": _m(row["taxable_paise"]),
            "iamt": _m(row["igst_paise"]),
            "camt": _m(row["cgst_paise"]),
            "samt": _m(row["sgst_paise"]),
            "csamt": _m(0),
        } for i, row in enumerate(data["hsn"], start=1)]}
    return out


def gstr1_json_text(conn, month: str) -> str:
    return _dumps(gstr1_portal(conn, month)) + "\n"


def gstr3b_portal(conn, month: str) -> dict:
    """Summary a shopkeeper can copy onto GSTR-3B. Barkat does not file it.

    ITC here is the purchase register. It is not government GSTR-2B.
    """
    data = summary(conn, month)
    outward = data["gstr3b"]["outward_taxable_paise"]
    itc = data["gstr3b"]["itc_books_paise"]
    return {
        "gstin": data["gstin"],
        "fp": data["fp"],
        "table_3_1_outward_taxable": {
            "txval": _m(outward["taxable_paise"]),
            "iamt": _m(outward["igst_paise"]),
            "camt": _m(outward["cgst_paise"]),
            "samt": _m(outward["sgst_paise"]),
            "csamt": _m(0),
        },
        "purchase_itc_from_bills_not_gstr2b": {
            "txval": _m(itc["taxable_paise"]),
            "iamt": _m(itc["igst_paise"]),
            "camt": _m(itc["cgst_paise"]),
            "samt": _m(itc["sgst_paise"]),
            "csamt": _m(0),
        },
        "note": (
            "Outward tax is from sales bills of this business. "
            "Purchase ITC is from purchase bills in Barkat, not from "
            "government GSTR-2B. Match 2B before claiming ITC. "
            "Barkat does not file this on the GST portal."
        ),
    }


def gstr3b_json_text(conn, month: str) -> str:
    return _dumps(gstr3b_portal(conn, month)) + "\n"


def _sheet_rate_rows(doc: dict) -> list[dict]:
    rates = doc.get("rates") or [{
        "rate": "",
        "taxable_paise": doc["taxable_paise"],
        "cgst_paise": doc["cgst_paise"],
        "sgst_paise": doc["sgst_paise"],
        "igst_paise": doc["igst_paise"],
    }]
    return rates


def gstr1_xlsx(conn, month: str) -> bytes:
    """Spreadsheet with the offline tool's column names for b2b/b2cs/hsn."""
    data = summary(conn, month)
    b2b = [[
        "GSTIN/UIN of Recipient", "Receiver Name", "Invoice Number",
        "Invoice date", "Invoice Value", "Place Of Supply", "Reverse Charge",
        "Applicable % of Tax Rate", "Invoice Type", "E-Commerce GSTIN",
        "Rate", "Taxable Value", "Cess Amount",
    ]]
    for doc in data["b2b"]:
        for rate in _sheet_rate_rows(doc):
            b2b.append([
                doc["gstin"], doc["party"], doc["number"],
                _sheet_date(doc["dated"]), rupees(doc["grand_total_paise"]),
                doc["pos_label"], "N", "", "Regular", "",
                rate["rate"], rupees(rate["taxable_paise"]), 0,
            ])
    b2cs = [[
        "Type", "Place Of Supply", "Applicable % of Tax Rate", "Rate",
        "Taxable Value", "Cess Amount", "E-Commerce GSTIN",
    ]]
    for row in data["b2c"]:
        b2cs.append([
            "OE", row["pos_label"], "", row["rate"],
            rupees(row["taxable_paise"]), 0, "",
        ])
    b2cl = [[
        "Invoice Number", "Invoice date", "Invoice Value", "Place Of Supply",
        "Applicable % of Tax Rate", "Rate", "Taxable Value", "Cess Amount",
        "E-Commerce GSTIN",
    ]]
    for doc in data["b2cl"]:
        for rate in _sheet_rate_rows(doc):
            b2cl.append([
                doc["number"], _sheet_date(doc["dated"]),
                rupees(doc["grand_total_paise"]), doc["pos_label"], "",
                rate["rate"], rupees(rate["taxable_paise"]), 0, "",
            ])
    cdnr = [[
        "GSTIN/UIN of Recipient", "Receiver Name", "Note Number", "Note Date",
        "Note Type", "Place Of Supply", "Reverse Charge", "Note Supply Type",
        "Note Value", "Applicable % of Tax Rate", "Rate", "Taxable Value",
        "Cess Amount",
    ]]
    for doc in data["credit_notes"]:
        if doc["section"] != "cdnr":
            continue
        for rate in _sheet_rate_rows(doc):
            cdnr.append([
                doc["gstin"], doc["party"], doc["number"],
                _sheet_date(doc["dated"]), "C", doc["pos_label"], "N",
                "Regular", rupees(doc["grand_total_paise"]), "",
                rate["rate"], rupees(rate["taxable_paise"]), 0,
            ])
    hsn = [[
        "HSN", "Description", "UQC", "Total Quantity", "Total Value",
        "Rate", "Taxable Value", "Integrated Tax Amount",
        "Central Tax Amount", "State/UT Tax Amount", "Cess Amount",
    ]]
    for row in data["hsn"]:
        total = (row["taxable_paise"] + row["cgst_paise"] + row["sgst_paise"]
                 + row["igst_paise"])
        hsn.append([
            row["hsn"], row["desc"], row["uqc"], row["qty"], rupees(total),
            row["rate"], rupees(row["taxable_paise"]), rupees(row["igst_paise"]),
            rupees(row["cgst_paise"]), rupees(row["sgst_paise"]), 0,
        ])
    return _xlsx([
        ("b2b", b2b), ("b2cs", b2cs), ("b2cl", b2cl),
        ("cdnr", cdnr), ("hsn", hsn),
    ])


def _is_invoice(node: dict) -> bool:
    for key in node:
        flat = re.sub(r"[^a-z0-9]", "", str(key).lower())
        if flat in {"inum", "invoiceno", "invoicenumber"}:
            return True
    return False


def _invoice_field(node: dict, names: set[str]):
    for key, value in node.items():
        flat = re.sub(r"[^a-z0-9]", "", str(key).lower())
        if flat in names:
            return value
    return None


def _invoice_from(node: dict, ctin: str) -> dict:
    inum = str(_invoice_field(node, {"inum", "invoiceno", "invoicenumber"}) or "")
    items = node.get("items") or node.get("itms") or []
    taxable = cgst = sgst = igst = 0
    if isinstance(items, list) and items:
        for item in items:
            if not isinstance(item, dict):
                continue
            det = item.get("itm_det") if isinstance(item.get("itm_det"), dict) else item
            taxable += _paise_of(det.get("txval") if det.get("txval") is not None
                                 else det.get("taxable"))
            cgst += _paise_of(det.get("cgst") if det.get("cgst") is not None
                              else det.get("camt"))
            sgst += _paise_of(det.get("sgst") if det.get("sgst") is not None
                              else det.get("samt"))
            igst += _paise_of(det.get("igst") if det.get("igst") is not None
                              else det.get("iamt"))
    else:
        taxable = _paise_of(_invoice_field(node, {"txval", "taxable", "taxablevalue"}))
        cgst = _paise_of(_invoice_field(node, {"cgst", "camt"}))
        sgst = _paise_of(_invoice_field(node, {"sgst", "samt"}))
        igst = _paise_of(_invoice_field(node, {"igst", "iamt"}))
    gstin = str(_invoice_field(node, {"ctin", "gstin", "suppliergstin"}) or ctin or "")
    return {
        "invoice_no": inum.strip(),
        "gstin": gstin.strip().upper(),
        "taxable_paise": taxable,
        "cgst_paise": cgst,
        "sgst_paise": sgst,
        "igst_paise": igst,
        "grand_total_paise": _paise_of(
            _invoice_field(node, {"val", "total", "invoicevalue"})),
    }


def _walk_invoices(node, ctin: str, out: list) -> None:
    if isinstance(node, list):
        for item in node:
            _walk_invoices(item, ctin, out)
        return
    if not isinstance(node, dict):
        return
    found = _invoice_field(node, {"ctin", "suppliergstin"})
    next_ctin = str(found or ctin or "").strip().upper()
    if _is_invoice(node):
        out.append(_invoice_from(node, next_ctin))
        return
    for value in node.values():
        _walk_invoices(value, next_ctin, out)


def _parse_2b_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for raw in reader:
        mapped = {}
        for key, value in raw.items():
            flat = re.sub(r"[^a-z0-9]", "", str(key or "").lower())
            mapped[flat] = value
        node = {
            "inum": mapped.get("inum") or mapped.get("invoiceno")
            or mapped.get("invoicenumber") or "",
            "ctin": mapped.get("ctin") or mapped.get("gstin")
            or mapped.get("suppliergstin") or "",
            "txval": mapped.get("txval") or mapped.get("taxable")
            or mapped.get("taxablevalue") or 0,
            "cgst": mapped.get("cgst") or mapped.get("camt") or 0,
            "sgst": mapped.get("sgst") or mapped.get("samt") or 0,
            "igst": mapped.get("igst") or mapped.get("iamt") or 0,
            "val": mapped.get("val") or mapped.get("total")
            or mapped.get("invoicevalue") or 0,
        }
        if str(node["inum"]).strip():
            rows.append(_invoice_from(node, node["ctin"]))
    return rows


def parse_gstr2b(text: str) -> list[dict]:
    """Government 2B JSON (nested b2b/inv) or a CSV with the same columns."""
    body = (text or "").strip()
    if not body:
        raise GstReturnError("GSTR-2B file khali hai")
    if body[0] in "{[":
        try:
            data = json.loads(body)
        except json.JSONDecodeError as e:
            raise GstReturnError("GSTR-2B JSON nahi khula") from e
        found: list[dict] = []
        _walk_invoices(data, "", found)
        return [row for row in found if row["invoice_no"]]
    return _parse_2b_csv(body)


def _tax_paise(row: dict) -> int:
    return (int(row.get("cgst_paise") or 0) + int(row.get("sgst_paise") or 0)
            + int(row.get("igst_paise") or 0))


def match_gstr2b(conn, month: str, text: str) -> dict:
    """Match a downloaded GSTR-2B file to purchase bills. Does not file 2B."""
    month = require_month(month)
    portal_rows = parse_gstr2b(text)
    books: dict[tuple[str, str], dict] = {}
    book_list = []
    for row in _load(conn, month, ("purchase",)):
        gstin = (row["party_gstin"] or "").strip().upper()
        source = _source_bill(row["sauda_json"])
        item = {
            "number": row["number"],
            "invoice_no": source or row["number"],
            "gstin": gstin,
            "taxable_paise": int(row["taxable_paise"] or 0),
            "cgst_paise": int(row["cgst_paise"] or 0),
            "sgst_paise": int(row["sgst_paise"] or 0),
            "igst_paise": int(row["igst_paise"] or 0),
            "grand_total_paise": int(row["grand_total_paise"] or 0),
        }
        book_list.append(item)
        keys = []
        if source:
            keys.append((gstin, _norm_inv(source)))
        keys.append((gstin, _norm_inv(row["number"])))
        for key in keys:
            if key[0] and key[1]:
                books.setdefault(key, item)
    seen: set[str] = set()
    rows = []
    matched = mismatch = missing_books = 0
    for portal in portal_rows:
        key = (portal["gstin"], _norm_inv(portal["invoice_no"]))
        book = books.get(key)
        if book is None:
            missing_books += 1
            rows.append({
                "invoice_no": portal["invoice_no"],
                "gstin": portal["gstin"],
                "status": "missing_in_books",
                "books_number": "",
                "books_taxable_paise": None,
                "portal_taxable_paise": portal["taxable_paise"],
                "delta_taxable_paise": portal["taxable_paise"],
                "books_tax_paise": None,
                "portal_tax_paise": _tax_paise(portal),
            })
            continue
        seen.add(book["number"])
        delta = int(portal["taxable_paise"]) - int(book["taxable_paise"])
        tax_diff = (
            int(portal["cgst_paise"]) != int(book["cgst_paise"])
            or int(portal["sgst_paise"]) != int(book["sgst_paise"])
            or int(portal["igst_paise"]) != int(book["igst_paise"])
            or delta != 0
        )
        status = "mismatch" if tax_diff else "matched"
        if tax_diff:
            mismatch += 1
        else:
            matched += 1
        rows.append({
            "invoice_no": portal["invoice_no"],
            "gstin": portal["gstin"],
            "status": status,
            "books_number": book["number"],
            "books_taxable_paise": book["taxable_paise"],
            "portal_taxable_paise": portal["taxable_paise"],
            "delta_taxable_paise": delta,
            "books_tax_paise": _tax_paise(book),
            "portal_tax_paise": _tax_paise(portal),
        })
    missing_2b = 0
    for book in book_list:
        if book["number"] in seen:
            continue
        missing_2b += 1
        rows.append({
            "invoice_no": book["invoice_no"],
            "gstin": book["gstin"],
            "status": "missing_in_2b",
            "books_number": book["number"],
            "books_taxable_paise": book["taxable_paise"],
            "portal_taxable_paise": None,
            "delta_taxable_paise": -int(book["taxable_paise"]),
            "books_tax_paise": _tax_paise(book),
            "portal_tax_paise": None,
        })
    return {
        "month": month,
        "generates_2b": False,
        "source": "gstr2b_import",
        "note": (
            "GSTR-2B is the government inward statement. "
            "Barkat matches a file you downloaded. It does not create 2B."
        ),
        "matched": matched,
        "mismatch": mismatch,
        "missing_in_books": missing_books,
        "missing_in_2b": missing_2b,
        "rows": rows,
    }


def _col(index: int) -> str:
    n = index + 1
    letters = ""
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _sheet_xml(rows: list[list]) -> str:
    body = ["<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>",
            "<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"><sheetData>"]
    for r_i, row in enumerate(rows, start=1):
        cells = []
        for c_i, value in enumerate(row):
            ref = f"{_col(c_i)}{r_i}"
            if isinstance(value, bool):
                value = "Y" if value else "N"
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cells.append(f"<c r=\"{ref}\"><v>{value}</v></c>")
            else:
                cells.append(
                    f"<c r=\"{ref}\" t=\"inlineStr\"><is><t>"
                    f"{xml_escape(str(value))}</t></is></c>"
                )
        body.append(f"<row r=\"{r_i}\">{''.join(cells)}</row>")
    body.append("</sheetData></worksheet>")
    return "".join(body)


def _xlsx(sheets: list[tuple[str, list[list]]]) -> bytes:
    overrides = [
        "<Override PartName=\"/xl/workbook.xml\" "
        "ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml\"/>"
    ]
    for i in range(1, len(sheets) + 1):
        overrides.append(
            f"<Override PartName=\"/xl/worksheets/sheet{i}.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml\"/>"
        )
    content_types = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
        "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>"
        "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
        + "".join(overrides) + "</Types>"
    )
    rels = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">"
        "<Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"xl/workbook.xml\"/>"
        "</Relationships>"
    )
    sheet_tags = []
    wb_rels = [
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>",
        "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">",
    ]
    for i, (name, _rows) in enumerate(sheets, start=1):
        sheet_tags.append(
            f"<sheet name=\"{xml_escape(name)}\" sheetId=\"{i}\" r:id=\"rId{i}\"/>"
        )
        wb_rels.append(
            f"<Relationship Id=\"rId{i}\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet\" Target=\"worksheets/sheet{i}.xml\"/>"
        )
    wb_rels.append("</Relationships>")
    workbook = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" "
        "xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\">"
        f"<sheets>{''.join(sheet_tags)}</sheets></workbook>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr("[Content_Types].xml", content_types)
        zipped.writestr("_rels/.rels", rels)
        zipped.writestr("xl/workbook.xml", workbook)
        zipped.writestr("xl/_rels/workbook.xml.rels", "".join(wb_rels))
        for i, (_name, rows) in enumerate(sheets, start=1):
            zipped.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(rows))
    return buf.getvalue()
