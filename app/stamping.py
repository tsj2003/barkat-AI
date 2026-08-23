"""THE STAMP — Layer 1.

Until this file runs, nothing is a bill. One transaction draws the number,
writes the instrument, moves the khata (and stock, and settlements), logs
the event, writes the gold pair, flips the draft to stamped. A second HAAN
on the same draft finds the instrument already there and hands back the
SAME bill — idempotent by construction, not by discipline.

Money is recomputed here, inside the transaction, from the stored sauda —
never trusted from anywhere else.

KHATA SIGN CONVENTION (write it once, never flip it):
  parties.khata_balance +ve = THEY OWE US (lena), -ve = we owe them (dena).
    sale            -> debit,  +grand : lena up
    return          -> credit, -grand : sales return, lena down
    receipt         -> credit, -grand : they paid us, lena down
    payment         -> debit,  +grand : we paid them / kharcha, dena down
    purchase        -> credit, -grand : we owe the supplier, dena up
    purchase_return -> debit,  +grand : supplier returns our money, dena down
  contra touches no khata at all.

NUMBER SERIES (Rule 46(b): tax serial <= 16 chars, consecutive per FY):
  sale + return            {prefix}-{year}-{seq:05d}   (invoice_seq, GST clean)
  receipt + payment        {prefix}-P-{year}-{seq:05d} (voucher_seq 'receipt')
  purchase + purchase_ret  {prefix}-K-{year}-{seq:05d} (voucher_seq 'purchase')
  contra                   {prefix}-C-{year}-{seq:05d} (voucher_seq 'contra')

CONTRA pay_mode names the drawer the money LEFT: deposit ('bank mein dale')
= cash pays, bank receives; withdrawal ('bank se nikaale') = bank pays.
"""
from __future__ import annotations

import json
from datetime import date

from app import db, extract, gst, pdf, shop as shop_row
from app.extract import DraftError
from app.models import (
    KhataLineOut,
    Sauda,
    StampOut,
    TodayBill,
    TodayOut,
)

PAY_LABEL = {"cash": "cash", "udhaar": "udhaar", "bank": "bank transfer"}

# pad-facing verb per kind (sale falls back to PAY_LABEL)
KHATA_VERB = {
    "return": "se wapas (credit)",
    "receipt": "ne diya — pavti (credit)",
    "payment": "ko diya (debit)",
    "purchase": "se khareeda (dena)",
    "purchase_return": "ko vapas kiya (debit)",
}

# which side of the khata this kind hits
KHATA_ENTRY = {
    "sale": "debit", "return": "credit",
    "receipt": "credit", "payment": "debit",
    "purchase": "credit", "purchase_return": "debit",
}
ENTRY_SIGN = {"debit": 1, "credit": -1}

# dibiya cash/bank flow: money IN (+) or OUT (-) of the pay_mode drawer
FLOW_SIGN = {"sale": 1, "return": -1, "receipt": 1,
             "payment": -1, "purchase": -1, "purchase_return": 1}

# stock moves only on stamped goods kinds (drafts never touch stock)
STOCK_SIGN = {"sale": -1, "return": 1, "purchase": 1, "purchase_return": -1}

NEEDS_ITEMS = ("sale", "return", "purchase", "purchase_return")
NEEDS_PAPER = ("sale", "return", "receipt", "purchase", "purchase_return")


def _recompute(row):
    """DraftOut recomputed from stored sauda — Python does all arithmetic."""
    sauda = Sauda.model_validate_json(row["sauda_json"])
    spoken = db.get_conn().execute(
        "SELECT raw_text FROM utterances WHERE id = ?", (row["utterance_id"],)
    ).fetchone()["raw_text"]
    return extract.compose(0, row["utterance_id"], spoken, sauda,
                           row["extractor"])


def _next_tax_seq(c, fy: int) -> int:
    c.execute("INSERT OR IGNORE INTO invoice_seq (fy_year, last) VALUES (?, 0)",
              (fy,))
    c.execute("UPDATE invoice_seq SET last = last + 1 WHERE fy_year = ?", (fy,))
    return c.execute("SELECT last FROM invoice_seq WHERE fy_year = ?",
                     (fy,)).fetchone()[0]


def _next_voucher_seq(c, series: str, fy: int) -> int:
    c.execute(
        "INSERT OR IGNORE INTO voucher_seq (series, fy_year, last)"
        " VALUES (?, ?, 0)", (series, fy))
    c.execute(
        "UPDATE voucher_seq SET last = last + 1"
        " WHERE series = ? AND fy_year = ?", (series, fy))
    return c.execute(
        "SELECT last FROM voucher_seq WHERE series = ? AND fy_year = ?",
        (series, fy)).fetchone()[0]


def _number_for(c, prefix: str, fy: int, kind: str) -> str:
    if kind in ("sale", "return"):
        seq = _next_tax_seq(c, fy)
        return f"{prefix}-{fy}-{seq:05d}"
    series, tag = {
        "receipt": ("receipt", "P"), "payment": ("receipt", "P"),
        "purchase": ("purchase", "K"), "purchase_return": ("purchase", "K"),
        "contra": ("contra", "C"),
    }[kind]
    seq = _next_voucher_seq(c, series, fy)
    return f"{prefix}-{tag}-{fy}-{seq:05d}"


def _settle_fifo(c, receipt_id: int, party_id: str, amount_paise: int) -> None:
    """Receipt strikes off the OLDEST unpaid udhaar bill first. The owner is
    never asked which bill; leftovers stay as party credit (negative owe)."""
    remaining = amount_paise
    open_sales = c.execute(
        "SELECT i.id, i.grand_total_paise,"
        " COALESCE((SELECT SUM(s.amount_paise) FROM settlements s"
        "           WHERE s.sale_instrument_id = i.id), 0) AS settled"
        " FROM instruments i"
        " WHERE i.party_id = ? AND i.kind = 'sale' AND i.pay_mode = 'udhaar'"
        " ORDER BY i.dated ASC, i.id ASC",
        (party_id,),
    ).fetchall()
    for s in open_sales:
        if remaining <= 0:
            break
        open_amt = s["grand_total_paise"] - s["settled"]
        pay = min(open_amt, remaining)
        if pay > 0:
            c.execute(
                "INSERT INTO settlements (receipt_id, sale_instrument_id,"
                " amount_paise) VALUES (?, ?, ?)",
                (receipt_id, s["id"], pay),
            )
            remaining -= pay


def _stamp_out(conn, instrument_id: int, already_stamped: bool) -> StampOut:
    r = conn.execute(
        "SELECT * FROM instruments WHERE id = ?", (instrument_id,)
    ).fetchone()
    kl = conn.execute(
        "SELECT * FROM khata_lines WHERE instrument_id = ? ORDER BY id DESC LIMIT 1",
        (instrument_id,),
    ).fetchone()
    khata = None
    if kl is not None:
        pname = conn.execute(
            "SELECT name FROM parties WHERE id = ?", (r["party_id"],)
        ).fetchone()["name"]
        verb = KHATA_VERB.get(r["kind"]) or PAY_LABEL[r["pay_mode"]]
        khata = KhataLineOut(
            entry_type=kl["entry_type"],
            amount_paise=kl["amount_paise"],
            balance_after_paise=kl["balance_after_paise"],
            text=f"{pname} {verb} {gst.format_rs(kl['amount_paise'])}",
        )
    return StampOut(
        instrument_id=r["id"], number=r["number"], dated=r["dated"],
        kind=r["kind"], pay_mode=r["pay_mode"],
        grand_total_paise=r["grand_total_paise"],
        pdf_url=f"/invoices/{r['number']}.pdf" if r["pdf_path"] else "",
        khata=khata, already_stamped=already_stamped,
    )


def stamp(draft_id: int) -> StampOut:
    with db.tx() as c:
        row = c.execute(
            "SELECT * FROM drafts WHERE id = ?", (draft_id,)
        ).fetchone()
        if row is None:
            raise DraftError(f"draft {draft_id} nahi mila")

        already = c.execute(
            "SELECT id FROM instruments WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        if already is not None:              # double-clicked HAAN: same bill
            return _stamp_out(c, already["id"], already_stamped=True)
        if row["status"] == "voided":
            raise DraftError("ye draft void ho chuka hai")

        out = _recompute(row)
        if out.questions:
            raise DraftError("sawaal pehle jawab do: " + "; ".join(out.questions))

        kind = out.kind
        sh = shop_row.current(c)
        prefix = sh["invoice_prefix"] or "JUNIA"

        grand = out.totals.grand_total_paise
        if kind in NEEDS_ITEMS and not out.lines:
            raise DraftError("bill adhura hai")
        if out.party.id is None and kind != "contra":
            raise DraftError("bill adhura hai")
        if grand <= 0:
            raise DraftError("rakam zero hai — bill adhura hai")

        fy = date.today().year
        number = _number_for(c, prefix, fy, kind)
        dated = date.today().isoformat()

        pdf_path_value = ""
        if kind in NEEDS_PAPER:
            pdf.render(number=number, dated=dated, draft=out)  # fail -> no stamp
            pdf_path_value = f"invoices/{number}.pdf"

        t = out.totals
        cur = c.execute(
            "INSERT INTO instruments (number, fy_year, draft_id, kind,"
            " party_id, dated, lines_json, taxable_paise, cgst_paise,"
            " sgst_paise, igst_paise, round_off_paise, grand_total_paise,"
            " pay_mode, pdf_path)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                number, fy, draft_id, kind, out.party.id, dated,
                json.dumps([ln.model_dump() for ln in out.lines],
                           ensure_ascii=False),
                t.taxable_paise, t.cgst_paise, t.sgst_paise, t.igst_paise,
                t.round_off_paise, grand, out.pay_mode, pdf_path_value,
            ),
        )
        instr_id = cur.lastrowid

        # stock moves only on stamped paper, never on drafts
        if kind in STOCK_SIGN:
            for ln in out.lines:
                if ln.sku.id and ln.qty:
                    c.execute(
                        "UPDATE skus SET qty = qty + ? WHERE id = ?",
                        (STOCK_SIGN[kind] * ln.qty, ln.sku.id),
                    )
        if kind in ("sale", "purchase"):
            for ln in out.lines:             # the counter teaches the bhav too
                if ln.sku.id and ln.rate is not None:
                    c.execute(
                        "UPDATE skus SET last_rate = ? WHERE id = ?",
                        (ln.rate, ln.sku.id),
                    )

        if kind != "contra":
            entry = KHATA_ENTRY[kind]
            bal = c.execute(
                "SELECT khata_balance FROM parties WHERE id = ?",
                (out.party.id,)).fetchone()["khata_balance"]
            balance = bal + ENTRY_SIGN[entry] * grand
            c.execute("UPDATE parties SET khata_balance = ? WHERE id = ?",
                      (balance, out.party.id))
            c.execute(
                "INSERT INTO khata_lines (party_id, instrument_id, entry_type,"
                " amount_paise, balance_after_paise) VALUES (?, ?, ?, ?, ?)",
                (out.party.id, instr_id, entry, grand, balance),
            )
            if kind == "receipt":
                _settle_fifo(c, instr_id, out.party.id, grand)

        c.execute("UPDATE drafts SET status = 'stamped' WHERE id = ?", (draft_id,))
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('stamped', 'instrument', ?, ?)",
            (instr_id, json.dumps({"number": number, "kind": kind,
                                   "pay_mode": out.pay_mode,
                                   "grand_total_paise": grand})),
        )

        # gold: ONLY a confirmed stamp lands here. Voided drafts never do.
        c.execute(
            "INSERT INTO gold_pairs (kind, raw_text, sauda_json, extractor,"
            " shop_state_code) VALUES (?, ?, ?, ?, ?)",
            (
                kind,
                db.get_conn().execute(
                    "SELECT raw_text FROM utterances WHERE id = ?",
                    (row["utterance_id"],),
                ).fetchone()["raw_text"],
                row["sauda_json"],
                row["extractor"],
                sh["state_code"] or "07",
            ),
        )
        return _stamp_out(c, instr_id, already_stamped=False)


def void(draft_id: int) -> None:
    """Only an OPEN draft dies here. Stamped bills need their own ritual (Layer 2)."""
    with db.tx() as c:
        row = c.execute("SELECT status FROM drafts WHERE id = ?",
                        (draft_id,)).fetchone()
        if row is None:
            raise DraftError(f"draft {draft_id} nahi mila")
        if row["status"] == "stamped":
            raise DraftError("stamped bill yahin nahi toota — alag se dekhenge")
        if row["status"] == "voided":
            return                              # NAHI clicked twice: fine
        c.execute("UPDATE drafts SET status = 'voided' WHERE id = ?", (draft_id,))
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('voided', 'draft', ?, ?)",
            (draft_id, json.dumps({"by": "owner"})),
        )


def day_buckets(conn, d: str) -> tuple[dict[str, int], int]:
    """Drawer math for one date. Contra swaps drawers; udhaar bucket stays
    lena-side only (purchases on udhaar are dena, not drawer business)."""
    rows = conn.execute(
        "SELECT pay_mode, kind, grand_total_paise FROM instruments WHERE dated = ?",
        (d,),
    ).fetchall()
    buckets = {"cash": 0, "udhaar": 0, "bank": 0}
    for r in rows:
        amt, pm, k = r["grand_total_paise"], r["pay_mode"], r["kind"]
        if k == "contra":
            other = "bank" if pm == "cash" else "cash"
            buckets[pm] -= amt
            buckets[other] += amt
        elif pm == "udhaar":
            if k in ("sale", "return"):
                buckets["udhaar"] += FLOW_SIGN[k] * amt
        else:
            buckets[pm] += FLOW_SIGN[k] * amt
    return buckets, len(rows)


def day_bills(d: str) -> TodayOut:
    """The day book: every instrument of one date, newest first."""
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT i.*, p.name AS party_name FROM instruments i"
        " LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.dated = ? ORDER BY i.id DESC",
        (d,),
    ).fetchall()
    buckets, _ = day_buckets(conn, d)
    bills: list[TodayBill] = []
    for r in rows:
        bills.append(TodayBill(
            instrument_id=r["id"], number=r["number"],
            party=r["party_name"] or "(?)", party_id=r["party_id"] or "",
            kind=r["kind"], pay_mode=r["pay_mode"],
            grand_total_paise=r["grand_total_paise"],
            pdf_url=f"/invoices/{r['number']}.pdf" if r["pdf_path"] else "",
            stamped_at=(r["dated"] or ""),
        ))
    return TodayOut(date=d, bills=bills, cash_paise=buckets["cash"],
                    udhaar_paise=buckets["udhaar"], bank_paise=buckets["bank"],
                    count=len(rows))


def today() -> TodayOut:
    return day_bills(date.today().isoformat())
