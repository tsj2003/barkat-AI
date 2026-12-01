"""hear(): the sauda pipeline.

1. rule_parser runs on every utterance and keeps any number it actually heard.
2. Sarvam 105B, when the key is set, also reads every line. It may name the
   party or the item. It may not invent a price or a quantity. Other plugs
   still run only when a gap is left. Money is always recomputed here.
3. Whatever is still unresolved becomes a question. Questions block stamping.
"""
from __future__ import annotations

import json
import re

from app import db, gst, kitab, matcher, rule_parser, shop
from app.extractors import llm
from app.models import (
    MONEY_KINDS,
    GOODS_KINDS,
    AdmitItemBody,
    AdmitItemOut,
    DraftLine,
    DraftOut,
    EditBody,
    PartyRef,
    Sauda,
    SaudaLine,
    Totals,
)


def catalog_brief(conn) -> dict:
    """The ONLY shop context that ever crosses the wire to a plug."""
    party_aliases: dict[str, list[str]] = {}
    sku_aliases: dict[str, list[str]] = {}
    for r in conn.execute(
        "SELECT entity_id, alias_norm FROM aliases WHERE kind='party'"
    ):
        party_aliases.setdefault(r["entity_id"], []).append(r["alias_norm"])
    for r in conn.execute(
        "SELECT entity_id, alias_norm FROM aliases WHERE kind='sku'"
    ):
        sku_aliases.setdefault(r["entity_id"], []).append(r["alias_norm"])
    return {
        "parties": [
            {"name": r["name"], "aliases": party_aliases.get(r["id"], [])}
            for r in conn.execute("SELECT id, name FROM parties")
        ],
        "skus": [
            {"name": r["name"], "unit": r["unit"],
             "aliases": sku_aliases.get(r["id"], [])}
            for r in conn.execute("SELECT id, name, unit FROM skus")
        ],
    }


def needs_party_ledger(sauda: Sauda) -> bool:
    """Cash/UPI walk-in is B2C: naam bill par, khata nahi.
    Udhaar, kharid, receipt/payment — ledger ke bina HAAN nahi."""
    if sauda.kind == "contra":
        return False
    if sauda.kind in ("purchase", "purchase_return", "receipt", "payment"):
        return True
    if sauda.kind in ("sale", "return") and sauda.pay_mode == "udhaar":
        return True
    return False


def _questions_for(sauda: Sauda) -> list[str]:
    """Fresh from sauda state: party, qty, bhav, rakam. last_rate fills
    silently; only a truly unknown rate asks — and 'kal wala' says so."""
    from app import stock as stockmod

    conn = db.get_conn()
    q: list[str] = []

    # ---- stock kinds: party/rate ka dharm nahi; batch/serial/expiry hai ----
    if sauda.kind in ("stock_in", "stock_adjust"):
        trade_row = conn.execute("SELECT trade FROM shop WHERE id = 1").fetchone()
        trade = (trade_row["trade"] if trade_row else "kirana") or "kirana"
        for ln in sauda.lines:
            sku = matcher.match_sku(ln.raw_name, conn)
            if sku.id is None:
                if ln.raw_name.strip():
                    q.append(f"'{ln.raw_name}' list me nahi — '+ naya banao'.")
                continue
            track = stockmod.track_of(conn, sku.id)
            if ln.qty == 0:
                q.append(f"'{ln.raw_name}' ki matra (qty)?")
            if sauda.kind == "stock_in":
                if track == "batch" and not sauda.batch_code:
                    if trade == "medical":
                        q.append("batch KANOON se zaroori hai (D&C Rule 65) — "
                                 "batch/lot number bolo.")
                    else:
                        q.append(f"'{ln.raw_name}' ka batch/lot number?")
                if track == "serial":
                    need = int(abs(ln.qty))
                    if len(sauda.serials) != need:
                        q.append(f"{need} piece ke {need} serial number do "
                                 f"(abhi {len(sauda.serials)} mile).")
                    else:
                        for code in sauda.serials:
                            if stockmod.serial_in(conn, sku.id, code):
                                q.append(f"ye serial pehle se stock me hai: "
                                         f"{code} — doosra do.")
            else:  # stock_adjust — kabhi silent negative nahi
                have = stockmod.qty_at(conn, sku.id)
                if have < abs(ln.qty):
                    q.append(f"stock me sirf {have:g} hai, {abs(ln.qty):g} kam "
                             "nahi ho sakta — gin lo.")
                if track == "serial":
                    need = int(abs(ln.qty)) or 1
                    if len(sauda.serials) != need:
                        q.append(f"{need} piece ke {need} serial number do "
                                 f"(abhi {len(sauda.serials)} mile).")
                elif track == "batch" and not sauda.batch_code:
                    lots = stockmod.lots_of(conn, sku.id)
                    live = [l for l in lots if l["qty"] > 0]
                    if len(live) > 1:
                        opts = ", ".join(f"{l['batch_code']} ({l['qty']:g})"
                                         for l in live)
                        q.append(f"kaunsa batch? — {opts}")
                    elif not live:
                        q.append(f"'{ln.raw_name}' ka koi lot stock me nahi.")
        if sauda.expiry and stockmod.expiry_passed(sauda.expiry):
            q.append("expiry beet gayi hai — phir bhi stock me daalein?")
        return q

    p = sauda.party
    if sauda.kind == "contra":
        pass                            # contra needs no party at all
    elif p.status == "ambiguous":
        names = " / ".join(c.name for c in p.candidates)
        q.append(f"Kaunsa '{p.raw}'? — {names}")
    elif p.status == "unresolved":
        if needs_party_ledger(sauda):
            label = (p.raw.title() if p.raw else "") or p.name or "party"
            q.append(f"'{label}' ye kaun? Party chuno ya nayi banao.")
    if sauda.kind in MONEY_KINDS:
        if not sauda.amount or sauda.amount <= 0:
            q.append("Kitni rakam? Bolo ya likho.")
        return q                        # no items, no bhav on money moves
    if sauda.kind in ("purchase", "purchase_return") and not sauda.lines:
        what = "kya khareeda? Saman batao" if sauda.kind == "purchase" \
            else "kya vapas karna hai? Saman batao"
        q.append(f"Saman ka naam nahi mila — {what}.")
    goods = [ln for ln in sauda.lines
             if (ln.raw_name or "").strip() or ln.rate is not None]
    scan = goods if goods else sauda.lines
    for ln in scan:
        if ln.qty <= 0:
            q.append(f"'{ln.raw_name}' ki matra (qty)?")
        # tracked goods: serial/batch ka naam nahi to chupchap nahi chalta
        if sauda.kind in GOODS_KINDS and ln.qty > 0:
            sku = matcher.match_sku(ln.raw_name, conn)
            if sku.status == "ambiguous":
                names = " / ".join(c.name for c in sku.candidates)
                q.append(f"Kaunsa '{ln.raw_name}'? — {names}")
            elif sku.id is not None:
                track = stockmod.track_of(conn, sku.id)
                if track == "serial":
                    need = int(abs(ln.qty))
                    got = len(sauda.serials)
                    if got != need:
                        if got == 0:
                            q.append(f"kaunsa serial? ({ln.raw_name} ke S/N se chuno)")
                        else:
                            q.append(f"{need} piece ke {need} serial number do "
                                     f"(abhi {got} mile).")
                    elif sauda.kind in ("sale", "purchase_return"):
                        for code in sauda.serials:
                            row = stockmod.serial_in(conn, sku.id, code)
                            if row is None or row["status"] != "in":
                                q.append(f"ye serial is maal ke stock me nahi: "
                                         f"{code}")
                    elif sauda.kind == "return":
                        for code in sauda.serials:
                            row = stockmod.serial_in(conn, sku.id, code)
                            if row is None:
                                q.append(f"ye serial is dukaan ke record me nahi: "
                                         f"{code}")
                            elif row["status"] == "in":
                                q.append(f"ye serial pehle se stock me hai: "
                                         f"{code}")
                elif track == "batch" and not sauda.batch_code:
                    lots = stockmod.lots_of(conn, sku.id)
                    if lots and sauda.kind in ("sale", "return"):
                        opts = ", ".join(f"{l['batch_code']} ({l['qty']:g})"
                                         for l in lots)
                        q.append(f"kaunsa batch? — {opts}")
                    else:
                        q.append(f"'{ln.raw_name}' ka batch/lot number?")
                if track == "qty" and sauda.kind in ("sale", "purchase_return") \
                        and not sauda.allow_overdraw \
                        and stockmod.is_qty_watched(conn, sku.id):
                    have = stockmod.qty_at(conn, sku.id)
                    if have < ln.qty:
                        q.append(
                            f"stock me sirf {have:g} {ln.raw_name} hai, "
                            f"{ln.qty:g} nahi. Phir bhi becho?")
        if ln.rate is None and not ln.raw_name.strip():
            q.append("saaman ka naam likho — phir bhav.")
        elif ln.rate is None:
            # Sale last_rate is SALE bhav — purchase pe kabhi silent fill mat
            # karo (kharid vs bech alag). purchase_return pehle jaisa last_rate
            # use kar sakta hai (vapas line pe rate bola na ho).
            if sauda.kind == "purchase":
                q.append(f"'{ln.raw_name}' ka kharid bhav?")
                continue
            sku = matcher.match_sku(ln.raw_name, conn)
            last = None
            if sku.id:
                row = conn.execute(
                    "SELECT last_rate FROM skus WHERE id = ?", (sku.id,)
                ).fetchone()
                last = row["last_rate"] if row else None
            if last:
                ln.rate = float(last)
                ln.rate_source = "last_rate"
            elif ln.wanted_last_rate:
                q.append(f"'{ln.raw_name}' ka kal-wala bhav nahi mila. Naya bhav?")
            else:
                q.append(f"'{ln.raw_name}' ka bhav?")
    return q


def drop_blank_extra_lines(sauda: Sauda) -> None:
    """'+ saaman' khali chhod diya — HAAN / PDF us row ko nahi ginna.
    Pad par dikhe (compose nahi kaatega); stamp se pehle gir jaaye."""
    kept = [ln for ln in sauda.lines
            if (ln.raw_name or "").strip() or ln.rate is not None]
    if kept:
        sauda.lines = kept


def _allocate_inclusive_group_tax(lines: list[DraftLine], pos: str,
                                  shop_code: str) -> None:
    """Last line of each GST slab absorbs ½-rate group rounding."""
    groups: dict[float, list[int]] = {}
    for i, d in enumerate(lines):
        if d.rate is None or d.qty <= 0:
            continue
        r = float(d.sku.gst_rate)
        groups.setdefault(r, []).append(i)
    for rate, idxs in groups.items():
        splits = gst.allocate_even_halves(
            [lines[i].taxable_paise for i in idxs], rate, pos, shop_code)
        for i, (cgst, sgst, igst) in zip(idxs, splits):
            lines[i].cgst_paise = cgst
            lines[i].sgst_paise = sgst
            lines[i].igst_paise = igst
            lines[i].gst_amount_paise = cgst + sgst + igst


def compose(draft_id: int, utt_id: int, spoken: str, sauda: Sauda,
            extractor: str) -> DraftOut:
    """Match skus, compute ALL money in Python, assemble the draft card.
    Shop.tax_inclusive (default ON): jo bhav bola WAHI customer deta hai —
    GST uske andar se nikalta hai. gst.py integer paise, hamesha.
    B2C (no party GSTIN) place-of-supply = shop state → CGST+SGST, not IGST."""
    from app import hsn_gst

    conn = db.get_conn()
    shop_code = shop.state_code(conn)
    # B2C: do NOT trust party row's stored state_code (often seed "07").
    # Only GSTIN or an explicit place_of_supply override moves PoS.
    pos = gst.supply_state(
        sauda.party.gstin, sauda.place_of_supply or "", shop_code)
    sauda.party.state_code = pos
    srow = conn.execute(
        "SELECT tax_inclusive, default_gst FROM shop WHERE id = 1").fetchone()
    shop_inc = bool(srow["tax_inclusive"]) if srow else True
    inclusive = shop_inc if sauda.tax_inclusive is None else bool(sauda.tax_inclusive)
    gst_bill = True if sauda.gst_bill is None else bool(sauda.gst_bill)
    default_gst = float(srow["default_gst"]) if srow and srow["default_gst"] else 18
    questions = _questions_for(sauda)
    lines: list[DraftLine] = []
    for ln in sauda.lines:
        sku = matcher.match_sku(ln.raw_name, conn)
        if sku.status == "ambiguous" and ln.raw_name.strip():
            names = " / ".join(c.name for c in sku.candidates)
            msg = f"Kaunsa '{ln.raw_name}'? — {names}"
            if msg not in questions:
                questions.append(msg)
        elif sku.status == "unlisted" and ln.raw_name.strip():
            questions.append(f"'{ln.raw_name}' list me nahi — '+ naya banao'.")
        # GST slab: unlisted ke liye static table. HSN kabhi table se
        # bill par nahi ghadte — Tally jaisa optional (kitab / ungli / OCR).
        if ln.raw_name.strip() and sku.status == "unlisted":
            _, table_rate = hsn_gst.lookup(ln.raw_name)
            sku.gst_rate = float(table_rate or default_gst)
            sku.hsn = (ln.hsn or "").strip()
        else:
            if (ln.hsn or "").strip():
                sku.hsn = ln.hsn.strip()
        if ln.gst_rate is not None:
            sku.gst_rate = float(ln.gst_rate)
        if sauda.kind == "sale" and not gst_bill:
            sku.gst_rate = 0.0                 # kachcha — tax paper nahi
        if (ln.unit or "").strip():
            sku.unit = (ln.unit or "").strip()
        dline = DraftLine(
            raw_name=ln.raw_name, sku=sku, qty=ln.qty,
            rate=ln.rate, discount=float(ln.discount or 0),
            serials=[(s or "").strip() for s in (ln.serials or [])
                     if (s or "").strip()],
        )
        if ln.rate is not None and ln.qty > 0:
            disc = float(ln.discount or 0)
            if inclusive:
                total, taxable = gst.inclusive_from_line(
                    ln.qty, ln.rate, sku.gst_rate, disc)
                cgst, sgst, igst = gst.split_even_halves(
                    taxable, sku.gst_rate, pos, shop_code)
                dline.taxable_paise = taxable
                dline.gst_amount_paise = cgst + sgst + igst
                dline.cgst_paise = cgst
                dline.sgst_paise = sgst
                dline.igst_paise = igst
                dline.line_total_paise = total      # jo customer dega
            else:
                taxable = gst.line_net_paise(ln.qty, ln.rate, disc)
                cgst, sgst, igst = gst.split_gst(
                    taxable, sku.gst_rate, pos, shop_code)
                dline.taxable_paise = taxable
                dline.gst_amount_paise = cgst + sgst + igst
                dline.cgst_paise = cgst
                dline.sgst_paise = sgst
                dline.igst_paise = igst
                dline.line_total_paise = taxable + cgst + sgst + igst
        lines.append(dline)
    if inclusive:
        _allocate_inclusive_group_tax(lines, pos, shop_code)
        totals = gst.totals_from_inclusive_lines(
            [(d.taxable_paise, d.line_total_paise, d.sku.gst_rate) for d in lines
             if d.rate is not None and d.qty > 0],
            pos, shop_code)
    else:
        rated = [(d.taxable_paise, d.sku.gst_rate) for d in lines
                 if d.rate is not None]
        totals = gst.totals_for(rated, pos, shop_code)
    amount_paise = 0
    if sauda.kind in MONEY_KINDS:
        # money moves: no GST math, the rakam IS the total
        amount_paise = gst.to_paise(sauda.amount) if sauda.amount else 0
        totals = Totals(grand_total_paise=amount_paise)
    # part payment: cash/bank goods bill pura chukta; udhaar par jitna abhi
    # mila (down payment), baaki khaate ka trust. Clamp 0..grand.
    grand = totals.grand_total_paise
    paid_paise = 0
    paid_mode = "cash"
    balance_paise = 0
    if sauda.kind in ("sale", "purchase") and grand > 0:
        if sauda.pay_mode in ("cash", "bank"):
            paid_paise = grand
            paid_mode = sauda.pay_mode
        else:                                    # udhaar — down payment
            paid_paise = max(0, min(int(sauda.paid_paise), grand))
            paid_mode = sauda.paid_mode if sauda.paid_mode in ("cash", "bank") \
                else "cash"
        balance_paise = grand - paid_paise
    return DraftOut(
        draft_id=draft_id, utterance_id=utt_id, spoken=spoken,
        extractor="llm" if extractor == "llm" else "rules",
        kind=sauda.kind, party=sauda.party, lines=lines,
        pay_mode=sauda.pay_mode, amount_paise=amount_paise,
        paid_paise=paid_paise, paid_mode=paid_mode,
        balance_paise=balance_paise,
        promised_when=sauda.promised_when,
        notes=sauda.notes, totals=totals, questions=questions,
        confidence=sauda.confidence,
        brand=sauda.brand, model=sauda.model,
        batch_code=sauda.batch_code, expiry=sauda.expiry,
        serials=list(sauda.serials),
        tax_inclusive=inclusive,
        gst_bill=gst_bill,
        source_bill_no=sauda.source_bill_no,
        source_bill_date=sauda.source_bill_date,
        allow_overdraw=bool(sauda.allow_overdraw),
        ship_same_as_bill=bool(sauda.ship_same_as_bill),
        ship_name=(sauda.ship_name or "").strip(),
        ship_place=(sauda.ship_place or "").strip(),
    )


def _spoken_numbers(text: str) -> set[str]:
    """Digits the person actually said. A model may not invent a rate."""
    found: set[str] = set()
    for match in re.finditer(r"\d+(?:[.,]\d+)?", text or ""):
        raw = match.group(0).replace(",", "")
        found.add(raw)
        try:
            number = float(raw)
        except ValueError:
            continue
        if number == int(number):
            found.add(str(int(number)))
    return found


def _number_was_spoken(text: str, value) -> bool:
    if value is None or value == "":
        return False
    spoken = _spoken_numbers(text)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    if number == int(number) and str(int(number)) in spoken:
        return True
    return str(number) in spoken or f"{number:.2f}" in spoken


def _ground_sarvam(text: str, prop: dict) -> dict:
    """Drop prices and quantities Sarvam did not hear in the sentence."""
    lines = []
    for row in prop.get("lines") or []:
        if not isinstance(row, dict):
            continue
        item = dict(row)
        if not _number_was_spoken(text, item.get("rate")):
            item["rate"] = None
        if not _number_was_spoken(text, item.get("qty")):
            item["qty"] = 0
        lines.append(item)
    out = dict(prop)
    out["lines"] = lines
    if not _number_was_spoken(text, out.get("amount")):
        out.pop("amount", None)
    return out


def _merge(sauda: Sauda, prop: dict | None, conn, spoken: str = "") -> bool:
    """Plug fills gaps only; rules keep everything they resolved."""
    if not prop:
        return False
    changed = False
    if sauda.party.status != "resolved":
        praw = str(prop.get("party_raw") or "").strip()
        if praw:
            ref = matcher.match_party(praw, conn)
            if ref.status == "resolved":
                ref.raw = sauda.party.raw or praw
                sauda.party = ref
                changed = True
    plines = prop.get("lines") or []
    if not sauda.lines and plines:
        for pl in plines:
            sauda.lines.append(SaudaLine(
                raw_name=str(pl.get("raw_name") or "").strip(),
                qty=_as_float(pl.get("qty"), 0.0),
                rate=_opt_float(pl.get("rate")),
            ))
            changed = True
    elif sauda.lines and len(plines) == len(sauda.lines):
        spoken_l = (spoken or "").lower()
        for ln, pl in zip(sauda.lines, plines):
            proposed = str(pl.get("raw_name") or "").strip()
            current = (ln.raw_name or "").strip()
            if proposed and (
                not current
                or (spoken_l and proposed.lower() in spoken_l and current.lower() not in spoken_l)
            ):
                ln.raw_name = proposed
                changed = True
            if ln.qty <= 0:
                qty = _as_float(pl.get("qty"), ln.qty)
                if qty > ln.qty:
                    ln.qty = qty
                    changed = True
            if ln.rate is None:
                rate = _opt_float(pl.get("rate"))
                if rate is not None:
                    ln.rate = rate
                    ln.rate_source = "spoken"
                    changed = True
    return changed

def _as_float(x, default: float) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _opt_float(x) -> float | None:
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def _record_utterance(text: str, lang_hint: str) -> int:
    conn = db.get_conn()
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO utterances (raw_text, lang_hint) VALUES (?, ?)",
            (text, lang_hint),
        )
        utt_id = cur.lastrowid
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('heard', 'utterance', ?, ?)",
            (utt_id, json.dumps({"text": text}, ensure_ascii=False)),
        )
    return utt_id


def _persist_draft(utt_id: int, text: str, sauda: Sauda, extractor: str,
                   tokens_in: int | None, tokens_out: int | None) -> DraftOut:
    out = compose(0, utt_id, text, sauda, extractor)
    with db.tx() as c:
        if tokens_in is not None:
            c.execute(
                "UPDATE utterances SET tokens_in = ?, tokens_out = ? WHERE id = ?",
                (tokens_in, tokens_out, utt_id),
            )
        cur = c.execute(
            "INSERT INTO drafts (utterance_id, sauda_json, confidence,"
            " questions_json, extractor, status)"
            " VALUES (?, ?, ?, ?, ?, 'open')",
            (utt_id, sauda.model_dump_json(), out.confidence,
             json.dumps(out.questions, ensure_ascii=False), out.extractor),
        )
        draft_id = cur.lastrowid
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('drafted', 'draft', ?, ?)",
            (draft_id, json.dumps({"extractor": out.extractor})),
        )
        if out.questions:
            c.execute(
                "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
                " VALUES ('questioned', 'draft', ?, ?)",
                (draft_id, json.dumps({"questions": out.questions},
                                      ensure_ascii=False)),
            )
    out.draft_id = draft_id
    return out


def stock_hear(text: str, fields: dict | None = None,
               source: str = "paste") -> DraftOut:
    """OCR/paste ka rasta: deterministic extractors pehle se fields bana
    chuke hote hain. LLM plug GAPS bhar sakta hai — par jo serial
    raw_text ka hissa nahi wo ZEHER hai: drop + sawaal. Kabhi invent nahi."""
    text = text.strip()
    fields = fields or {}
    utt_id = _record_utterance(text, source)

    sauda = Sauda(kind="stock_in")
    spoken_lower = (text or "").lower()
    serials = [str(c).strip() for c in fields.get("serials", [])
               if str(c).strip() and str(c).lower() in spoken_lower]
    qty = _as_float(fields.get("qty"), 0.0)
    if not qty and serials:
        qty = float(len(serials))          # serial gin ke qty — invent nahi
    # HSN: OCR/paste sirf tab jab raw_text me label+code USI line par ho.
    # Column header ke neeche amount ghadna = zeher, serial jaisa drop.
    from app import ocr as _ocr
    hsn = _ocr.explicit_hsn(text)
    bill_lines = fields.get("lines") or []
    sauda.lines = []
    for row in bill_lines:
        nm = str(row.get("raw_name") or "").strip()
        if not nm:
            continue
        rate_v = row.get("rate")
        rate = None
        try:
            if rate_v is not None and str(rate_v).strip() != "":
                rate = float(rate_v)
                if rate <= 0:
                    rate = None
        except (TypeError, ValueError):
            rate = None
        sauda.lines.append(SaudaLine(
            raw_name=nm,
            qty=_as_float(row.get("qty"), 0.0),
            hsn=str(row.get("hsn") or hsn or "").strip(),
            rate=rate,
            rate_source="spoken" if rate is not None else None,
        ))
    if not sauda.lines:
        sauda.lines = [SaudaLine(
            raw_name=str(fields.get("raw_name") or "").strip(),
            qty=qty, hsn=hsn)]
    supplier = str(fields.get("supplier_name") or "").strip()
    gstin = str(fields.get("supplier_gstin") or "").strip().upper()
    if supplier or gstin:
        sauda.party = PartyRef(
            raw=supplier, name=supplier or "(supplier?)",
            gstin=gstin, status="unresolved")
    sauda.source_bill_no = str(fields.get("invoice_no") or "").strip()
    sauda.source_bill_date = str(fields.get("invoice_date") or "").strip()
    sauda.brand = str(fields.get("brand") or "")
    sauda.model = str(fields.get("model") or "")
    sauda.batch_code = str(fields.get("batch_code") or "")
    sauda.expiry = str(fields.get("expiry") or "")
    sauda.serials = serials

    extractor = "rules"
    needs_help = not any((ln.raw_name or "").strip() for ln in sauda.lines)
    if needs_help and llm.available():
        try:
            from app import rag as rag_mod
            brief = rag_mod.enrich_catalog_brief(
                text, catalog_brief(db.get_conn()))
            prop, tin, tout = llm.propose_sauda(text, brief)
            if prop is not None:
                # sirf naam/qty gap-fill; serial sirf raw_text me ho to
                for code in (prop.get("serials") or []):
                    if str(code).lower() in spoken_lower \
                            and code not in sauda.serials:
                        sauda.serials.append(str(code))
                if sauda.lines and not sauda.lines[0].raw_name \
                        and prop.get("party_raw"):
                    sauda.lines[0].raw_name = str(prop["party_raw"])[:60]
                extractor = "llm"
        except Exception:  # noqa: BLE001 — plug off = paste hi sach hai
            extractor = "rules"
    dropped = [str(c) for c in fields.get("serials", [])
               if str(c).strip() and str(c).lower() not in spoken_lower]
    if dropped:
        sauda.notes = (sauda.notes + " | hallucinated serials dropped: "
                       + ", ".join(dropped)).strip(" |")

    out = _persist_draft(utt_id, text, sauda, extractor, None, None)
    return out


def draft_from_sauda(sauda: Sauda, raw_text: str, *,
                    lang_hint: str = "attention") -> DraftOut:
    """Persist an already-built Sauda through the normal draft pipeline.

    Used by attention purchase prep — same drafts/questions/edit/HAAN path
    as hear(). Does not invent qty/rate/party; caller must set facts.
    """
    text = (raw_text or "").strip() or "(attention purchase)"
    utt_id = _record_utterance(text, lang_hint)
    return _persist_draft(utt_id, text, sauda, "rules", None, None)


def hear(text: str, lang_hint: str = "hi-en") -> DraftOut:
    text = text.strip()
    conn = db.get_conn()
    utt_id = _record_utterance(text, lang_hint)

    # OUR ear first. Always.
    sauda, _parse_questions = rule_parser.parse(text, conn)
    extractor = "rules"
    tokens_in = tokens_out = None

    # Rules are the counter. A complete parse returns now — no catalog
    # brief, no cloud round trip. The model fills a real gap only, and
    # still cannot invent a price or replace a number the rules heard.
    if sauda.kind in ("stock_in", "stock_adjust"):
        needs_help = (
            not sauda.lines
            or any(not (ln.raw_name or "").strip() for ln in sauda.lines)
        )
    elif sauda.kind in MONEY_KINDS:
        needs_help = sauda.amount is None or sauda.amount <= 0
    else:
        needs_help = (
            not sauda.lines
            or any(ln.rate is None for ln in sauda.lines)
            or any(ln.qty <= 0 for ln in sauda.lines)
        )
    use_sarvam = llm.extractor_mode() == "sarvam"
    if needs_help and llm.available():
        try:
            from app import rag as rag_mod
            brief = rag_mod.enrich_catalog_brief(text, catalog_brief(conn))
            prop, tin, tout = llm.propose_sauda(text, brief)
            if prop is not None:
                if use_sarvam:
                    prop = _ground_sarvam(text, prop)
                if _merge(sauda, prop, conn, text if use_sarvam else ""):
                    extractor = "llm"
                    tokens_in, tokens_out = tin, tout
        except Exception:  # noqa: BLE001 — cloud hiccups never become counter UI
            extractor = "rules"

    out = _persist_draft(utt_id, text, sauda, extractor, tokens_in, tokens_out)
    return out


def append_heard(draft_id: int, text: str, lang_hint: str = "hi-en") -> DraftOut:
    """Second speak on an open bill.

    Adds the new lines only. Party, payment, and the lines already on the
    bill stay. Rules run first. This never stamps.
    """
    text = (text or "").strip()
    if not text:
        raise DraftError("kya bola?")
    sauda, row = load_open_draft(draft_id)
    if sauda.kind not in ("sale", "purchase", "return", "purchase_return"):
        raise DraftError("ye khula bill nahi — item yahin nahi jud sakta")
    conn = db.get_conn()
    extra, _questions = rule_parser.parse(text, conn)
    fresh: list[SaudaLine] = []
    for ln in extra.lines:
        name = (ln.raw_name or "").strip()
        if len(name) < 2 or name in ("(saman?)", "(party?)"):
            continue
        fresh.append(ln)
    if not fresh:
        raise DraftError("kya saaman? naam bolo.")
    sauda.lines.extend(fresh)
    prev = conn.execute(
        "SELECT raw_text FROM utterances WHERE id = ?", (row["utterance_id"],)
    ).fetchone()
    spoken = ((prev["raw_text"] if prev else "") + "\n" + text).strip()
    _record_utterance(text, lang_hint)
    out = compose(draft_id, row["utterance_id"], spoken, sauda, "rules")
    with db.tx() as c:
        c.execute(
            "UPDATE drafts SET sauda_json = ?, confidence = ?, questions_json = ?"
            " WHERE id = ?",
            (sauda.model_dump_json(), out.confidence,
             json.dumps(out.questions, ensure_ascii=False), draft_id),
        )
        c.execute(
            "UPDATE utterances SET raw_text = ? WHERE id = ?",
            (spoken, row["utterance_id"]),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('edited', 'draft', ?, ?)",
            (draft_id, json.dumps({"append": text}, ensure_ascii=False)),
        )
    return out


# ------------------------------------------------------------------ edit


def _slug(name: str, c) -> str:
    return matcher.next_slug(c, name, "parties")


class DraftError(Exception):
    pass


def load_open_draft(draft_id: int) -> tuple[Sauda, dict]:
    row = db.get_conn().execute(
        "SELECT * FROM drafts WHERE id = ?", (draft_id,)
    ).fetchone()
    if row is None:
        raise DraftError(f"draft {draft_id} nahi mila")
    if row["status"] != "open":
        raise DraftError(f"ye draft pehle hi {row['status']} ho chuka hai")
    return Sauda.model_validate_json(row["sauda_json"]), dict(row)


def edit_draft(draft_id: int, body: EditBody) -> DraftOut:
    """The owner's fingers are truth. Re-match changed names, recompute all
    money in Python, and teach the graph whenever a name was overridden."""
    sauda, row = load_open_draft(draft_id)

    with db.tx() as c:
        if body.party_pick_id:
            prow = c.execute(
                "SELECT * FROM parties WHERE id = ?", (body.party_pick_id,)
            ).fetchone()
            if prow is None:
                raise DraftError("wo party abhi ledger me nahi hai")
            raw_for_alias = body.party_raw or sauda.party.raw
            sauda.party = PartyRef(
                raw=sauda.party.raw or body.party_raw or "",
                id=prow["id"], name=prow["name"], place=prow["place"],
                gstin=prow["gstin"],
                state_code=gst.supply_state(
                    prow["gstin"], prow["state_code"], shop.state_code(c)),
                status="resolved", candidates=[],
            )
            if raw_for_alias:  # the moat: this mouth now means this ledger
                matcher.learn_alias("party", prow["id"], raw_for_alias, c)
        elif body.party_raw:
            ref = matcher.match_party(body.party_raw, c)
            if body.create_party and ref.status != "resolved":
                # a new ledger ONLY on purpose, and only when no match exists
                pid = _slug(body.party_raw, c)
                pname = body.party_raw.strip().title()
                shop_code = shop.state_code(c)
                c.execute(
                    "INSERT INTO parties (id, name, state_code) VALUES (?, ?, ?)",
                    (pid, pname, shop_code),
                )
                matcher.learn_alias("party", pid, body.party_raw, c)
                sauda.party = PartyRef(raw=body.party_raw, id=pid, name=pname,
                                       state_code=shop_code, status="resolved")
            elif ref.status == "resolved":
                ref.raw = body.party_raw
                sauda.party = ref
            else:
                sauda.party.raw = body.party_raw  # question stands till pick/create
        if body.party_salutation is not None:
            sauda.party.salutation = (body.party_salutation or "").strip()
        if body.party_state_code is not None:
            code = (body.party_state_code or "").strip()
            if len(code) >= 2 and code[:2].isdigit():
                sauda.place_of_supply = code[:2]
                sauda.party.state_code = sauda.place_of_supply
                if sauda.party.id:
                    c.execute(
                        "UPDATE parties SET state_code = ? WHERE id = ?",
                        (sauda.place_of_supply, sauda.party.id),
                    )
            else:
                sauda.place_of_supply = ""
        if body.ship_same_as_bill is not None:
            sauda.ship_same_as_bill = bool(body.ship_same_as_bill)
            if sauda.ship_same_as_bill:
                sauda.ship_name = ""
                sauda.ship_place = ""
        if body.ship_name is not None:
            sauda.ship_name = body.ship_name.strip()
            if sauda.ship_name:
                sauda.ship_same_as_bill = False
        if body.ship_place is not None:
            sauda.ship_place = body.ship_place.strip()
            if sauda.ship_place:
                sauda.ship_same_as_bill = False
        if body.kind is not None:
            sauda.kind = body.kind
        if body.pay_mode is not None:
            sauda.pay_mode = body.pay_mode
        if body.amount is not None:
            sauda.amount = max(body.amount, 0.0)
        if body.paid is not None:
            sauda.paid_paise = gst.to_paise(max(body.paid, 0.0))
        if body.paid_mode is not None:
            sauda.paid_mode = body.paid_mode
        if body.notes is not None:
            sauda.notes = body.notes
        # stock draft edits — owner ke unglion ka sach
        if body.brand is not None:
            sauda.brand = body.brand
        if body.model is not None:
            sauda.model = body.model
        if body.batch_code is not None:
            sauda.batch_code = body.batch_code
        if body.expiry is not None:
            sauda.expiry = body.expiry
        if body.serials is not None:
            # owner ke ungle sach hain — guard sirf model/OCR path par hai
            sauda.serials = [(c or "").strip() for c in body.serials
                             if (c or "").strip()]
        if body.tax_inclusive is not None:
            sauda.tax_inclusive = body.tax_inclusive
        if body.gst_bill is not None:
            sauda.gst_bill = body.gst_bill
        if body.allow_overdraw is not None:
            sauda.allow_overdraw = body.allow_overdraw
        line_serials_touched = False
        for le in body.lines:
            if le.drop:
                if 0 <= le.index < len(sauda.lines):
                    sauda.lines.pop(le.index)
                continue
            if le.index == len(sauda.lines):
                # "+ saaman": nayi khaali line — owner ungli se bharega
                new_sns = (
                    [(s or "").strip() for s in (le.serials or [])
                     if (s or "").strip()]
                    if le.serials is not None else []
                )
                if le.serials is not None:
                    line_serials_touched = True
                sauda.lines.append(SaudaLine(
                    raw_name=(le.name or "").strip(),
                    qty=le.qty if le.qty is not None else 1.0,
                    unit=(le.unit or None),
                    rate=le.rate, gst_rate=le.gst_rate,
                    hsn=(le.hsn or "").strip(),
                    discount=float(le.discount or 0),
                    serials=new_sns))
            elif 0 <= le.index < len(sauda.lines):
                ln = sauda.lines[le.index]
                if le.hsn is not None:
                    ln.hsn = le.hsn.strip()
                if le.unit is not None:
                    ln.unit = le.unit.strip() or None
                    if ln.unit:
                        hit_u = matcher.match_sku(ln.raw_name, conn=c)
                        if hit_u.id:
                            c.execute(
                                "UPDATE skus SET unit = ? WHERE id = ?",
                                (ln.unit, hit_u.id),
                            )
                if le.name is not None:
                    ln.raw_name = le.name
                    # Owner ne naam UNGLO se likha = nayi cheez ki marzi.
                    # Vyapar jaisa: naam likhte hi item ban jaata hai —
                    # sawaal ka jhang na rahe. '+ naya banao' ab bhi hai.
                    # Do milte naam = ask, naya SKU silent nahi.
                    if le.name.strip():
                        hit = matcher.match_sku(le.name, conn=c)
                        if hit.status == "unlisted":
                            kitab.create_sku(
                                le.name,
                                unit=(ln.unit or "pcs"),
                                hsn=ln.hsn, conn=c)
                if le.sku_pick_id:
                    srow = c.execute(
                        "SELECT * FROM skus WHERE id = ?", (le.sku_pick_id,)
                    ).fetchone()
                    if srow is None:
                        raise DraftError("wo item list me nahi hai")
                    raw_for_alias = ln.raw_name or le.name or srow["name"]
                    needle = matcher.norm(raw_for_alias)
                    if needle:
                        c.execute(
                            "DELETE FROM aliases WHERE kind='sku' AND alias_norm = ?"
                            " AND entity_id != ?",
                            (needle, srow["id"]),
                        )
                    matcher.learn_alias("sku", srow["id"], raw_for_alias, c)
                    ln.raw_name = srow["name"]
                if le.make_item and ln.raw_name.strip():
                    hit = matcher.match_sku(ln.raw_name, conn=c)
                    if hit.status == "ambiguous":
                        raise DraftError(
                            "pehle item chuno — do naam milte hain")
                    kitab.create_sku(ln.raw_name, hsn=ln.hsn, conn=c)
                if le.qty is not None:
                    ln.qty = le.qty
                if le.rate is not None:
                    ln.rate, ln.rate_source = le.rate, "spoken"
                if le.gst_rate is not None:
                    ln.gst_rate = max(float(le.gst_rate), 0.0)
                if le.discount is not None:
                    ln.discount = max(float(le.discount), 0.0)
                if le.serials is not None:
                    line_serials_touched = True
                    ln.serials = [(s or "").strip() for s in le.serials
                                  if (s or "").strip()]
                if le.hsn is not None:
                    sku = matcher.match_sku(ln.raw_name, conn=c)
                    if sku.id:
                        kitab.set_sku_hsn(sku.id, ln.hsn, c)
        # New Bill / pad: har line ka S/N usi line pe — draft.serials flat
        # list se pehli line pe dump mat karo.
        if line_serials_touched:
            sauda.serials = [
                s for ln in sauda.lines for s in (ln.serials or [])
                if (s or "").strip()
            ]
        # Ungli ne line chhua = item Kitab me. Hear pe silent create nahi —
        # qty/rate/gst/naam kisi bhi edit par unlisted naam ban jaata hai
        # (warna HAAN '+ naya banao' pe atak jata hai, save nahi lagta).
        if body.lines:
            for ln in sauda.lines:
                name = (ln.raw_name or "").strip()
                if not name:
                    continue
                hit = matcher.match_sku(name, conn=c)
                if hit.status == "unlisted":
                    kitab.create_sku(name, unit=(ln.unit or "pcs"),
                                     hsn=ln.hsn, conn=c)

    spoken = db.get_conn().execute(
        "SELECT raw_text FROM utterances WHERE id = ?", (row["utterance_id"],)
    ).fetchone()["raw_text"]
    out = compose(draft_id, row["utterance_id"], spoken, sauda, row["extractor"])
    with db.tx() as c:
        c.execute(
            "UPDATE drafts SET sauda_json = ?, confidence = ?, questions_json = ?"
            " WHERE id = ?",
            (sauda.model_dump_json(), out.confidence,
             json.dumps(out.questions, ensure_ascii=False), draft_id),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('edited', 'draft', ?, ?)",
            (draft_id, json.dumps({"patches": body.model_dump(exclude_none=True)},
                                  ensure_ascii=False)),
        )
    return out


_BILL_KINDS = ("sale", "purchase", "return", "purchase_return")
# Stamp takes stock out of these. Admit puts the spoken qty in first,
# so HAAN can sell it without going negative. stock_in is the add itself.
_INWARD_ON_ADMIT = ("sale", "purchase_return", "stock_adjust", "stock_in")


def _clean_serials(raw: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for bit in raw or []:
        code = " ".join((bit or "").split())
        if not code:
            continue
        key = code.casefold()
        if key in seen:
            raise DraftError(f"ye serial do baar likha hai: {code}")
        seen.add(key)
        out.append(code)
    return out


def admit_missing_item(draft_id: int, body: AdmitItemBody) -> AdmitItemOut:
    """Owner said yes to a spoken item that was not in the list.

    Search first. Create the SKU only when nothing matches. Put the
    confirmed quantity in through the stock ledger. A sale stays open
    so HAAN can still stamp that same draft. This function never stamps.
    """
    from decimal import Decimal

    from app import stock as stockmod

    sauda, row = load_open_draft(draft_id)
    name_in = (body.name or "").strip()
    if name_in in ("(saman?)", "(party?)"):
        name_in = ""
    idx = body.line_index
    # A valid line index is the row the owner pointed at. Rename it.
    # A fresh line is only added when that index is not on the bill.
    if not (0 <= idx < len(sauda.lines)):
        found = next(
            (
                i for i, line in enumerate(sauda.lines)
                if name_in
                and (line.raw_name or "").strip().casefold() == name_in.casefold()
            ),
            None,
        )
        if found is not None:
            idx = found
        elif name_in and any(ch.isalpha() for ch in name_in):
            sauda.lines.append(SaudaLine(raw_name=name_in, qty=body.qty or 1))
            idx = len(sauda.lines) - 1
        elif not sauda.lines:
            raise DraftError("kya saaman? naam bolo.")
        else:
            idx = next(
                (i for i, line in enumerate(sauda.lines) if (line.raw_name or "").strip()),
                0,
            )
    if not sauda.lines:
        raise DraftError("kya saaman? naam bolo.")
    ln = sauda.lines[idx]
    name = (name_in or ln.raw_name or "").strip()
    if name in ("(saman?)", "(party?)"):
        name = ""
    if len(name) < 2 or not any(ch.isalpha() for ch in name):
        raise DraftError("naam likho pehle")
    ln.raw_name = name
    if (body.unit or "").strip():
        ln.unit = body.unit.strip().lower()[:16]
    if (body.hsn or "").strip():
        ln.hsn = body.hsn.strip()[:16]
    if body.gst_rate is not None:
        ln.gst_rate = float(body.gst_rate)

    if body.rate is not None:
        paise = gst.to_paise(body.rate)
        if paise < 0:
            raise DraftError("rate theek nahi")
        ln.rate = float(Decimal(paise) / Decimal(100))
        ln.rate_source = "spoken"

    raw_qty = body.qty if body.qty is not None else abs(float(ln.qty or 0))
    try:
        qty = stockmod.parse_qty(raw_qty)
    except stockmod.StockError as e:
        raise DraftError(str(e)) from None
    ln.qty = -qty if sauda.kind == "stock_adjust" else qty

    sku_id = ""
    try:
        with db.tx() as c:
            trade_row = c.execute(
                "SELECT trade FROM shop WHERE id = 1").fetchone()
            trade = (trade_row["trade"] if trade_row else "general") or "general"
            hit = matcher.match_sku(name, conn=c)
            if hit.status == "ambiguous":
                raise DraftError("pehle item chuno — do naam milte hain")
            if hit.status == "resolved" and hit.id:
                track = stockmod.track_of(c, hit.id)
            else:
                track = "serial" if trade == "electronics" else "qty"

            # Refuse before any SKU write. create_sku's index commits.
            codes: list[str] = []
            batch = (body.batch_code or sauda.batch_code or "").strip()
            if track == "serial":
                spoken = list(body.serials or []) or (
                    list(ln.serials or []) + list(sauda.serials or []))
                codes = _clean_serials(spoken)
                need = int(round(qty))
                if abs(qty - need) > 1e-6:
                    raise DraftError("serial maal tukde nahi — poori piece")
                if len(codes) != need:
                    raise DraftError(
                        f"{need} piece ke {need} serial/IMEI chahiye "
                        "— invent nahi karte")
            elif track == "batch" and not batch:
                raise DraftError(f"'{name}' ka batch/lot number?")

            if hit.status == "resolved" and hit.id:
                sku_id = hit.id
                ln.raw_name = hit.name or name
            else:
                made = kitab.create_sku(
                    name,
                    unit=(ln.unit or "pcs"),
                    hsn=ln.hsn or "",
                    gst_rate=ln.gst_rate,
                    last_rate=ln.rate,
                    track=track,
                    conn=c,
                )
                sku_id = made["id"]
                ln.raw_name = made.get("name") or name
                track = stockmod.track_of(c, sku_id)

            if track == "serial":
                ln.serials = codes
            elif track == "batch":
                sauda.batch_code = batch
            else:
                ln.serials = []
            sauda.serials = [
                s for line in sauda.lines for s in (line.serials or []) if s
            ]

            already = c.execute(
                "SELECT COUNT(*) FROM stock_moves WHERE utterance_id = ?"
                " AND reason = 'speak' AND qty > 0",
                (row["utterance_id"],),
            ).fetchone()[0]
            inward = sauda.kind in _INWARD_ON_ADMIT and not already
            if inward:
                if track == "serial":
                    for code in stockmod.add_serials(c, sku_id, codes):
                        stockmod.move(
                            c, sku_id, 1, "speak", serial_code=code,
                            utterance_id=row["utterance_id"], note="voice add",
                        )
                elif track == "batch":
                    stockmod.upsert_lot(
                        c, sku_id, batch, qty, expiry=sauda.expiry or "",
                    )
                    stockmod.move(
                        c, sku_id, qty, "speak", batch_code=batch,
                        utterance_id=row["utterance_id"], note="voice add",
                    )
                else:
                    stockmod.move(
                        c, sku_id, qty, "speak",
                        utterance_id=row["utterance_id"], note="voice add",
                    )
            if sauda.kind == "stock_in":
                c.execute(
                    "UPDATE drafts SET status = 'voided' WHERE id = ?",
                    (draft_id,),
                )
                c.execute(
                    "INSERT INTO events (kind, subject_type, subject_id,"
                    " payload_json) VALUES ('voided', 'draft', ?, ?)",
                    (draft_id, json.dumps(
                        {"admit": True, "sku_id": sku_id, "qty": qty},
                        ensure_ascii=False)),
                )
    except stockmod.StockError as e:
        raise DraftError(str(e)) from None

    spoken = db.get_conn().execute(
        "SELECT raw_text FROM utterances WHERE id = ?", (row["utterance_id"],)
    ).fetchone()["raw_text"]
    out = compose(draft_id, row["utterance_id"], spoken, sauda, row["extractor"])
    with db.tx() as c:
        c.execute(
            "UPDATE drafts SET sauda_json = ?, confidence = ?, questions_json = ?"
            " WHERE id = ?",
            (sauda.model_dump_json(), out.confidence,
             json.dumps(out.questions, ensure_ascii=False), draft_id),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('edited', 'draft', ?, ?)",
            (draft_id, json.dumps(
                {"admit": True, "sku_id": sku_id, "qty": qty},
                ensure_ascii=False)),
        )
    on_hand = stockmod.qty_of(db.get_conn(), sku_id)
    return AdmitItemOut(
        draft=out,
        bill_pending=sauda.kind != "stock_in",
        sku_id=sku_id,
        stock_qty=float(on_hand),
    )
