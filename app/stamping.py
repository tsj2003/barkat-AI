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
  Sale/purchase move the khata ONLY on udhaar — cash/bank settled at the
  counter is not trust. Returns are credit notes and ALWAYS move it.
    sale (udhaar)   -> debit,  +grand : lena up
    sale (cash/bank)-> no khata line at all
    return          -> credit, -grand : sales return, lena down
    receipt         -> credit, -grand : they paid us, lena down
    payment         -> debit,  +grand : we paid them / kharcha, dena down
    purchase (udhaar) -> credit, -grand : we owe the supplier, dena up
    purchase (cash)   -> no khata line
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

from app import db, extract, gst, kitab, pdf, shop as shop_row, stock as stockmod
from app.extract import DraftError
from app.models import (
    BillDetailOut,
    BillRowOut,
    BillsHistoryOut,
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


def _recompute(row, *, drop_blanks: bool = False):
    """DraftOut recomputed from stored sauda — Python does all arithmetic."""
    sauda = Sauda.model_validate_json(row["sauda_json"])
    if drop_blanks:
        extract.drop_blank_extra_lines(sauda)
    spoken = db.get_conn().execute(
        "SELECT raw_text FROM utterances WHERE id = ?", (row["utterance_id"],)
    ).fetchone()["raw_text"]
    return extract.compose(row["id"], row["utterance_id"], spoken, sauda,
                           row["extractor"])


def fy_of(when: date | None = None, start_month: int = 4) -> int:
    """GST invoice FY. Default India: April (4). January (1) = calendar year.

    1 Apr 2026 – 31 Mar 2027 → 2026. Shop.fy_start_month is the source.
    """
    when = when or date.today()
    try:
        sm = int(start_month or 4)
    except (TypeError, ValueError):
        sm = 4
    if sm < 1 or sm > 12:
        sm = 4
    if sm == 1:
        return when.year
    return when.year if when.month >= sm else when.year - 1


# Max invoices per letter (A1…A9999, then B1…). GST-friendly unique serial.
_LETTER_SERIES_CAP = 9999


def _next_tax_seq(c, fy: int) -> int:
    """Per-FY counter — A1 restarts each financial year."""
    c.execute("INSERT OR IGNORE INTO invoice_seq (fy_year, last) VALUES (?, 0)",
              (fy,))
    c.execute("UPDATE invoice_seq SET last = last + 1 WHERE fy_year = ?", (fy,))
    return c.execute("SELECT last FROM invoice_seq WHERE fy_year = ?",
                     (fy,)).fetchone()[0]


def _letter_invoice_number(seq: int) -> str:
    """A1, A2 … A9999, then B1, B2 … (shop-facing series)."""
    idx = max(int(seq), 1) - 1
    letter_i = idx // _LETTER_SERIES_CAP
    n = (idx % _LETTER_SERIES_CAP) + 1
    # After Z, continue AA, AB… (rare dukaan)
    if letter_i < 26:
        letter = chr(ord("A") + letter_i)
    else:
        letter_i -= 26
        letter = chr(ord("A") + (letter_i // 26)) + chr(ord("A") + (letter_i % 26))
    return f"{letter}{n}"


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
    """Sale/return: A1, A2… then B1… Unique per FY as `A1-2026`.

    PDF draws the letter series (A1); FY keeps the DB/file unique.
    Other vouchers keep prefix-tag-fy-seq for CA/books clarity.
    """
    if kind in ("sale", "return"):
        seq = _next_tax_seq(c, fy)
        return f"{_letter_invoice_number(seq)}-{fy}"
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
    party_name = ""
    party_phone = ""
    if r["party_id"]:
        prow = conn.execute(
            "SELECT name, phone FROM parties WHERE id = ?", (r["party_id"],)
        ).fetchone()
        if prow is not None:
            party_name = prow["name"] or ""
            party_phone = prow["phone"] or ""
    khata = None
    if kl is not None:
        pname = party_name or "(?)"
        verb = KHATA_VERB.get(r["kind"]) or PAY_LABEL[r["pay_mode"]]
        khata = KhataLineOut(
            entry_type=kl["entry_type"],
            amount_paise=kl["amount_paise"],
            balance_after_paise=kl["balance_after_paise"],
            text=f"{pname} {verb} {gst.format_rs(kl['amount_paise'])}",
        )
    moved = conn.execute(
        "SELECT 1 FROM stock_moves WHERE instrument_id = ? LIMIT 1",
        (instrument_id,),
    ).fetchone() is not None
    return StampOut(
        instrument_id=r["id"], number=r["number"], dated=r["dated"],
        kind=r["kind"], pay_mode=r["pay_mode"],
        grand_total_paise=r["grand_total_paise"],
        pdf_url=r["pdf_path"],               # stored as /invoices/<slug>/<num>.pdf
        khata=khata, already_stamped=already_stamped,
        party_name=party_name, party_phone=party_phone,
        party_id=r["party_id"] or "",
        stock_moved=moved,
    )


def _lines_payload(out) -> list[dict]:
    from app.pdf import _serials_per_line
    line_sns = _serials_per_line(out)
    lines_payload = []
    for i, ln in enumerate(out.lines):
        line_row = ln.model_dump()
        sns = line_sns[i] if i < len(line_sns) else []
        if sns:
            line_row["serials"] = sns
        lines_payload.append(line_row)
    return lines_payload


def _apply_stock_for_goods(c, instr_id, row, out) -> None:
    kind = out.kind
    if kind not in STOCK_SIGN:
        return
    gid = stockmod.default_godown_id(c)
    try:
        serial_need = 0
        for ln in out.lines:
            if not (ln.sku.id and ln.qty):
                continue
            if stockmod.track_of(c, ln.sku.id) == "serial":
                serial_need += int(abs(ln.qty))
        if serial_need and len(out.serials) != serial_need:
            raise DraftError(
                f"{serial_need} piece ke {serial_need} serial chahiye "
                "— invent nahi karte")
        serial_pool = list(out.serials)
        for ln in out.lines:
            if not (ln.sku.id and ln.qty):
                continue
            track = stockmod.track_of(c, ln.sku.id)
            sign = STOCK_SIGN[kind]
            if track == "qty" and sign < 0 and not out.allow_overdraw \
                    and stockmod.is_qty_watched(c, ln.sku.id):
                have = stockmod.qty_at(c, ln.sku.id, gid)
                if have < ln.qty:
                    raise DraftError(
                        f"stock me sirf {have:g} {ln.raw_name} hai, "
                        f"{ln.qty:g} nahi. Phir bhi becho?")
            if track == "serial":
                take_n = int(abs(ln.qty))
                take = serial_pool[:take_n]
                serial_pool = serial_pool[take_n:]
                if sign < 0:                 # sale / purchase_return
                    for code in take:
                        stockmod.consume_serial(c, ln.sku.id, code)
                        stockmod.move(c, ln.sku.id, -1, kind,
                                      serial_code=code,
                                      instrument_id=instr_id,
                                      utterance_id=row["utterance_id"],
                                      godown_id=gid)
                elif kind == "return":
                    for code in take:
                        stockmod.restore_serial(c, ln.sku.id, code,
                                                godown_id=gid)
                        stockmod.move(c, ln.sku.id, 1, kind,
                                      serial_code=code,
                                      instrument_id=instr_id,
                                      utterance_id=row["utterance_id"],
                                      godown_id=gid)
                else:                        # purchase me serial aaye
                    for code in stockmod.add_serials(
                            c, ln.sku.id, take, godown_id=gid):
                        stockmod.move(c, ln.sku.id, 1, kind,
                                      serial_code=code,
                                      instrument_id=instr_id,
                                      utterance_id=row["utterance_id"],
                                      godown_id=gid)
            elif track == "batch":
                if sign < 0:
                    stockmod.consume_lot(c, ln.sku.id, out.batch_code,
                                         ln.qty, godown_id=gid)
                else:
                    stockmod.upsert_lot(c, ln.sku.id, out.batch_code,
                                        ln.qty, expiry=out.expiry,
                                        godown_id=gid)
                stockmod.move(c, ln.sku.id, sign * ln.qty, kind,
                              batch_code=out.batch_code,
                              instrument_id=instr_id,
                              utterance_id=row["utterance_id"],
                              godown_id=gid)
            else:
                stockmod.move(c, ln.sku.id, sign * ln.qty, kind,
                              instrument_id=instr_id,
                              utterance_id=row["utterance_id"],
                              godown_id=gid)
    except stockmod.StockError as e:
        raise DraftError(str(e)) from None


def _touch_sku_masters(c, out) -> None:
    kind = out.kind
    if kind == "sale":
        for ln in out.lines:
            if ln.sku.id and ln.rate is not None:
                c.execute(
                    "UPDATE skus SET last_rate = ? WHERE id = ?",
                    (ln.rate, ln.sku.id),
                )
    if kind in ("sale", "purchase"):
        for ln in out.lines:
            if ln.sku.id and (ln.sku.hsn or "").strip():
                have = c.execute(
                    "SELECT hsn FROM skus WHERE id = ?", (ln.sku.id,)
                ).fetchone()
                if have is not None and not (have["hsn"] or "").strip():
                    kitab.set_sku_hsn(ln.sku.id, ln.sku.hsn, c)


def _apply_khata_effects(c, instr_id, out, grand: int, paid_now: int,
                         walk_in: bool) -> None:
    kind = out.kind
    if kind == "contra":
        return
    khata_amount = grand
    if kind == "sale" and out.pay_mode == "udhaar":
        khata_amount = grand - paid_now
    moves_khata = kind in (
        "receipt", "payment", "return", "purchase_return"
    ) or (kind in ("sale", "purchase") and out.pay_mode == "udhaar")
    if moves_khata and khata_amount <= 0:
        moves_khata = False
    if moves_khata and out.party.id:
        entry = KHATA_ENTRY[kind]
        bal = c.execute(
            "SELECT khata_balance FROM parties WHERE id = ?",
            (out.party.id,)).fetchone()["khata_balance"]
        balance = bal + ENTRY_SIGN[entry] * khata_amount
        c.execute("UPDATE parties SET khata_balance = ? WHERE id = ?",
                  (balance, out.party.id))
        c.execute(
            "INSERT INTO khata_lines (party_id, instrument_id, entry_type,"
            " amount_paise, balance_after_paise) VALUES (?, ?, ?, ?, ?)",
            (out.party.id, instr_id, entry, khata_amount, balance),
        )
        if kind == "receipt":
            _settle_fifo(c, instr_id, out.party.id, grand)
    elif moves_khata and not walk_in:
        raise DraftError("udhaar/khata ke liye party chahiye")
    if kind == "sale" and out.pay_mode == "udhaar" and paid_now > 0 \
            and out.party.id:
        c.execute(
            "INSERT INTO settlements (receipt_id, sale_instrument_id,"
            " amount_paise) VALUES (?, ?, ?)",
            (instr_id, instr_id, paid_now),
        )


def _unwind_stock_net(c, instr_id: int, utterance_id: int | None) -> None:
    """Append reverse moves for the NET stock this bill currently holds.

    Prior revise unwind+reapply pairs net out, so a second edit still
    restores only what is live — stock_moves stay append-only.
    """
    rows = c.execute(
        "SELECT sku_id, COALESCE(godown_id,'main') AS godown_id,"
        " COALESCE(serial_code,'') AS serial_code,"
        " COALESCE(batch_code,'') AS batch_code, SUM(qty) AS net"
        " FROM stock_moves WHERE instrument_id = ?"
        " GROUP BY sku_id, COALESCE(godown_id,'main'), serial_code, batch_code"
        " HAVING SUM(qty) != 0",
        (instr_id,),
    ).fetchall()
    try:
        for m in rows:
            sku_id = m["sku_id"]
            net = float(m["net"] or 0)
            if net == 0:
                continue
            serial = (m["serial_code"] or "").strip()
            batch = (m["batch_code"] or "").strip()
            gid = m["godown_id"] or stockmod.default_godown_id(c)
            rev = -net
            if serial:
                if net < 0:
                    stockmod.restore_serial(c, sku_id, serial, godown_id=gid)
                else:
                    stockmod.consume_serial(c, sku_id, serial)
                stockmod.move(
                    c, sku_id, rev, "adjust", serial_code=serial,
                    instrument_id=instr_id, utterance_id=utterance_id,
                    note="bill edit unwind", godown_id=gid)
            elif batch:
                stockmod.upsert_lot(c, sku_id, batch, rev, godown_id=gid)
                stockmod.move(
                    c, sku_id, rev, "adjust", batch_code=batch,
                    instrument_id=instr_id, utterance_id=utterance_id,
                    note="bill edit unwind", godown_id=gid)
            else:
                stockmod.move(
                    c, sku_id, rev, "adjust",
                    instrument_id=instr_id, utterance_id=utterance_id,
                    note="bill edit unwind", godown_id=gid)
    except stockmod.StockError as e:
        raise DraftError(str(e)) from None


def _unwind_khata_net(c, instr_id: int) -> None:
    """Reverse this bill's net khata with a new line (ledger is append-only)."""
    lines = c.execute(
        "SELECT party_id, entry_type, amount_paise FROM khata_lines"
        " WHERE instrument_id = ?",
        (instr_id,),
    ).fetchall()
    nets: dict[str, int] = {}
    for ln in lines:
        sign = ENTRY_SIGN.get(ln["entry_type"], 0)
        nets[ln["party_id"]] = nets.get(ln["party_id"], 0) + (
            sign * int(ln["amount_paise"]))
    for pid, net in nets.items():
        if not net:
            continue
        row = c.execute(
            "SELECT khata_balance FROM parties WHERE id = ?", (pid,)
        ).fetchone()
        if row is None:
            continue
        balance = row["khata_balance"] - net
        c.execute("UPDATE parties SET khata_balance = ? WHERE id = ?",
                  (balance, pid))
        entry = "credit" if net > 0 else "debit"
        c.execute(
            "INSERT INTO khata_lines (party_id, instrument_id, entry_type,"
            " amount_paise, balance_after_paise) VALUES (?, ?, ?, ?, ?)",
            (pid, instr_id, entry, abs(net), balance),
        )
    c.execute(
        "DELETE FROM settlements WHERE sale_instrument_id = ? AND receipt_id = ?",
        (instr_id, instr_id),
    )


def _edit_block(c, instr) -> str:
    if instr["kind"] != "sale":
        return "sirf sale bill edit ho sakti hai"
    try:
        ext = c.execute(
            "SELECT irn, ewb_number FROM external_compliance"
            " WHERE instrument_id = ?",
            (instr["id"],),
        ).fetchone()
    except Exception:  # noqa: BLE001 — table may be missing on ancient books
        ext = None
    if ext is not None:
        if (ext["irn"] or "").strip():
            return "IRN aa chuka — edit nahi, credit note banao"
        if (ext["ewb_number"] or "").strip():
            return "E-Way Bill aa chuka — edit nahi"
    n = c.execute(
        "SELECT COUNT(*) FROM settlements"
        " WHERE sale_instrument_id = ? AND receipt_id != sale_instrument_id",
        (instr["id"],),
    ).fetchone()[0]
    if n:
        return "is bill par receipt lag chuki hai — edit nahi"
    try:
        job = c.execute(
            "SELECT 1 FROM compliance_jobs"
            " WHERE number = ? AND job_type = 'EINVOICE_GENERATE'"
            " AND status = 'SUCCESS' LIMIT 1",
            (instr["number"],),
        ).fetchone()
    except Exception:  # noqa: BLE001
        job = None
    if job is not None:
        return "IRN aa chuka — edit nahi, credit note banao"
    return ""


def _blocked_edit_ids(c, ids: list[int], numbers: list[str]) -> dict[int, str]:
    """Batch IRN / receipt blocks for the bills list."""
    blocked: dict[int, str] = {}
    if not ids:
        return blocked
    qmarks = ",".join("?" * len(ids))
    try:
        for r in c.execute(
            f"SELECT instrument_id, irn, ewb_number FROM external_compliance"
            f" WHERE instrument_id IN ({qmarks})",
            ids,
        ):
            iid = int(r["instrument_id"])
            if (r["irn"] or "").strip():
                blocked[iid] = "IRN aa chuka — edit nahi, credit note banao"
            elif (r["ewb_number"] or "").strip():
                blocked.setdefault(iid, "E-Way Bill aa chuka — edit nahi")
    except Exception:  # noqa: BLE001
        pass
    for r in c.execute(
        f"SELECT DISTINCT sale_instrument_id FROM settlements"
        f" WHERE sale_instrument_id IN ({qmarks})"
        f" AND receipt_id != sale_instrument_id",
        ids,
    ):
        blocked.setdefault(int(r["sale_instrument_id"]),
                           "is bill par receipt lag chuki hai — edit nahi")
    if numbers:
        nmarks = ",".join("?" * len(numbers))
        try:
            success_nums = {
                r["number"] for r in c.execute(
                    f"SELECT number FROM compliance_jobs"
                    f" WHERE number IN ({nmarks})"
                    f" AND job_type = 'EINVOICE_GENERATE' AND status = 'SUCCESS'",
                    numbers,
                )
            }
            if success_nums:
                for r in c.execute(
                    f"SELECT id, number FROM instruments WHERE number IN ({nmarks})",
                    numbers,
                ):
                    if r["number"] in success_nums:
                        blocked.setdefault(
                            int(r["id"]),
                            "IRN aa chuka — edit nahi, credit note banao")
        except Exception:  # noqa: BLE001
            pass
    return blocked


def _stamp_stock(c, row, out, draft_id: int) -> StampOut:
    """stock_in / stock_adjust ka stamp: koi invoice number nahi, koi paper
    nahi — sirf lots/serials/moves, event, aur gold pair. NAHI = void."""
    lang = c.execute("SELECT lang_hint FROM utterances WHERE id = ?",
                     (row["utterance_id"],)).fetchone()["lang_hint"]
    reason = "ocr" if lang == "ocr" else "speak"
    gid = stockmod.default_godown_id(c)

    try:
        for ln in out.lines:
            if ln.sku.id is None:
                raise DraftError(f"'{ln.raw_name}' list me nahi — pehle "
                                 "+ naya banao.")
            if ln.qty == 0:
                raise DraftError("kitna stock? rakam to bolo.")
            track = stockmod.track_of(c, ln.sku.id)
            if out.kind == "stock_in":
                if (ln.sku.hsn or "").strip():
                    have = c.execute(
                        "SELECT hsn FROM skus WHERE id = ?", (ln.sku.id,)
                    ).fetchone()
                    if have is not None and not (have["hsn"] or "").strip():
                        kitab.set_sku_hsn(ln.sku.id, ln.sku.hsn, c)
                if track == "batch":
                    if not out.batch_code:
                        raise DraftError("batch/lot number ke bina batch-maal "
                                         "andar nahi jaata")
                    lot_id = stockmod.upsert_lot(c, ln.sku.id, out.batch_code,
                                                 ln.qty, expiry=out.expiry,
                                                 godown_id=gid)
                    stockmod.move(c, ln.sku.id, ln.qty, reason,
                                  batch_code=out.batch_code,
                                  utterance_id=row["utterance_id"],
                                  godown_id=gid)
                    for code in out.serials:      # batch ke andar serial bhi ho sakta
                        stockmod.add_serials(c, ln.sku.id, [code], lot_id=lot_id,
                                            godown_id=gid)
                elif track == "serial":
                    if len(out.serials) != int(ln.qty):
                        raise DraftError(f"{int(ln.qty)} piece ke {int(ln.qty)} "
                                         "serial chahiye — invent nahi karte")
                    for code in stockmod.add_serials(
                            c, ln.sku.id, out.serials, godown_id=gid):
                        stockmod.move(c, ln.sku.id, 1, reason, serial_code=code,
                                      utterance_id=row["utterance_id"],
                                      godown_id=gid)
                else:
                    stockmod.move(c, ln.sku.id, ln.qty, reason,
                                  utterance_id=row["utterance_id"],
                                  godown_id=gid)
            else:  # stock_adjust — lots/serials bhi ghatao, sirf move nahi
                need = abs(ln.qty)
                have = stockmod.qty_at(c, ln.sku.id, gid)
                if have < need:
                    raise DraftError(f"stock me sirf {have:g} hai — {need:g} "
                                     "kam nahi ho sakta")
                if track == "batch":
                    batch = (out.batch_code or "").strip()
                    if not batch:
                        live = [l for l in stockmod.lots_of(c, ln.sku.id, gid)
                                if l["qty"] > 0]
                        if len(live) == 1:
                            batch = live[0]["batch_code"]
                        else:
                            raise DraftError(
                                "kaunsa batch? lot number bolo.")
                    stockmod.consume_lot(c, ln.sku.id, batch, need,
                                         godown_id=gid)
                    stockmod.move(c, ln.sku.id, -need, "adjust",
                                  batch_code=batch,
                                  utterance_id=row["utterance_id"],
                                  godown_id=gid)
                elif track == "serial":
                    if len(out.serials) != int(need):
                        raise DraftError(
                            f"{int(need)} piece ke {int(need)} serial chahiye")
                    for code in out.serials:
                        stockmod.consume_serial(c, ln.sku.id, code)
                        stockmod.move(c, ln.sku.id, -1, "adjust",
                                      serial_code=code,
                                      utterance_id=row["utterance_id"],
                                      godown_id=gid)
                else:
                    stockmod.move(c, ln.sku.id, -need, "adjust",
                                  utterance_id=row["utterance_id"],
                                  godown_id=gid)
    except stockmod.StockError as e:
        raise DraftError(str(e)) from None

    ln0 = out.lines[0]
    label = f"{abs(ln0.qty):+g} {ln0.raw_name}".replace("+", "+")
    label = f"{'IN' if out.kind == 'stock_in' else 'ADJ'} {ln0.qty:+g} {ln0.raw_name}"

    c.execute("UPDATE drafts SET status = 'stamped' WHERE id = ?", (draft_id,))
    c.execute(
        "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
        " VALUES ('stamped', 'draft', ?, ?)",
        (draft_id, json.dumps({"kind": out.kind, "sku": ln0.raw_name,
                               "qty": ln0.qty})),
    )
    c.execute(
        "INSERT INTO gold_pairs (kind, raw_text, sauda_json, extractor,"
        " shop_state_code) VALUES (?, ?, ?, ?, ?)",
        (out.kind,
         c.execute("SELECT raw_text FROM utterances WHERE id = ?",
                   (row["utterance_id"],)).fetchone()["raw_text"],
         row["sauda_json"], row["extractor"],
         (shop_row.current(c)["state_code"] or "07")),
    )
    return StampOut(instrument_id=draft_id, number=label,
                    dated=date.today().isoformat(), kind=out.kind,
                    pay_mode="cash", grand_total_paise=0, pdf_url="",
                    khata=None, already_stamped=False)


def stamp(draft_id: int, actor: str = "") -> StampOut:
    out = _stamp_commit(draft_id, actor=actor)
    try:
        from app.compliance import jobs
        jobs.offer_after_stamp(out.number, out.kind)
    except Exception:  # noqa: BLE001 — IRP fail kabhi HAAN nahi todta
        pass
    return out


def _stamp_commit(draft_id: int, actor: str = "") -> StampOut:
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

        out = _recompute(row, drop_blanks=True)
        if out.questions:
            raise DraftError("sawaal pehle jawab do: " + "; ".join(out.questions))

        kind = out.kind
        sh = shop_row.current(c)
        prefix = sh["invoice_prefix"] or "BOL"

        if kind in ("stock_in", "stock_adjust"):
            return _stamp_stock(c, row, out, draft_id)

        grand = out.totals.grand_total_paise
        if kind in NEEDS_ITEMS and not out.lines:
            raise DraftError("bill adhura hai")
        # Cash counter with no name ("2 switch 150 pe") is a walk-in.
        # Udhaar still needs a party. An ambiguous name still blocks.
        walk_in = (kind in ("sale", "return")
                   and out.pay_mode in ("cash", "bank")
                   and out.party.id is None
                   and out.party.status != "ambiguous")
        if out.party.id is None and kind != "contra" and not walk_in:
            raise DraftError("bill adhura hai")
        if grand <= 0:
            raise DraftError("rakam zero hai — bill adhura hai")

        fy = fy_of(date.today(), sh["fy_start_month"] if sh else 4)
        number = _number_for(c, prefix, fy, kind)
        dated = date.today().isoformat()

        pdf_path_value = ""
        if kind in NEEDS_PAPER:
            # UPI / business QR is optional — PDF still stamps; Scan & Pay
            # QR is drawn only when shop.has_pay_qr (pdf._draw_upi_qr).
            pdf.render(number=number, dated=dated, draft=out)  # fail -> no stamp
            pdf_path_value = pdf.web_url(sh["slug"] or "junia", number)

        # part payment: udhaar sale par jitna counter par abhi mila. cash/bank
        # bill pura chukta (paid == grand). doosre kinds par 0.
        paid_now = out.paid_paise if kind == "sale" else 0
        paid_drawer = out.paid_mode if kind == "sale" and out.paid_mode in (
            "cash", "bank") else "cash"

        lines_payload = _lines_payload(out)

        t = out.totals
        cur = c.execute(
            "INSERT INTO instruments (number, fy_year, draft_id, kind,"
            " party_id, dated, lines_json, taxable_paise, cgst_paise,"
            " sgst_paise, igst_paise, round_off_paise, grand_total_paise,"
            " pay_mode, pdf_path, paid_paise, paid_mode, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                number, fy, draft_id, kind, out.party.id, dated,
                json.dumps(lines_payload, ensure_ascii=False),
                t.taxable_paise, t.cgst_paise, t.sgst_paise, t.igst_paise,
                t.round_off_paise, grand, out.pay_mode, pdf_path_value,
                paid_now, paid_drawer, actor or "",
            ),
        )
        instr_id = cur.lastrowid

        sauda_row = Sauda.model_validate_json(row["sauda_json"])
        if sauda_row.quotation_id:
            from app import quotations as quotations_mod
            quotations_mod.mark_converted(
                c, int(sauda_row.quotation_id), instr_id, draft_id)

        _apply_stock_for_goods(c, instr_id, row, out)
        _touch_sku_masters(c, out)
        _apply_khata_effects(c, instr_id, out, grand, paid_now, walk_in)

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
        "SELECT pay_mode, kind, grand_total_paise, paid_paise, paid_mode"
        " FROM instruments WHERE dated = ?",
        (d,),
    ).fetchall()
    buckets = {"cash": 0, "udhaar": 0, "bank": 0}
    for r in rows:
        amt, pm, k = r["grand_total_paise"], r["pay_mode"], r["kind"]
        paid = r["paid_paise"] or 0
        if k == "contra":
            other = "bank" if pm == "cash" else "cash"
            buckets[pm] -= amt
            buckets[other] += amt
        elif pm == "udhaar":
            if k == "sale":
                # part payment: down jis drawer me aaya, baaki khaate par
                drawer = r["paid_mode"] if r["paid_mode"] in ("cash", "bank") \
                    else "cash"
                buckets[drawer] += paid
                buckets["udhaar"] += (amt - paid)
            elif k == "return":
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
            pdf_url=r["pdf_path"] or "",
            stamped_at=(r["dated"] or ""),
        ))
    return TodayOut(date=d, bills=bills, cash_paise=buckets["cash"],
                    udhaar_paise=buckets["udhaar"], bank_paise=buckets["bank"],
                    count=len(rows))


def today() -> TodayOut:
    return day_bills(date.today().isoformat())


def _row_out(r, block: str = "") -> BillRowOut:
    kind = r["kind"]
    can = kind == "sale" and not block
    keys = r.keys()
    party_raw = r["party_raw"] if "party_raw" in keys else ""
    party_phone = r["party_phone"] if "party_phone" in keys else ""
    party_name = r["party_name"] if "party_name" in keys else ""
    return BillRowOut(
        instrument_id=r["id"], number=r["number"], dated=r["dated"] or "",
        kind=kind, pay_mode=r["pay_mode"],
        party=party_name or party_raw or "(?)",
        party_id=r["party_id"] or "",
        party_phone=party_phone or "",
        grand_total_paise=r["grand_total_paise"],
        pdf_url=r["pdf_path"] or "",
        can_edit=can,
        edit_block="" if can else (block or (
            "sirf sale bill edit ho sakti hai" if kind != "sale" else "")),
    )


def history_bills(q: str = "", limit: int = 50, offset: int = 0) -> BillsHistoryOut:
    """All sale/return paper, newest first. Search number / party / phone."""
    conn = db.get_conn()
    try:
        limit = max(1, min(int(limit), 200))
    except (TypeError, ValueError):
        limit = 50
    try:
        offset = max(0, int(offset))
    except (TypeError, ValueError):
        offset = 0
    needle = (q or "").strip()
    where = "i.kind IN ('sale', 'return')"
    args: list = []
    if needle:
        like = f"%{needle}%"
        where += (
            " AND (i.number LIKE ? OR IFNULL(p.name,'') LIKE ?"
            " OR IFNULL(p.phone,'') LIKE ?)"
        )
        args.extend([like, like, like])
    total = conn.execute(
        "SELECT COUNT(*) FROM instruments i"
        " LEFT JOIN parties p ON p.id = i.party_id"
        f" WHERE {where}",
        args,
    ).fetchone()[0]
    rows = conn.execute(
        "SELECT i.*, p.name AS party_name, p.phone AS party_phone, '' AS party_raw"
        " FROM instruments i"
        " LEFT JOIN parties p ON p.id = i.party_id"
        f" WHERE {where}"
        " ORDER BY i.id DESC LIMIT ? OFFSET ?",
        (*args, limit, offset),
    ).fetchall()
    ids = [int(r["id"]) for r in rows]
    numbers = [r["number"] for r in rows]
    blocked = _blocked_edit_ids(conn, ids, numbers)
    bills = [_row_out(r, blocked.get(int(r["id"]), "")) for r in rows]
    return BillsHistoryOut(bills=bills, total=int(total or 0))


def get_bill(instrument_id: int) -> BillDetailOut:
    conn = db.get_conn()
    r = conn.execute(
        "SELECT i.*, p.name AS party_name, p.phone AS party_phone"
        " FROM instruments i"
        " LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.id = ?",
        (instrument_id,),
    ).fetchone()
    if r is None:
        raise DraftError("ye bill nahi mili")
    draft_row = conn.execute(
        "SELECT * FROM drafts WHERE id = ?", (r["draft_id"],)
    ).fetchone()
    if draft_row is None:
        raise DraftError("is bill ka draft nahi mila")
    out = _recompute(draft_row, drop_blanks=False)
    block = _edit_block(conn, r)
    can = r["kind"] == "sale" and not block
    return BillDetailOut(
        instrument_id=r["id"], number=r["number"], dated=r["dated"] or "",
        kind=r["kind"], pay_mode=r["pay_mode"],
        grand_total_paise=r["grand_total_paise"],
        pdf_url=r["pdf_path"] or "",
        can_edit=can,
        edit_block="" if can else block,
        party_phone=r["party_phone"] or "",
        draft=out,
    )


def revise(instrument_id: int, source_draft_id: int) -> StampOut:
    """Edit a stamped SALE in place. Same number, same date. Stock/khata
    unwind via reversing moves, then the new sauda is applied. IRN / later
    receipts block this — those need a credit note, not a silent rewrite.
    """
    with db.tx() as c:
        instr = c.execute(
            "SELECT * FROM instruments WHERE id = ?", (instrument_id,)
        ).fetchone()
        if instr is None:
            raise DraftError("ye bill nahi mili")
        block = _edit_block(c, instr)
        if block:
            raise DraftError(block)
        if instr["kind"] != "sale":
            raise DraftError("sirf sale bill edit ho sakti hai")

        src = c.execute(
            "SELECT * FROM drafts WHERE id = ?", (source_draft_id,)
        ).fetchone()
        if src is None:
            raise DraftError(f"draft {source_draft_id} nahi mila")
        if src["status"] != "open":
            raise DraftError(f"ye draft pehle hi {src['status']} ho chuka hai")
        if int(src["id"]) == int(instr["draft_id"]):
            raise DraftError("naya draft se bill badlo")

        orig_id = instr["draft_id"]
        c.execute(
            "UPDATE drafts SET sauda_json = ?, extractor = ?, confidence = ?,"
            " questions_json = ? WHERE id = ?",
            (src["sauda_json"], src["extractor"], src["confidence"],
             src["questions_json"], orig_id),
        )
        c.execute(
            "UPDATE drafts SET status = 'voided' WHERE id = ?",
            (source_draft_id,),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('voided', 'draft', ?, ?)",
            (source_draft_id, json.dumps({"by": "revise",
                                          "instrument_id": instrument_id})),
        )

        row = c.execute("SELECT * FROM drafts WHERE id = ?", (orig_id,)).fetchone()
        out = _recompute(row, drop_blanks=True)
        if out.questions:
            raise DraftError("sawaal pehle jawab do: " + "; ".join(out.questions))
        if out.kind != "sale":
            raise DraftError("sirf sale bill edit ho sakti hai")
        if not out.lines:
            raise DraftError("bill adhura hai")
        grand = out.totals.grand_total_paise
        if grand <= 0:
            raise DraftError("rakam zero hai — bill adhura hai")
        walk_in = (
            out.pay_mode in ("cash", "bank")
            and out.party.id is None
            and out.party.status != "ambiguous"
        )
        if out.party.id is None and not walk_in:
            raise DraftError("bill adhura hai")

        number = instr["number"]
        dated = instr["dated"]
        sh = shop_row.current(c)
        if out.kind in NEEDS_PAPER:
            pdf.render(number=number, dated=dated, draft=out)
            pdf_path_value = pdf.web_url(sh["slug"] or "junia", number)
        else:
            pdf_path_value = instr["pdf_path"] or ""

        paid_now = out.paid_paise
        paid_drawer = out.paid_mode if out.paid_mode in ("cash", "bank") else "cash"
        lines_payload = _lines_payload(out)
        t = out.totals

        _unwind_stock_net(c, instrument_id, row["utterance_id"])
        _unwind_khata_net(c, instrument_id)

        c.execute(
            "UPDATE instruments SET party_id = ?, lines_json = ?,"
            " taxable_paise = ?, cgst_paise = ?, sgst_paise = ?,"
            " igst_paise = ?, round_off_paise = ?, grand_total_paise = ?,"
            " pay_mode = ?, pdf_path = ?, paid_paise = ?, paid_mode = ?"
            " WHERE id = ?",
            (
                out.party.id,
                json.dumps(lines_payload, ensure_ascii=False),
                t.taxable_paise, t.cgst_paise, t.sgst_paise, t.igst_paise,
                t.round_off_paise, grand, out.pay_mode, pdf_path_value,
                paid_now, paid_drawer, instrument_id,
            ),
        )

        _apply_stock_for_goods(c, instrument_id, row, out)
        _touch_sku_masters(c, out)
        _apply_khata_effects(c, instrument_id, out, grand, paid_now, walk_in)

        c.execute("UPDATE drafts SET status = 'stamped' WHERE id = ?", (orig_id,))
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('edited', 'instrument', ?, ?)",
            (instrument_id, json.dumps({
                "number": number, "kind": out.kind,
                "pay_mode": out.pay_mode,
                "grand_total_paise": grand,
                "source_draft_id": source_draft_id,
            })),
        )
        c.execute(
            "INSERT INTO gold_pairs (kind, raw_text, sauda_json, extractor,"
            " shop_state_code) VALUES (?, ?, ?, ?, ?)",
            (
                out.kind,
                db.get_conn().execute(
                    "SELECT raw_text FROM utterances WHERE id = ?",
                    (row["utterance_id"],),
                ).fetchone()["raw_text"],
                row["sauda_json"],
                row["extractor"],
                sh["state_code"] or "07",
            ),
        )
        return _stamp_out(c, instrument_id, already_stamped=False)
