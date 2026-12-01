"""Quotations — offer paper, not a bill.

A quotation MUST NOT write stock_moves, khata_lines, or sale instruments.
Convert builds a sale draft from the stored lines (no retyping). Stock /
khata / sales move only after HAAN stamp of that draft.

Statuses: draft → sent → accepted → converted
          any open → cancelled | expired
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from app import db, extract, gst, kitab, matcher, shop as shop_row
from app.extract import DraftError
from app.models import PartyRef, Sauda, SaudaLine
from app.stamping import fy_of

STATUSES = (
    "draft", "sent", "accepted", "expired", "cancelled", "converted",
)

TRANSITIONS: dict[str, set[str]] = {
    "draft": {"sent", "cancelled", "expired", "converted"},
    "sent": {"accepted", "cancelled", "expired", "converted"},
    "accepted": {"converted", "cancelled", "expired"},
    "expired": {"cancelled"},
    "cancelled": set(),
    "converted": set(),
}

CONVERTIBLE = {"draft", "sent", "accepted"}


class QuotationError(Exception):
    def __init__(self, detail: str, status: int = 409):
        super().__init__(detail)
        self.detail = detail
        self.status = status


class QuoteLineIn(BaseModel):
    name: str = Field(min_length=1)
    qty: float = 1
    rate: float
    gst_rate: float | None = None
    hsn: str = ""
    unit: str = "pcs"
    discount: float = 0
    sku_id: str | None = None


class QuoteCreateBody(BaseModel):
    party_id: str | None = None
    party_name: str = ""
    party_place: str = ""
    party_gstin: str = ""
    party_state_code: str = ""
    valid_until: str = ""
    notes: str = ""
    tax_inclusive: bool | None = None
    lines: list[QuoteLineIn] = Field(min_length=1)


class QuoteConvertBody(BaseModel):
    haan: bool = False
    pay_mode: str = "cash"


def _today() -> str:
    return date.today().isoformat()


def _parse_day(raw: str) -> str:
    t = (raw or "").strip()[:10]
    if len(t) == 10 and t[4] == "-" and t[7] == "-":
        date.fromisoformat(t)
        return t
    return ""


def _shop(conn=None):
    return shop_row.current(conn)


def _next_number(c, fy: int, prefix: str) -> str:
    c.execute(
        "INSERT OR IGNORE INTO quote_seq (fy_year, last) VALUES (?, 0)", (fy,)
    )
    c.execute("UPDATE quote_seq SET last = last + 1 WHERE fy_year = ?", (fy,))
    seq = c.execute(
        "SELECT last FROM quote_seq WHERE fy_year = ?", (fy,)
    ).fetchone()["last"]
    pfx = (prefix or "BOL").strip().upper()[:8]
    return f"{pfx}-Q-{fy}-{int(seq):05d}"


def _party_snapshot(body: QuoteCreateBody) -> dict[str, str]:
    conn = db.get_conn()
    pid = (body.party_id or "").strip()
    if pid:
        row = conn.execute(
            "SELECT id, name, place, gstin, state_code FROM parties WHERE id = ?",
            (pid,),
        ).fetchone()
        if row is None:
            raise QuotationError("party nahi mili", 404)
        return {
            "party_id": row["id"],
            "party_name": row["name"] or "",
            "party_place": row["place"] or "",
            "party_gstin": row["gstin"] or "",
            "party_state_code": (row["state_code"] or shop_row.state_code())[:2],
        }
    name = (body.party_name or "").strip()
    if name:
        ref = matcher.match_party(name)
        if ref.status == "resolved" and ref.id:
            return {
                "party_id": ref.id,
                "party_name": ref.name,
                "party_place": ref.place or body.party_place,
                "party_gstin": ref.gstin or body.party_gstin,
                "party_state_code": (ref.state_code or body.party_state_code
                                     or shop_row.state_code())[:2],
            }
    shop_code = shop_row.state_code()
    return {
        "party_id": "",
        "party_name": name,
        "party_place": (body.party_place or "").strip(),
        "party_gstin": (body.party_gstin or "").strip().upper(),
        "party_state_code": (body.party_state_code or shop_code)[:2] or shop_code,
    }


def _compute_totals(lines: list[dict], party_state: str,
                    inclusive: bool) -> tuple[list[dict], Any]:
    shop_code = shop_row.state_code()
    srow = _shop()
    default_gst = float(srow["default_gst"]) if srow and srow["default_gst"] else 18
    priced: list[tuple[int, int, float]] = []
    exclusive_lines: list[tuple[int, float]] = []
    stored: list[dict] = []
    for raw in lines:
        name = (raw.get("name") or "").strip()
        if not name:
            continue
        qty = float(raw.get("qty") or 0)
        rate = float(raw.get("rate") or 0)
        if qty <= 0 or rate < 0:
            raise QuotationError("qty aur rate sahi likho")
        gst_rate = raw.get("gst_rate")
        gst_rate = default_gst if gst_rate is None else float(gst_rate)
        disc = max(float(raw.get("discount") or 0), 0)
        sku_id = (raw.get("sku_id") or "").strip() or None
        hsn = (raw.get("hsn") or "").strip()
        unit = (raw.get("unit") or "pcs").strip() or "pcs"
        if sku_id:
            s = db.get_conn().execute(
                "SELECT id, name, hsn, gst_rate, unit FROM skus WHERE id = ?",
                (sku_id,),
            ).fetchone()
            if s is not None:
                name = s["name"] or name
                hsn = hsn or (s["hsn"] or "")
                unit = unit or (s["unit"] or "pcs")
                if raw.get("gst_rate") is None and s["gst_rate"] is not None:
                    gst_rate = float(s["gst_rate"])
        if inclusive:
            total, taxable = gst.inclusive_from_line(qty, rate, gst_rate, disc)
            priced.append((taxable, total, gst_rate))
        else:
            taxable = gst.line_net_paise(qty, rate, disc)
            exclusive_lines.append((taxable, gst_rate))
            total = 0
        stored.append({
            "name": name,
            "qty": qty,
            "rate": rate,
            "gst_rate": gst_rate,
            "hsn": hsn,
            "unit": unit,
            "discount": disc,
            "sku_id": sku_id,
            "taxable_paise": 0,
            "line_total_paise": 0,
        })
        if inclusive:
            stored[-1]["taxable_paise"] = taxable
            stored[-1]["line_total_paise"] = total
    if not stored:
        raise QuotationError("kam se kam ek item chahiye")
    if inclusive:
        totals = gst.totals_from_inclusive_lines(priced, party_state, shop_code)
    else:
        totals = gst.totals_for(exclusive_lines, party_state, shop_code)
        # fill line totals as taxable + allocated later; store taxable
        for i, (taxable, rate) in enumerate(exclusive_lines):
            stored[i]["taxable_paise"] = taxable
            cgst, sgst, igst = gst.split_gst(
                taxable, rate, party_state, shop_code)
            stored[i]["line_total_paise"] = taxable + cgst + sgst + igst
    return stored, totals


def _row_out(r) -> dict[str, Any]:
    lines = json.loads(r["lines_json"]) if r["lines_json"] else []
    return {
        "id": int(r["id"]),
        "number": r["number"],
        "fy_year": int(r["fy_year"]),
        "status": r["status"],
        "party_id": r["party_id"] or None,
        "party_name": r["party_name"] or "",
        "party_place": r["party_place"] or "",
        "party_gstin": r["party_gstin"] or "",
        "party_state_code": r["party_state_code"] or "",
        "dated": r["dated"],
        "valid_until": r["valid_until"] or "",
        "notes": r["notes"] or "",
        "lines": lines,
        "taxable_paise": int(r["taxable_paise"] or 0),
        "cgst_paise": int(r["cgst_paise"] or 0),
        "sgst_paise": int(r["sgst_paise"] or 0),
        "igst_paise": int(r["igst_paise"] or 0),
        "round_off_paise": int(r["round_off_paise"] or 0),
        "grand_total_paise": int(r["grand_total_paise"] or 0),
        "converted_instrument_id": r["converted_instrument_id"],
        "converted_draft_id": r["converted_draft_id"],
        "created_by": r["created_by"] or "",
        "created_ts": r["created_ts"],
        "updated_ts": r["updated_ts"],
        "moves_stock": False,
        "moves_khata": False,
        "is_sale": False,
    }


def _expire_if_needed(c, row) -> Any:
    if row is None:
        return row
    if row["status"] not in ("draft", "sent", "accepted"):
        return row
    until = (row["valid_until"] or "").strip()
    if until and until < _today():
        c.execute(
            "UPDATE quotations SET status = 'expired',"
            " updated_ts = datetime('now','localtime') WHERE id = ?",
            (row["id"],),
        )
        return c.execute(
            "SELECT * FROM quotations WHERE id = ?", (row["id"],)
        ).fetchone()
    return row


def create(body: QuoteCreateBody, actor: str = "") -> dict:
    party = _party_snapshot(body)
    srow = _shop()
    inclusive = bool(srow["tax_inclusive"]) if srow else True
    if body.tax_inclusive is not None:
        inclusive = bool(body.tax_inclusive)
    pos = gst.supply_state(
        party["party_gstin"], party["party_state_code"], shop_row.state_code())
    stored, totals = _compute_totals(
        [ln.model_dump() for ln in body.lines], pos, inclusive)
    valid_until = _parse_day(body.valid_until)
    fy = fy_of(date.today(), srow["fy_start_month"] if srow else 4)
    prefix = (srow["invoice_prefix"] if srow else None) or "BOL"
    with db.tx() as c:
        number = _next_number(c, fy, prefix)
        cur = c.execute(
            "INSERT INTO quotations ("
            " number, fy_year, status, party_id, party_name, party_place,"
            " party_gstin, party_state_code, dated, valid_until, lines_json,"
            " notes, taxable_paise, cgst_paise, sgst_paise, igst_paise,"
            " round_off_paise, grand_total_paise, created_by)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                number, fy, "draft",
                party["party_id"] or None,
                party["party_name"], party["party_place"],
                party["party_gstin"], pos,
                _today(), valid_until,
                json.dumps(stored, ensure_ascii=False),
                (body.notes or "").strip(),
                totals.taxable_paise, totals.cgst_paise, totals.sgst_paise,
                totals.igst_paise, totals.round_off_paise,
                totals.grand_total_paise, actor or "",
            ),
        )
        qid = cur.lastrowid
    return get(qid)


def list_quotes(status: str = "", q: str = "",
                limit: int = 80, offset: int = 0) -> dict:
    conn = db.get_conn()
    with db.tx() as c:
        rows = c.execute(
            "SELECT * FROM quotations ORDER BY id DESC"
        ).fetchall()
        for r in rows:
            _expire_if_needed(c, r)
    needle = (q or "").strip().lower()
    want = (status or "").strip().lower()
    out = []
    for r in conn.execute(
        "SELECT * FROM quotations ORDER BY id DESC"
    ).fetchall():
        if want and r["status"] != want:
            continue
        blob = f"{r['number']} {r['party_name']} {r['notes']}".lower()
        if needle and needle not in blob:
            continue
        out.append(_row_out(r))
    total = len(out)
    slice_ = out[offset: offset + max(1, min(limit, 200))]
    return {"quotations": slice_, "total": total}


def get(quote_id: int) -> dict:
    with db.tx() as c:
        row = c.execute(
            "SELECT * FROM quotations WHERE id = ?", (quote_id,)
        ).fetchone()
        if row is None:
            raise QuotationError("quotation nahi mili", 404)
        row = _expire_if_needed(c, row)
    return _row_out(row)


def transition(quote_id: int, new_status: str, actor: str = "") -> dict:
    new_status = (new_status or "").strip().lower()
    if new_status not in STATUSES:
        raise QuotationError(f"status '{new_status}' nahi")
    with db.tx() as c:
        row = c.execute(
            "SELECT * FROM quotations WHERE id = ?", (quote_id,)
        ).fetchone()
        if row is None:
            raise QuotationError("quotation nahi mili", 404)
        row = _expire_if_needed(c, row)
        cur = row["status"]
        if new_status == cur:
            return _row_out(row)
        if new_status not in TRANSITIONS.get(cur, set()):
            raise QuotationError(
                f"quotation {cur} se {new_status} nahi ho sakti")
        c.execute(
            "UPDATE quotations SET status = ?, created_by = CASE"
            " WHEN created_by = '' THEN ? ELSE created_by END,"
            " updated_ts = datetime('now','localtime') WHERE id = ?",
            (new_status, actor or "", quote_id),
        )
    return get(quote_id)


def mark_converted(c, quote_id: int, instrument_id: int, draft_id: int) -> None:
    """Called inside stamp tx. No stock of its own — instrument already wrote."""
    row = c.execute(
        "SELECT status FROM quotations WHERE id = ?", (quote_id,)
    ).fetchone()
    if row is None:
        return
    if row["status"] == "converted":
        return
    if row["status"] not in CONVERTIBLE and row["status"] != "draft":
        return
    c.execute(
        "UPDATE quotations SET status = 'converted',"
        " converted_instrument_id = ?, converted_draft_id = ?,"
        " updated_ts = datetime('now','localtime') WHERE id = ?",
        (instrument_id, draft_id, quote_id),
    )


def _sauda_from_quote(q: dict, pay_mode: str) -> Sauda:
    mode = pay_mode if pay_mode in ("cash", "udhaar", "bank") else "cash"
    party_id = q.get("party_id")
    party = PartyRef(
        raw=q.get("party_name") or "",
        id=party_id,
        name=q.get("party_name") or "(party?)",
        place=q.get("party_place") or "",
        gstin=q.get("party_gstin") or "",
        state_code=q.get("party_state_code") or shop_row.state_code(),
        status="resolved" if party_id else (
            "unresolved" if (q.get("party_name") or "").strip() else "unresolved"
        ),
    )
    if party.status == "unresolved" and (party.raw or "").strip():
        ref = matcher.match_party(party.raw)
        if ref.status == "resolved" and ref.id:
            party = ref
            party.raw = q.get("party_name") or party.name
    lines: list[SaudaLine] = []
    for ln in q.get("lines") or []:
        lines.append(SaudaLine(
            raw_name=ln.get("name") or "",
            qty=float(ln.get("qty") or 0),
            unit=ln.get("unit") or "pcs",
            rate=float(ln.get("rate") or 0),
            rate_source="spoken",
            gst_rate=float(ln["gst_rate"]) if ln.get("gst_rate") is not None else None,
            hsn=ln.get("hsn") or "",
            discount=float(ln.get("discount") or 0),
        ))
    notes = (q.get("notes") or "").strip()
    return Sauda(
        kind="sale",
        party=party,
        lines=lines,
        pay_mode=mode,  # type: ignore[arg-type]
        notes=notes,
        quotation_id=int(q["id"]),
        place_of_supply=q.get("party_state_code") or "",
    )


def convert(quote_id: int, haan: bool = False, pay_mode: str = "cash",
            actor: str = "") -> dict:
    """Build a sale draft from the quote. HAAN stamps it (stock/khata then)."""
    from app import stamping
    from app.models import EditBody, LineEdit

    q = get(quote_id)
    if q["status"] == "converted":
        raise QuotationError("ye quotation pehle se bill ban chuki hai")
    if q["status"] == "cancelled":
        raise QuotationError("cancelled quotation se bill nahi")
    if q["status"] == "expired":
        raise QuotationError("expired quotation se bill nahi")
    if q["status"] not in CONVERTIBLE:
        raise QuotationError(f"quotation {q['status']} se bill nahi")

    if q.get("converted_draft_id"):
        try:
            row = db.get_conn().execute(
                "SELECT id, status FROM drafts WHERE id = ?",
                (q["converted_draft_id"],),
            ).fetchone()
            if row and row["status"] == "stamped":
                raise QuotationError("ye quotation pehle se bill ban chuki hai")
            if row and row["status"] == "open":
                from app.stamping import _recompute
                draft = _recompute(db.get_conn().execute(
                    "SELECT * FROM drafts WHERE id = ?", (row["id"],)
                ).fetchone())
                stamped = None
                if haan:
                    stamped = stamping.stamp(row["id"], actor=actor)
                return {
                    "quotation": get(quote_id),
                    "draft": draft.model_dump(),
                    "stamped": (
                        stamped.model_dump() if stamped is not None
                        and hasattr(stamped, "model_dump") else stamped
                    ),
                }
        except QuotationError:
            raise
        except Exception:  # noqa: BLE001
            pass

    sauda = _sauda_from_quote(q, pay_mode)
    if sauda.party.status != "resolved" and (sauda.party.raw or "").strip():
        if haan:
            try:
                created = kitab.create_party(sauda.party.raw, sauda.party.place,
                                             sauda.party.gstin)
            except kitab.KitabError as e:
                raise QuotationError(str(e)) from e
            sauda.party.id = created["id"]
            sauda.party.name = created.get("name") or sauda.party.raw
            sauda.party.status = "resolved"
    spoken = f"quotation {q['number']}"
    draft = extract.draft_from_sauda(sauda, spoken)
    with db.tx() as c:
        c.execute(
            "UPDATE quotations SET converted_draft_id = ?,"
            " updated_ts = datetime('now','localtime') WHERE id = ?",
            (draft.draft_id, quote_id),
        )

    if draft.lines:
        edits = [
            LineEdit(index=i, make_item=True, name=ln.raw_name,
                     qty=ln.qty, rate=ln.rate, gst_rate=ln.sku.gst_rate,
                     hsn=ln.sku.hsn, unit=ln.sku.unit, discount=ln.discount)
            for i, ln in enumerate(draft.lines)
        ]
        try:
            draft = extract.edit_draft(draft.draft_id, EditBody(lines=edits))
        except DraftError:
            if haan:
                raise

    stamped = None
    if haan:
        stamped = stamping.stamp(draft.draft_id, actor=actor)
    return {
        "quotation": get(quote_id),
        "draft": draft.model_dump() if hasattr(draft, "model_dump") else draft,
        "stamped": (
            stamped.model_dump() if stamped is not None
            and hasattr(stamped, "model_dump") else stamped
        ),
    }
