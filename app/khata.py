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
    op = conn.execute(
        "SELECT opening_paise FROM parties WHERE id = ?", (party_id,)
    ).fetchone()
    extra = int((op["opening_paise"] if op else 0) or 0)
    if extra > 0:
        buckets["60+"] += extra
        outstanding += extra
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
        "SELECT id, name, place, phone, khata_balance, opening_paise FROM parties"
        " WHERE id = ?",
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
    open_p = int(p["opening_paise"] or 0)
    if open_p:
        lines.append(KhataLedgerLine(
            ts="", entry_type="debit" if open_p > 0 else "credit",
            amount_paise=abs(open_p), balance_after_paise=open_p,
            number="OPENING", dated="", kind="sale", pay_mode="udhaar",
            text=f"OPENING · {gst.format_rs(open_p)}",
        ))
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
        phone=p["phone"] or "",
        balance_paise=p["khata_balance"],
        outstanding_udhaar_paise=outstanding, aging=aging, lines=lines,
    )


def whatsapp_hisaab(party_id: str, shop_name: str = "Bol"):
    """One WhatsApp text a shopkeeper can forward. Not a GSTR. Not a ledger dump."""
    from urllib.parse import quote

    from app.models import WhatsappHisaabOut

    led = ledger(party_id)
    shop_name = (shop_name or "Bol").strip() or "Bol"
    today = date.today().strftime("%d %b %Y")
    lines = [shop_name, f"{led.name} ka hisaab ({today})", ""]
    if led.balance_paise > 0:
        lines.append(f"Unse lena: {gst.format_rs(led.balance_paise)}")
    elif led.balance_paise < 0:
        lines.append(f"Humne dena: {gst.format_rs(-led.balance_paise)}")
    else:
        lines.append("Hisaab saaf.")
    if led.outstanding_udhaar_paise:
        lines.append(f"Udhaar baki: {gst.format_rs(led.outstanding_udhaar_paise)}")
        for bucket, amt in led.aging.items():
            if amt:
                lines.append(f"  {bucket} din: {gst.format_rs(amt)}")
    if led.lines:
        last = led.lines[-1]
        lines.append(f"Aakhri: {last.number} ({last.dated})")
    lines += ["", "Bol se bheja. ye GSTR nahi hai."]
    text = "\n".join(lines)
    return WhatsappHisaabOut(
        party_id=led.party_id, name=led.name, text=text,
        wa_url="https://wa.me/?text=" + quote(text),
    )


def month_pulse(month: str | None = None):
    """Hindi pad line: is mahine kitna becha, khareeda, lena. Not a trial balance."""
    from app.models import MonthPulseOut

    d = date.today()
    month = month or f"{d.year:04d}-{d.month:02d}"
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT kind, SUM(grand_total_paise) AS s FROM instruments"
        " WHERE dated LIKE ? GROUP BY kind",
        (month + "%",),
    ).fetchall()
    by = {r["kind"]: int(r["s"] or 0) for r in rows}
    lena = sum(p.outstanding_udhaar_paise for p in summary().parties
               if p.outstanding_udhaar_paise > 0)
    return MonthPulseOut(
        month=month,
        becha_paise=by.get("sale", 0),
        khareeda_paise=by.get("purchase", 0),
        aaya_paise=by.get("receipt", 0),
        diya_paise=by.get("payment", 0),
        lena_paise=lena,
    )
