"""खाता — the trust organ. Every debit and credit, aged honestly.

Sign convention (never flip): parties.khata_balance +ve = THEY OWE US (lena).
Sale debit raises it; return/receipt credits lower it; purchases push it
negative (dena — we owe them).

Buckets are 0-7 / 8-30 / 31-60 / 60+ days from the stamp date, udhaar
instruments only. Return credits pay off the OLDEST udhaar bill first
(FIFO) — the way a munim strikes off the purana hisaab before the naya.
"""
from __future__ import annotations

from datetime import date

from app import db, gst
from app.models import (
    KhataLedgerLine,
    KhataLedgerOut,
    KhataListOut,
    KhataListRow,
)
from app.stamping import KHATA_VERB, PAY_LABEL

BUCKETS = ("0-7", "8-30", "31-60", "60+")


def _bucket(days: int) -> str:
    if days <= 7:
        return "0-7"
    if days <= 30:
        return "8-30"
    if days <= 60:
        return "31-60"
    return "60+"


def _aging(conn, party_id: str) -> tuple[dict[str, int], int]:
    """udhaar sales age OPEN amounts (grand minus receipt settlements) from
    stamp date; return credits eat the oldest remainder first.
    Returns (buckets, outstanding_total) in paise."""
    rows = conn.execute(
        "SELECT i.grand_total_paise, i.dated, i.kind, i.pay_mode,"
        " COALESCE((SELECT SUM(s.amount_paise) FROM settlements s"
        "           WHERE s.sale_instrument_id = i.id), 0) AS settled"
        " FROM instruments i WHERE i.party_id = ?"
        " ORDER BY i.dated ASC, i.id ASC",
        (party_id,),
    ).fetchall()
    debts: list[tuple[int, int]] = []      # (age_days, open paise) udhaar sales
    credits = 0                            # returns are the credit pool
    for r in rows:
        if r["kind"] == "return":
            credits += r["grand_total_paise"]
        elif r["kind"] == "sale" and r["pay_mode"] == "udhaar":
            open_amt = r["grand_total_paise"] - r["settled"]
            if open_amt > 0:
                age = (date.today() - date.fromisoformat(r["dated"])).days
                debts.append((age, open_amt))
    buckets = {b: 0 for b in BUCKETS}
    outstanding = 0
    for age, amount in debts:              # FIFO: purana hisaab pehle
        pay = min(credits, amount)
        amount -= pay
        credits -= pay
        if amount:
            buckets[_bucket(age)] += amount
            outstanding += amount
    return buckets, outstanding


def _last_bill(conn, party_id: str):
    return conn.execute(
        "SELECT number, dated FROM instruments WHERE party_id = ?"
        " ORDER BY id DESC LIMIT 1",
        (party_id,),
    ).fetchone()


def summary() -> KhataListOut:
    conn = db.get_conn()
    parties = conn.execute(
        "SELECT id, name, place, khata_balance FROM parties"
        " ORDER BY khata_balance DESC, name"
    ).fetchall()
    rows: list[KhataListRow] = []
    for p in parties:
        aging, outstanding = _aging(conn, p["id"])
        lb = _last_bill(conn, p["id"])
        rows.append(KhataListRow(
            party_id=p["id"], name=p["name"], place=p["place"],
            balance_paise=p["khata_balance"],
            outstanding_udhaar_paise=outstanding,
            last_bill_number=lb["number"] if lb else "",
            last_bill_dated=lb["dated"] if lb else "",
            aging=aging,
        ))
    total = sum(r.balance_paise for r in rows)
    return KhataListOut(total_balance_paise=total, parties=rows)


def ledger(party_id: str) -> KhataLedgerOut:
    """Running khata for one party — every line carries its invoice number."""
    conn = db.get_conn()
    p = conn.execute(
        "SELECT id, name, place, khata_balance FROM parties WHERE id = ?",
        (party_id,),
    ).fetchone()
    if p is None:
        raise KeyError(party_id)
    aging, outstanding = _aging(conn, party_id)
    krows = conn.execute(
        "SELECT k.*, i.number, i.dated AS bill_dated, i.kind, i.pay_mode"
        " FROM khata_lines k JOIN instruments i ON i.id = k.instrument_id"
        " WHERE k.party_id = ? ORDER BY k.id ASC",
        (party_id,),
    ).fetchall()
    lines: list[KhataLedgerLine] = []
    for k in krows:
        verb = KHATA_VERB.get(k["kind"]) or PAY_LABEL[k["pay_mode"]]
        lines.append(KhataLedgerLine(
            ts=k["ts"], entry_type=k["entry_type"],
            amount_paise=k["amount_paise"],
            balance_after_paise=k["balance_after_paise"],
            number=k["number"], dated=k["bill_dated"],
            kind=k["kind"], pay_mode=k["pay_mode"],
            text=f"{k['number']} · {verb} {gst.format_rs(k['amount_paise'])}",
        ))
    return KhataLedgerOut(
        party_id=p["id"], name=p["name"], place=p["place"],
        balance_paise=p["khata_balance"],
        outstanding_udhaar_paise=outstanding, aging=aging, lines=lines,
    )
