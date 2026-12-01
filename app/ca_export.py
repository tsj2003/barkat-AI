"""CA ka dabba — jo munim/CA maangta hai, bina Tally ke Tally ban gaya.

CLAUDE.md ka niyam yaad hai: pad par Tally button NAHI. Ye GST/CA room ka
EXPORT hai — CA apne TallyPrime me khud import karega (Gateway of Tally →
Import Data → Vouchers). Hum kisi ki company me kuch push nahi karte.

- tally_xml(month): mahine ke saare vouchers TallyPrime XML me (As-Voucher
  mode, accounting-only — stock Bol me rehta hai). Dates YYYYMMDD, har
  voucher me Dr total == Cr total, warna Tally import thuk deta hai.
- purchase_csv(month): input register (Rule 56 / GSTR-2B reconciliation).
- hsn_csv(month): HSN-wise taxable + tax (GSTR-1 Table 12 ka khana).

Sources: help.tallysolutions.com/sample-xml (voucher envelope),
cadialogue.in + gstcouncil.gov.in (CA ki document list) — RESEARCH.md §14.
"""
from __future__ import annotations

import io
import json
import xml.sax.saxutils as sx

from app import gst

# kind -> (Tally VCHTYPE, Dr ledger, Cr ledger(s) ka base)
VoucherSpec = {
    "sale":            ("Sales",       None,            "Sales Account"),
    "return":          ("Credit Note", "Sales Account", None),
    "receipt":         ("Receipt",     None,            None),
    "payment":         ("Payment",     None,            None),
    "purchase":        ("Purchase",    "Purchase Account", None),
    "purchase_return": ("Debit Note",  None,            "Purchase Account"),
}

DUTY_LEDGERS = {"cgst": "CGST", "sgst": "SGST", "igst": "IGST"}
CASH_LEDGER = "Cash"
BANK_LEDGER = "Bank"
ROUND_OFF_LEDGER = "Round Off"


def _rupees(paise: int) -> str:
    return f"{paise / 100:.2f}"


def _entry(ledger: str, amount_paise: int, positive: bool) -> str:
    """Tally convention: Dr = ISDEEMEDPOSITIVE Yes + NEGATIVE amount."""
    amt = -abs(amount_paise) / 100 if positive else abs(amount_paise) / 100
    deem = "Yes" if positive else "No"
    return ("      <ALLLEDGERENTRIES.LIST>\n"
            f"        <LEDGERNAME>{sx.escape(ledger)}</LEDGERNAME>\n"
            f"        <ISDEEMEDPOSITIVE>{deem}</ISDEEMEDPOSITIVE>\n"
            f"        <AMOUNT>{amt:.2f}</AMOUNT>\n"
            "      </ALLLEDGERENTRIES.LIST>")


def _ledger_split(rows: list, sh_code: str) -> dict[str, int]:
    """Ek voucher ki GST lines rate-wise jod kar CGST/SGST/IGST me."""
    out = {"taxable": 0, "cgst": 0, "sgst": 0, "igst": 0}
    for r in rows:
        out["taxable"] += r["taxable_paise"]
        out["cgst"] += r["cgst_paise"]
        out["sgst"] += r["sgst_paise"]
        out["igst"] += r["igst_paise"]
    return out


def _voucher_xml(kind: str, row, gst_split: dict, party: str,
                 drawer_ledger: str) -> str:
    vchtype, dr_ledger, cr_ledger = VoucherSpec[kind]
    grand = row["grand_total_paise"]
    entries: list[str] = []

    if kind == "sale":
        entries.append(_entry(party, grand, True))                 # party Dr
        entries.append(_entry(cr_ledger, gst_split["taxable"], False))
        for key in ("cgst", "sgst", "igst"):
            if gst_split[key]:
                entries.append(_entry(DUTY_LEDGERS[key], gst_split[key], False))
    elif kind == "return":
        entries.append(_entry(party, grand, False))                # party Cr
        entries.append(_entry(dr_ledger, gst_split["taxable"], True))
        for key in ("cgst", "sgst", "igst"):
            if gst_split[key]:
                entries.append(_entry(DUTY_LEDGERS[key], gst_split[key], True))
    elif kind == "receipt":
        entries.append(_entry(drawer_ledger, grand, True))         # paisa aaya
        entries.append(_entry(party, grand, False))
    elif kind == "payment":
        entries.append(_entry(party, grand, True))
        entries.append(_entry(drawer_ledger, grand, False))
    elif kind == "purchase":
        entries.append(_entry(dr_ledger, gst_split["taxable"], True))
        for key in ("cgst", "sgst", "igst"):
            if gst_split[key]:
                entries.append(_entry(DUTY_LEDGERS[key], gst_split[key], True))
        entries.append(_entry(party, grand, False))                # supplier Cr
    elif kind == "purchase_return":
        entries.append(_entry(party, grand, True))
        entries.append(_entry(cr_ledger, gst_split["taxable"], False))
        for key in ("cgst", "sgst", "igst"):
            if gst_split[key]:
                entries.append(_entry(DUTY_LEDGERS[key], gst_split[key], False))

    # grand is nearest-rupee; taxable+tax is exact. Tally thuk deta hai
    # jab Dr != Cr — Round Off ledger khaata hai (Section 170 residue).
    ro = int(row["round_off_paise"] or 0)
    if ro and kind in ("sale", "return", "purchase", "purchase_return"):
        party_dr = kind in ("sale", "purchase_return")
        extra_dr = (ro < 0) if party_dr else (ro > 0)
        entries.append(_entry(ROUND_OFF_LEDGER, abs(ro), extra_dr))

    ymd = row["dated"].replace("-", "")
    return ("    <TALLYMESSAGE xmlns:UDF=\"TallyUDF\">\n"
            f"     <VOUCHER VCHTYPE=\"{vchtype}\" ACTION=\"Create\""
            " OBJVIEW=\"Accounting Voucher View\">\n"
            f"      <DATE>{ymd}</DATE>\n"
            f"      <VOUCHERTYPENAME>{vchtype}</VOUCHERTYPENAME>\n"
            f"      <VOUCHERNUMBER>{sx.escape(row['number'])}</VOUCHERNUMBER>\n"
            f"      <PARTYLEDGERNAME>{sx.escape(party)}</PARTYLEDGERNAME>\n"
            "      <PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>\n"
            + "\n".join(entries) + "\n"
            "     </VOUCHER>\n"
            "    </TALLYMESSAGE>")


def month_vouchers(conn, month: str) -> list[dict]:
    """Mahine ke saare instruments + party naam + per-line GST split."""
    srow = conn.execute("SELECT state_code FROM shop WHERE id = 1").fetchone()
    shop_code = (srow["state_code"] if srow else "07") or "07"
    rows = conn.execute(
        "SELECT i.*, p.name AS party_name, p.state_code AS party_state,"
        " p.gstin AS party_gstin"
        " FROM instruments i LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.dated LIKE ? ORDER BY i.dated, i.id",
        (month + "%",),
    ).fetchall()
    out = []
    for r in rows:
        # Stamped paise are the book. Recompute nahi — inclusive B2C
        # identity aur CGST/SGST split HAAN ke baad hi sach hai.
        split = {"taxable": r["taxable_paise"] or 0,
                 "cgst": r["cgst_paise"] or 0,
                 "sgst": r["sgst_paise"] or 0,
                 "igst": r["igst_paise"] or 0}
        out.append({**dict(r), "split": split,
                    "party_name": r["party_name"] or "Sundry Debtor"})
    return out


def tally_xml(conn, month: str) -> str:
    """Mahine ka poora import — ek ENVELOPE, N vouchers."""
    vouchers: list[str] = []
    for r in month_vouchers(conn, month):
        kind = r["kind"]
        if kind not in VoucherSpec:
            continue                            # contra v1: Tally me haath se
        if kind in ("sale", "return", "purchase", "purchase_return"):
            split = r["split"]
        else:
            split = {"taxable": r["grand_total_paise"], "cgst": 0, "sgst": 0,
                     "igst": 0}
        if kind in ("receipt", "payment"):
            drawer = BANK_LEDGER if r["pay_mode"] == "bank" else CASH_LEDGER
        else:
            drawer = ""
        vouchers.append(_voucher_xml(kind, r, split, r["party_name"], drawer))

    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
            "<ENVELOPE>\n"
            " <HEADER>\n"
            "  <TALLYREQUEST>Import Data</TALLYREQUEST>\n"
            " </HEADER>\n"
            " <BODY><IMPORTDATA>\n"
            "  <REQUESTDESC>\n"
            "   <REPORTNAME>Vouchers</REPORTNAME>\n"
            "  </REQUESTDESC>\n"
            "  <REQUESTDATA>\n"
            + "\n".join(vouchers) + "\n"
            "  </REQUESTDATA>\n"
            " </IMPORTDATA></BODY>\n"
            "</ENVELOPE>\n")


def purchase_csv(conn, month: str) -> str:
    """Input register — GSTR-2B milaan ke liye CA ka khana."""
    buf = io.StringIO()
    buf.write("Invoice No,Date,Supplier,GSTIN,Taxable,CGST,SGST,IGST,Total\n")
    for r in month_vouchers(conn, month):
        if r["kind"] not in ("purchase", "purchase_return"):
            continue
        s = r["split"]
        sign = -1 if r["kind"] == "purchase_return" else 1
        buf.write(f"{r['number']},{r['dated']},"
                  f"\"{r['party_name']}\",\"\","
                  f"{_rupees(sign * s['taxable'])},"
                  f"{_rupees(sign * s['cgst'])},"
                  f"{_rupees(sign * s['sgst'])},"
                  f"{_rupees(sign * s['igst'])},"
                  f"{_rupees(sign * r['grand_total_paise'])}\n")
    return buf.getvalue()


def hsn_csv(conn, month: str) -> str:
    """GSTR-1 Table 12 ka khana: HSN-wise taxable + tax."""
    srow = conn.execute("SELECT state_code FROM shop WHERE id = 1").fetchone()
    shop_code = (srow["state_code"] if srow else "07") or "07"
    agg: dict[str, dict] = {}
    for r in month_vouchers(conn, month):
        if r["kind"] not in ("sale", "return"):
            continue
        sign = -1 if r["kind"] == "return" else 1
        for ln in json.loads(r["lines_json"] or "[]"):
            sku = ln.get("sku") or {}
            hsn = (sku.get("hsn") or "").strip() or "—"
            taxable = round(ln.get("taxable_paise", 0))
            rate = sku.get("gst_rate", 18) if sku.get("gst_rate") is not None else 18
            if ln.get("cgst_paise") or ln.get("sgst_paise") or ln.get("igst_paise"):
                cg = round(ln.get("cgst_paise") or 0)
                sg = round(ln.get("sgst_paise") or 0)
                ig = round(ln.get("igst_paise") or 0)
            else:
                pos = gst.supply_state(
                    r.get("party_gstin") or "", r["party_state"] or "", shop_code)
                gst_amt = round(ln.get("gst_amount_paise") or 0)
                if gst_amt:
                    cg, sg, ig = gst.split_collected(gst_amt, pos, shop_code)
                else:
                    cg, sg, ig = gst.split_gst(taxable, rate, pos, shop_code)
            key = f"{hsn}|{rate:g}"
            a = agg.setdefault(key, {"hsn": hsn, "rate": rate, "taxable": 0,
                                     "cgst": 0, "sgst": 0, "igst": 0})
            a["taxable"] += sign * taxable
            a["cgst"] += sign * cg
            a["sgst"] += sign * sg
            a["igst"] += sign * ig
    buf = io.StringIO()
    buf.write("HSN,Rate%,Taxable,CGST,SGST,IGST\n")
    for a in sorted(agg.values(), key=lambda x: (x["hsn"], x["rate"])):
        buf.write(f"{a['hsn']},{a['rate']:g},{_rupees(a['taxable'])},"
                  f"{_rupees(a['cgst'])},{_rupees(a['sgst'])},"
                  f"{_rupees(a['igst'])}\n")
    return buf.getvalue()
