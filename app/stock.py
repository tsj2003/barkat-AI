"""स्टॉक — production inventory. Ek engine, chaar trade.

track=qty      simple count (plywood sheets, loose maal) — moves ka sum.
track=batch    lots (batch + expiry): kirana ka lot, medical ka batch
               (Rule 65: batch + expiry register me hona hi chahiye).
track=serial   unique units (Haier LED ka S/N, phone ka IMEI) — ek shop me
               ek serial kabhi do baar nahi (DB UNIQUE, aur yahan bhi).

stock_moves APPEND-ONLY hai: kabhi UPDATE nahi, kabhi DELETE nahi. Galti
ka jawab reversing move hai, HAAN ke baad.

skus.qty = rebuild_qty(sku_id) — har move ke baad, usi tx me. Drift =
build broken. Ye file ka ek hi dharm hai.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation


class StockError(Exception):
    """Draft/stamp stage stock refusal — routes turn this into a 409."""


# ------------------------------------------------------------------ moves

def move(c, sku_id: str, qty: float, reason: str, *,
         batch_code: str = "", serial_code: str = "",
         instrument_id: int | None = None, note: str = "",
         utterance_id: int | None = None,
         godown_id: str | None = None,
         unit_cost_paise: int | None = None) -> None:
    """Ek move likho, qty turant rebuild karo. Append-only — yahi sab hai.

    unit_cost_paise is the purchase/opening cost of this inward, in integer
    paise. Sale bhav is a different column and must not be passed here.
    """
    if qty == 0:
        return
    gid = resolve_godown(c, godown_id)
    if unit_cost_paise is not None:
        unit_cost_paise = int(unit_cost_paise)
    c.execute(
        "INSERT INTO stock_moves (sku_id, qty, reason, batch_code,"
        " serial_code, instrument_id, note, utterance_id, godown_id,"
        " unit_cost_paise)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (sku_id, qty, reason, batch_code, serial_code,
         instrument_id, note, utterance_id, gid, unit_cost_paise),
    )
    rebuild_qty(c, sku_id)
    rebuild_bin(c, sku_id, gid)


def rebuild_qty(c, sku_id: str) -> float:
    """skus.qty := the truth, by track. Drift yahin mar jaata hai."""
    row = c.execute("SELECT track FROM skus WHERE id = ?", (sku_id,)).fetchone()
    if row is None:
        return 0.0
    track = row["track"] or "qty"
    if track == "batch":
        got = c.execute(
            "SELECT COALESCE(SUM(qty), 0) FROM stock_lots WHERE sku_id = ?",
            (sku_id,)).fetchone()[0]
    elif track == "serial":
        got = c.execute(
            "SELECT COUNT(*) FROM stock_serials"
            " WHERE sku_id = ? AND status = 'in'", (sku_id,)).fetchone()[0]
    else:
        got = c.execute(
            "SELECT COALESCE(SUM(qty), 0) FROM stock_moves WHERE sku_id = ?",
            (sku_id,)).fetchone()[0]
    got = float(got)
    c.execute("UPDATE skus SET qty = ? WHERE id = ?", (got, sku_id))
    return got


def qty_of(c, sku_id: str) -> float:
    row = c.execute("SELECT qty FROM skus WHERE id = ?", (sku_id,)).fetchone()
    return float(row["qty"] or 0) if row else 0.0


def is_qty_watched(c, sku_id: str) -> bool:
    """Kirana bina godown-ginn ke bill chapta hai. Jaise hi maal ANDAR aaya
    (purchase / stock_in / opening > 0), qty sach hai — uske baad kam stock
    silent nahi. Sirf sale se 'watched' nahi banta."""
    n = c.execute(
        "SELECT COUNT(*) FROM stock_moves WHERE sku_id = ?"
        " AND reason IN ('purchase', 'ocr', 'speak') AND qty > 0",
        (sku_id,),
    ).fetchone()[0]
    if n:
        return True
    opening = c.execute(
        "SELECT COALESCE(SUM(qty), 0) FROM stock_moves"
        " WHERE sku_id = ? AND reason = 'opening'",
        (sku_id,),
    ).fetchone()[0]
    return float(opening or 0) > 0


def track_of(c, sku_id: str) -> str:
    row = c.execute("SELECT track FROM skus WHERE id = ?", (sku_id,)).fetchone()
    return (row["track"] if row else "qty") or "qty"


# ---------------------------------------------------------------- godowns / bins

def default_godown_id(c) -> str:
    row = c.execute(
        "SELECT id FROM godowns WHERE is_default = 1 ORDER BY id LIMIT 1"
    ).fetchone()
    if row is not None:
        return row["id"]
    row = c.execute("SELECT id FROM godowns ORDER BY id LIMIT 1").fetchone()
    return row["id"] if row else "main"


def resolve_godown(c, godown_id: str | None = None) -> str:
    gid = (godown_id or "").strip() or default_godown_id(c)
    row = c.execute("SELECT id FROM godowns WHERE id = ?", (gid,)).fetchone()
    if row is None:
        raise StockError(f"godown nahi mili: {gid}")
    return row["id"]


def list_godowns(c) -> list[dict]:
    return [{
        "id": r["id"],
        "name": r["name"],
        "is_default": bool(r["is_default"]),
    } for r in c.execute(
        "SELECT id, name, is_default FROM godowns"
        " ORDER BY is_default DESC, name COLLATE NOCASE, id")]


def godown_name(c, godown_id: str) -> str:
    row = c.execute("SELECT name FROM godowns WHERE id = ?",
                    (godown_id,)).fetchone()
    return row["name"] if row else godown_id


def create_godown(c, name: str) -> dict:
    """Naya room. Default 'main' pehle se hai — ye extra godown hai."""
    name = (name or "").strip()
    if not name:
        raise StockError("godown ka naam likho")
    if len(name) > 80:
        name = name[:80]
    hit = c.execute(
        "SELECT id FROM godowns WHERE LOWER(name) = LOWER(?)", (name,)
    ).fetchone()
    if hit is not None:
        raise StockError("ye godown pehle se hai")
    from app import matcher
    gid = matcher.next_slug(c, name, "godowns")
    c.execute(
        "INSERT INTO godowns (id, name, is_default) VALUES (?, ?, 0)",
        (gid, name),
    )
    return {"id": gid, "name": name, "is_default": False}


def delete_godown(c, godown_id: str) -> dict:
    """Drop an empty extra room. The primary godown, and any room with maal, stay."""
    gid = (godown_id or "").strip()
    row = c.execute(
        "SELECT id, name, is_default FROM godowns WHERE id = ?", (gid,)
    ).fetchone()
    if row is None:
        raise StockError("godown nahi mili")
    if row["is_default"] or gid == default_godown_id(c):
        raise StockError("ye mukhya godown hai — hata nahi sakte")
    on_hand = c.execute(
        "SELECT COALESCE(SUM(qty), 0) FROM stock_moves WHERE godown_id = ?",
        (gid,),
    ).fetchone()[0]
    lots = c.execute(
        "SELECT COALESCE(SUM(qty), 0) FROM stock_lots WHERE godown_id = ?",
        (gid,),
    ).fetchone()[0]
    serials = c.execute(
        "SELECT COUNT(*) FROM stock_serials WHERE godown_id = ? AND status = 'in'",
        (gid,),
    ).fetchone()[0]
    if (
        abs(float(on_hand or 0)) > 1e-9
        or abs(float(lots or 0)) > 1e-9
        or int(serials or 0) > 0
    ):
        raise StockError("is godown me maal hai — pehle shift karo, phir hatao")
    c.execute("DELETE FROM stock_bins WHERE godown_id = ?", (gid,))
    c.execute("DELETE FROM godowns WHERE id = ?", (gid,))
    return {"id": gid, "name": row["name"]}


def rename_godown(c, godown_id: str, name: str) -> dict:
    """Rename a room. Stock stays on the id — the ledger is not rewritten."""
    gid = (godown_id or "").strip()
    row = c.execute(
        "SELECT id, name, is_default FROM godowns WHERE id = ?", (gid,)
    ).fetchone()
    if row is None:
        raise StockError("godown nahi mili")
    name = (name or "").strip()
    if not name:
        raise StockError("godown ka naam likho")
    if len(name) > 80:
        name = name[:80]
    hit = c.execute(
        "SELECT id FROM godowns WHERE LOWER(name) = LOWER(?) AND id != ?",
        (name, gid),
    ).fetchone()
    if hit is not None:
        raise StockError("ye godown pehle se hai")
    if name != row["name"]:
        c.execute("UPDATE godowns SET name = ? WHERE id = ?", (name, gid))
    return {"id": gid, "name": name, "is_default": bool(row["is_default"])}


def rebuild_bin(c, sku_id: str, godown_id: str) -> float:
    """stock_bins is a cache. Ledger / lots / serials are truth."""
    gid = resolve_godown(c, godown_id)
    track = track_of(c, sku_id)
    if track == "batch":
        got = c.execute(
            "SELECT COALESCE(SUM(qty), 0) FROM stock_lots"
            " WHERE sku_id = ? AND godown_id = ?",
            (sku_id, gid)).fetchone()[0]
    elif track == "serial":
        got = c.execute(
            "SELECT COUNT(*) FROM stock_serials"
            " WHERE sku_id = ? AND godown_id = ? AND status = 'in'",
            (sku_id, gid)).fetchone()[0]
    else:
        got = c.execute(
            "SELECT COALESCE(SUM(qty), 0) FROM stock_moves"
            " WHERE sku_id = ? AND godown_id = ?",
            (sku_id, gid)).fetchone()[0]
    got = float(got)
    c.execute(
        "INSERT INTO stock_bins (sku_id, godown_id, qty) VALUES (?, ?, ?)"
        " ON CONFLICT(sku_id, godown_id) DO UPDATE SET qty = excluded.qty",
        (sku_id, gid, got),
    )
    return got


def qty_at(c, sku_id: str, godown_id: str | None = None) -> float:
    gid = resolve_godown(c, godown_id)
    row = c.execute(
        "SELECT qty FROM stock_bins WHERE sku_id = ? AND godown_id = ?",
        (sku_id, gid)).fetchone()
    if row is not None:
        return float(row["qty"] or 0)
    return rebuild_bin(c, sku_id, gid)


def bins_of(c, sku_id: str) -> list[dict]:
    out = []
    for g in list_godowns(c):
        out.append({
            **g,
            "qty": qty_at(c, sku_id, g["id"]),
        })
    return out


def lookup_code(c, code: str) -> dict:
    """Barcode / SKU id → stock card. Camera/OCR is untrusted input."""
    raw = (code or "").strip()
    if not raw:
        raise KeyError("barcode")
    row = c.execute(
        "SELECT id FROM skus WHERE barcode = ? OR id = ?", (raw, raw)
    ).fetchone()
    if row is None:
        row = c.execute(
            "SELECT id FROM skus WHERE barcode = ? COLLATE NOCASE", (raw,)
        ).fetchone()
    if row is None:
        raise KeyError(raw)
    return sku_stock(c, row["id"])


# ------------------------------------------------------------------- lots

def upsert_lot(c, sku_id: str, batch_code: str, qty: float, *,
               mfg: str = "", expiry: str = "",
               godown_id: str | None = None) -> int:
    """Batch ka lot banao ya purane me jodo. Batch code jaisa bola/bhara
    waisa hi rehta hai — leading zero hamara izzat ka mauzu hai."""
    batch_code = (batch_code or "").strip()
    if not batch_code:
        raise StockError("batch/lot number khaali nahi chal sakta")
    gid = resolve_godown(c, godown_id)
    row = c.execute(
        "SELECT id, qty FROM stock_lots"
        " WHERE sku_id = ? AND godown_id = ? AND batch_code = ?",
        (sku_id, gid, batch_code)).fetchone()
    if row is not None:
        c.execute("UPDATE stock_lots SET qty = qty + ? WHERE id = ?",
                  (qty, row["id"]))
        if expiry:                          # naya print purana sach sudhaar sakta
            c.execute("UPDATE stock_lots SET expiry = ? WHERE id = ?",
                      (expiry, row["id"]))
        return row["id"]
    cur = c.execute(
        "INSERT INTO stock_lots (sku_id, godown_id, batch_code, mfg, expiry, qty)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (sku_id, gid, batch_code, mfg, expiry, qty),
    )
    return cur.lastrowid


def lot_qty(c, sku_id: str, batch_code: str,
            godown_id: str | None = None) -> float:
    if godown_id:
        gid = resolve_godown(c, godown_id)
        row = c.execute(
            "SELECT qty FROM stock_lots"
            " WHERE sku_id = ? AND godown_id = ? AND batch_code = ?",
            (sku_id, gid, batch_code)).fetchone()
        return float(row["qty"]) if row else 0.0
    row = c.execute(
        "SELECT COALESCE(SUM(qty), 0) AS qty FROM stock_lots"
        " WHERE sku_id = ? AND batch_code = ?",
        (sku_id, batch_code)).fetchone()
    return float(row["qty"] or 0)


def lots_of(c, sku_id: str, godown_id: str | None = None) -> list[dict]:
    if godown_id:
        gid = resolve_godown(c, godown_id)
        rows = c.execute(
            "SELECT id, godown_id, batch_code, mfg, expiry, qty FROM stock_lots"
            " WHERE sku_id = ? AND godown_id = ? AND qty > 0"
            " ORDER BY expiry, id", (sku_id, gid))
    else:
        rows = c.execute(
            "SELECT id, godown_id, batch_code, mfg, expiry, qty FROM stock_lots"
            " WHERE sku_id = ? AND qty > 0 ORDER BY expiry, id", (sku_id,))
    return [dict(r) for r in rows]


def consume_lot(c, sku_id: str, batch_code: str, qty: float,
                godown_id: str | None = None) -> None:
    gid = resolve_godown(c, godown_id)
    left = lot_qty(c, sku_id, batch_code, gid)
    if left < qty:
        raise StockError(
            f"batch {batch_code} me sirf {left:g} hai, {qty:g} nahi")
    c.execute("UPDATE stock_lots SET qty = qty - ? WHERE sku_id = ?"
              " AND godown_id = ? AND batch_code = ?",
              (qty, sku_id, gid, batch_code))


def expiry_passed(expiry: str, today: date | None = None) -> bool:
    """ISO expiry beet gayi? Unparseable ('parso mahine') = beet nahi maano —
    ASK ki zimmedari draft ke sawaalon par hai, is function par nahi."""
    try:
        return date.fromisoformat((expiry or "").strip()) <= (
            today or date.today())
    except ValueError:
        return False


def expiry_soon(expiry: str, today: date | None = None, days: int = 60) -> bool:
    """ISO expiry aane wali hai, lekin aaj tak beet nahi. Unparseable = nahi."""
    raw = (expiry or "").strip()
    if not raw or expiry_passed(raw, today):
        return False
    try:
        d = date.fromisoformat(raw)
    except ValueError:
        return False
    horizon = (today or date.today()) + timedelta(days=max(int(days), 0))
    return d <= horizon


# ---------------------------------------------------------------- serials

def serial_in(c, sku_id: str, serial_code: str) -> dict | None:
    code = (serial_code or "").strip()
    if not code:
        return None
    row = c.execute(
        "SELECT id, status, lot_id, godown_id FROM stock_serials"
        " WHERE sku_id = ? AND serial_code = ? COLLATE NOCASE",
        (sku_id, code)).fetchone()
    return dict(row) if row else None


def add_serials(c, sku_id: str, serials: list[str], *,
                lot_id: int | None = None,
                godown_id: str | None = None) -> list[str]:
    """Naye serial 'in' karo. Duplicate pehle se stock me = StockError
    (route 409 deta hai). Case-bhed nahi: sn111 == SN111."""
    gid = resolve_godown(c, godown_id)
    added: list[str] = []
    for code in serials:
        code = (code or "").strip()
        if not code:
            continue
        if serial_in(c, sku_id, code) is not None:
            raise StockError(f"ye serial pehle se stock me hai: {code}")
        c.execute(
            "INSERT INTO stock_serials (sku_id, serial_code, lot_id, status,"
            " godown_id) VALUES (?, ?, ?, 'in', ?)",
            (sku_id, code, lot_id, gid),
        )
        added.append(code)
    return added


def consume_serial(c, sku_id: str, serial_code: str) -> None:
    row = serial_in(c, sku_id, serial_code)
    if row is None:
        raise StockError(f"ye serial is dukaan ke stock me nahi: {serial_code}")
    if row["status"] != "in":
        raise StockError(f"ye serial pehle hi bik/beet chuka hai: {serial_code}")
    c.execute("UPDATE stock_serials SET status = 'sold' WHERE id = ?",
              (row["id"],))


def restore_serial(c, sku_id: str, serial_code: str,
                   godown_id: str | None = None) -> None:
    """Sales return: sold unit wapas 'in'. Naya serial ghadna mana."""
    row = serial_in(c, sku_id, serial_code)
    if row is None:
        raise StockError(f"ye serial is dukaan ke record me nahi: {serial_code}")
    if row["status"] == "in":
        raise StockError(f"ye serial pehle se stock me hai: {serial_code}")
    gid = resolve_godown(c, godown_id or row.get("godown_id"))
    c.execute(
        "UPDATE stock_serials SET status = 'in', godown_id = ? WHERE id = ?",
        (gid, row["id"]),
    )


def in_serials_named(c, serial_code: str) -> list[dict]:
    """Godown me 'in' serial — sku_id ke bina. Do SKU par same S/N = do hits."""
    code = (serial_code or "").strip()
    if not code:
        return []
    return [dict(r) for r in c.execute(
        "SELECT sku_id, serial_code, status FROM stock_serials"
        " WHERE serial_code = ? COLLATE NOCASE AND status = 'in'",
        (code,))]


def serials_of(c, sku_id: str, status: str = "in",
               godown_id: str | None = None) -> list[dict]:
    if godown_id:
        gid = resolve_godown(c, godown_id)
        rows = c.execute(
            "SELECT id, serial_code, status, lot_id, godown_id FROM stock_serials"
            " WHERE sku_id = ? AND status = ? AND godown_id = ? ORDER BY id",
            (sku_id, status, gid))
    else:
        rows = c.execute(
            "SELECT id, serial_code, status, lot_id, godown_id FROM stock_serials"
            " WHERE sku_id = ? AND status = ? ORDER BY id", (sku_id, status))
    return [dict(r) for r in rows]


def serials_in_count(c, sku_id: str) -> int:
    return c.execute(
        "SELECT COUNT(*) FROM stock_serials WHERE sku_id = ? AND status='in'",
        (sku_id,)).fetchone()[0]


# ------------------------------------------------------------------ count / value

def _purchase_unit_cost_paise(c, instrument_id, sku_id: str) -> int | None:
    """Valuation cost sirf kharid bill se. Sale bhav kabhi stock value nahi."""
    if not instrument_id:
        return None
    row = c.execute(
        "SELECT kind, lines_json FROM instruments WHERE id = ?",
        (instrument_id,),
    ).fetchone()
    if row is None:
        return None
    if (row["kind"] or "") not in ("purchase", "purchase_return"):
        return None
    try:
        lines = json.loads(row["lines_json"] or "[]")
    except (TypeError, json.JSONDecodeError):
        return None
    for ln in lines:
        sku = ln.get("sku") if isinstance(ln.get("sku"), dict) else {}
        sid = (sku or {}).get("id") or ln.get("sku_id")
        if sid != sku_id:
            continue
        qty = float(ln.get("qty") or 0)
        if qty == 0:
            continue
        taxable = ln.get("taxable_paise")
        if taxable is not None:
            return int(round(int(taxable) / qty))
        rate = ln.get("rate")
        if rate is not None:
            return int(round(float(rate) * 100))
    return None


def valuation_of(c, sku_id: str) -> dict:
    """Moving-average stock value from the ledger. Unknown inwards stay 0
    paise — last_rate (sale bhav) kabhi invent nahi."""
    qty = 0.0
    value = 0
    sourced = False
    for m in c.execute(
        "SELECT qty, instrument_id, reason, unit_cost_paise FROM stock_moves"
        " WHERE sku_id = ? ORDER BY id ASC",
        (sku_id,),
    ):
        if (m["reason"] or "") in ("transfer_in", "transfer_out"):
            continue
        q = float(m["qty"] or 0)
        if q == 0:
            continue
        cost = _purchase_unit_cost_paise(c, m["instrument_id"], sku_id)
        if cost is None and m["unit_cost_paise"] is not None:
            cost = int(m["unit_cost_paise"])
        if cost is not None:
            sourced = True
        if qty > 1e-9:
            avg = int(round(value / qty))
        else:
            avg = 0
        unit = cost if cost is not None else avg
        value += int(round(q * unit))
        qty += q
        if qty < 1e-9:
            qty = 0.0
            value = 0
    on_hand = qty_of(c, sku_id)
    avg_now = int(round(value / qty)) if sourced and qty > 1e-9 else 0
    live = int(round(on_hand * avg_now)) if sourced and on_hand > 1e-9 else 0
    return {
        "value_paise": live,
        "unit_cost_paise": avg_now,
        "sourced": sourced,
        "method": "moving_avg",
    }


def count_to(c, sku_id: str, counted: float, *, note: str,
             batch_code: str = "", serials: list[str] | None = None,
             godown_id: str | None = None) -> dict:
    """Stock reconciliation: ginn ke itna set. Append-only `adjust` move.
    Reason (note) zaroori — silent qty UPDATE mana hai."""
    note = (note or "").strip()
    if not note:
        raise StockError("adjust ka reason likho — silent qty nahi")
    if len(note) > 200:
        note = note[:200]
    try:
        counted = float(counted)
    except (TypeError, ValueError):
        raise StockError("counted qty number hona chahiye") from None
    if counted < 0:
        raise StockError("counted qty negative nahi chal sakta")
    row = c.execute("SELECT id FROM skus WHERE id = ?", (sku_id,)).fetchone()
    if row is None:
        raise KeyError(sku_id)
    gid = resolve_godown(c, godown_id)
    have = qty_at(c, sku_id, gid)
    delta = counted - have
    if abs(delta) < 1e-9:
        raise StockError("counted stock jaisa hi hai — koi move nahi")
    track = track_of(c, sku_id)
    serials = [s.strip() for s in (serials or []) if (s or "").strip()]
    batch = (batch_code or "").strip()
    if track == "serial":
        need = int(round(abs(delta)))
        if abs(abs(delta) - need) > 1e-6:
            raise StockError("serial maal tukde nahi — poori piece")
        if len(serials) != need:
            raise StockError(f"{need} piece ke {need} serial chahiye")
        if delta > 0:
            for code in add_serials(c, sku_id, serials, godown_id=gid):
                move(c, sku_id, 1, "adjust", serial_code=code, note=note,
                     godown_id=gid)
        else:
            for code in serials:
                consume_serial(c, sku_id, code)
                move(c, sku_id, -1, "adjust", serial_code=code, note=note,
                     godown_id=gid)
    elif track == "batch":
        if not batch:
            live = [lot for lot in lots_of(c, sku_id, gid)
                    if float(lot["qty"] or 0) > 0]
            if len(live) == 1:
                batch = live[0]["batch_code"]
            else:
                raise StockError("kaunsa batch? lot number bolo.")
        if delta > 0:
            upsert_lot(c, sku_id, batch, delta, godown_id=gid)
        else:
            consume_lot(c, sku_id, batch, -delta, godown_id=gid)
        move(c, sku_id, delta, "adjust", batch_code=batch, note=note,
             godown_id=gid)
    else:
        move(c, sku_id, delta, "adjust", note=note, godown_id=gid)
    return sku_stock(c, sku_id)


_QTY_TEXT = re.compile(r"^\d{1,4}(?:\.\d{1,3})?$")


def parse_qty(qty) -> float:
    """Shopkeeper-confirmed quantity. Rejects blanks and scientific notation."""
    if isinstance(qty, bool) or qty is None:
        raise StockError("qty number hona chahiye")
    text = str(qty).strip()
    if not _QTY_TEXT.fullmatch(text):
        raise StockError("qty number hona chahiye")
    try:
        dec = Decimal(text)
    except InvalidOperation as e:
        raise StockError("qty number hona chahiye") from e
    if dec <= 0 or dec > 9999:
        raise StockError("qty 0 se zyada honi chahiye")
    return float(dec)


def _clean_photo_name(name: str) -> str:
    text = re.sub(r"\s+", " ", (name or "").strip())[:60]
    if len(text) < 2 or not any(ch.isalpha() for ch in text):
        return ""
    return text


def _clean_code(value: str) -> str:
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if len(digits) not in (8, 12, 13):
        return ""
    return digits


def _clean_hsn(value: str) -> str:
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if len(digits) not in (4, 6, 8):
        return ""
    if len(digits) == 4 and 1900 <= int(digits) <= 2099:
        return ""
    return digits


def match_photo_line(c, name: str, barcode: str = "") -> dict:
    """Exact barcode, else exact alias. Two names = ambiguous, never a guess."""
    from app import matcher

    code = _clean_code(barcode)
    if code:
        row = c.execute(
            "SELECT id, name FROM skus WHERE barcode = ?", (code,)
        ).fetchone()
        if row is not None:
            return {
                "match_id": row["id"],
                "match_name": row["name"],
                "ambiguous": False,
            }
    ref = matcher.match_sku(name, c, exact_only=True)
    if ref.status == "resolved" and ref.id:
        return {"match_id": ref.id, "match_name": ref.name, "ambiguous": False}
    if ref.status == "ambiguous":
        return {"match_id": "", "match_name": "", "ambiguous": True}
    return {"match_id": "", "match_name": "", "ambiguous": False}


def receive(c, sku_id: str, qty, *, note: str,
            batch_code: str = "", serials: list[str] | None = None,
            expiry: str = "", godown_id: str | None = None) -> None:
    """Inward quantity. Append-only `ocr` move — a count does not replace stock."""
    note = (note or "").strip()
    if not note:
        raise StockError("stock in ka reason likho")
    if len(note) > 200:
        note = note[:200]
    row = c.execute(
        "SELECT id, track FROM skus WHERE id = ?", (sku_id,)
    ).fetchone()
    if row is None:
        raise KeyError(sku_id)
    amount = parse_qty(qty)
    gid = resolve_godown(c, godown_id)
    track = (row["track"] or "qty")
    serials = [s.strip() for s in (serials or []) if (s or "").strip()]
    batch = (batch_code or "").strip()
    if track == "serial":
        need = int(round(amount))
        if abs(amount - need) > 1e-6:
            raise StockError("serial maal tukde nahi — poori piece")
        if len(serials) != need:
            raise StockError(f"{need} piece ke {need} serial chahiye")
        for code in add_serials(c, sku_id, serials, godown_id=gid):
            move(c, sku_id, 1, "ocr", serial_code=code, note=note, godown_id=gid)
    elif track == "batch":
        if not batch:
            raise StockError("batch/lot number ke bina batch-maal andar nahi jaata")
        upsert_lot(c, sku_id, batch, amount, expiry=expiry, godown_id=gid)
        move(c, sku_id, amount, "ocr", batch_code=batch, note=note, godown_id=gid)
    else:
        move(c, sku_id, amount, "ocr", note=note, godown_id=gid)


def confirm_photo(c, lines: list[dict], *, kind: str = "product") -> list[dict]:
    """Confirmed draft → match or create SKU → receive. One transaction, caller's."""
    from app import kitab

    if not lines:
        raise StockError("koi line nahi")
    if len(lines) > 40:
        raise StockError("ek photo mein 40 line se zyada nahi")
    kind = "bill" if kind == "bill" else "product"
    added: list[dict] = []
    for raw in lines:
        if not isinstance(raw, dict):
            raise StockError("line theek nahi")
        name = _clean_photo_name(str(raw.get("name") or ""))
        if not name:
            raise StockError("naam likho")
        qty_text = str(raw.get("qty") or "").strip()
        parse_qty(qty_text)
        rate_paise = raw.get("rate_paise")
        if rate_paise is not None:
            if isinstance(rate_paise, bool) or not isinstance(rate_paise, int):
                raise StockError("rate paise mein hona chahiye")
            if rate_paise <= 0 or rate_paise > 10_000_000_00:
                raise StockError("rate theek nahi")
        hsn = _clean_hsn(str(raw.get("hsn") or ""))
        barcode = _clean_code(str(raw.get("barcode") or ""))
        unit = (str(raw.get("unit") or "pcs").strip() or "pcs")[:12]
        batch = str(raw.get("batch_code") or "").strip()[:24]
        serials: list[str] = []
        for bit in raw.get("serials") or []:
            token = str(bit or "").strip()
            if 4 <= len(token) <= 40 and token not in serials:
                serials.append(token)
        hit = match_photo_line(c, name, barcode)
        if hit["ambiguous"] and not hit["match_id"]:
            raise StockError(f"'{name}' do items se milta hai — naam theek karo")
        created = False
        if hit["match_id"]:
            sku_id = hit["match_id"]
        else:
            track = "serial" if serials else ("batch" if batch else "qty")
            sale = None
            if kind == "product" and isinstance(rate_paise, int):
                sale = float(Decimal(rate_paise) / Decimal(100))
            made = kitab.create_sku(
                name, unit=unit, hsn=hsn, barcode=barcode, track=track,
                last_rate=sale, conn=c,
            )
            sku_id = made["id"]
            created = bool(made.get("created"))
            if not created and hsn:
                have = c.execute(
                    "SELECT hsn FROM skus WHERE id = ?", (sku_id,)
                ).fetchone()
                if have is not None and not (have["hsn"] or "").strip():
                    kitab.set_sku_hsn(sku_id, hsn, c)
        if hit["match_id"] and hsn:
            have = c.execute(
                "SELECT hsn FROM skus WHERE id = ?", (sku_id,)
            ).fetchone()
            if have is not None and not (have["hsn"] or "").strip():
                kitab.set_sku_hsn(sku_id, hsn, c)
        note = "photo bill" if kind == "bill" else "photo pack"
        if isinstance(rate_paise, int):
            note = f"{note} rate_paise={rate_paise}"
        receive(
            c, sku_id, qty_text, note=note, batch_code=batch, serials=serials,
        )
        card = c.execute(
            "SELECT name, qty FROM skus WHERE id = ?", (sku_id,)
        ).fetchone()
        added.append({
            "sku_id": sku_id,
            "name": card["name"] if card else name,
            "qty": qty_text,
            "created": created,
            "rate_paise": rate_paise if isinstance(rate_paise, int) else None,
        })
    return added


def transfer(c, sku_id: str, qty: float, *,
             from_godown_id: str, to_godown_id: str, note: str,
             batch_code: str = "", serials: list[str] | None = None) -> dict:
    """Room-to-room Stock Entry. Do append-only moves, shop qty same."""
    note = (note or "").strip()
    if not note:
        raise StockError("transfer ka reason likho")
    if len(note) > 200:
        note = note[:200]
    try:
        qty = float(qty)
    except (TypeError, ValueError):
        raise StockError("qty number hona chahiye") from None
    if qty <= 0:
        raise StockError("transfer qty 0 se zyada honi chahiye")
    row = c.execute("SELECT id FROM skus WHERE id = ?", (sku_id,)).fetchone()
    if row is None:
        raise KeyError(sku_id)
    src = resolve_godown(c, from_godown_id)
    dst = resolve_godown(c, to_godown_id)
    if src == dst:
        raise StockError("usi godown me transfer nahi")
    have = qty_at(c, sku_id, src)
    if have + 1e-9 < qty:
        raise StockError(
            f"{godown_name(c, src)} me sirf {have:g} hai, {qty:g} nahi")
    track = track_of(c, sku_id)
    serials = [s.strip() for s in (serials or []) if (s or "").strip()]
    batch = (batch_code or "").strip()
    if track == "serial":
        need = int(round(qty))
        if abs(qty - need) > 1e-6:
            raise StockError("serial maal tukde nahi — poori piece")
        if len(serials) != need:
            raise StockError(f"{need} piece ke {need} serial chahiye")
        for code in serials:
            unit = serial_in(c, sku_id, code)
            if unit is None or unit["status"] != "in":
                raise StockError(f"ye serial is dukaan ke stock me nahi: {code}")
            here = (unit.get("godown_id") or default_godown_id(c))
            if here != src:
                raise StockError(
                    f"ye serial {godown_name(c, src)} me nahi: {code}")
            c.execute("UPDATE stock_serials SET godown_id = ? WHERE id = ?",
                      (dst, unit["id"]))
            move(c, sku_id, -1, "transfer_out", serial_code=code, note=note,
                 godown_id=src)
            move(c, sku_id, 1, "transfer_in", serial_code=code, note=note,
                 godown_id=dst)
    elif track == "batch":
        if not batch:
            live = [lot for lot in lots_of(c, sku_id, src)
                    if float(lot["qty"] or 0) > 0]
            if len(live) == 1:
                batch = live[0]["batch_code"]
            else:
                raise StockError("kaunsa batch? lot number bolo.")
        src_lot = c.execute(
            "SELECT mfg, expiry FROM stock_lots"
            " WHERE sku_id = ? AND godown_id = ? AND batch_code = ?",
            (sku_id, src, batch)).fetchone()
        consume_lot(c, sku_id, batch, qty, godown_id=src)
        upsert_lot(
            c, sku_id, batch, qty, godown_id=dst,
            mfg=(src_lot["mfg"] if src_lot else ""),
            expiry=(src_lot["expiry"] if src_lot else ""),
        )
        move(c, sku_id, -qty, "transfer_out", batch_code=batch, note=note,
             godown_id=src)
        move(c, sku_id, qty, "transfer_in", batch_code=batch, note=note,
             godown_id=dst)
    else:
        move(c, sku_id, -qty, "transfer_out", note=note, godown_id=src)
        move(c, sku_id, qty, "transfer_in", note=note, godown_id=dst)
    return sku_stock(c, sku_id)


def _lots_marked(c, sku_id: str, days: int = 60) -> list[dict]:
    out = []
    for lot in lots_of(c, sku_id):
        exp = lot.get("expiry") or ""
        out.append({
            **lot,
            "expired": expiry_passed(exp),
            "expiry_soon": expiry_soon(exp, days=days),
        })
    return out


def expiring_lots(c, days: int = 60) -> list[dict]:
    """Batch-track lots with ISO expiry in the window (or already beet)."""
    days = max(0, min(int(days), 365))
    rows = []
    for r in c.execute(
        "SELECT sl.sku_id, sk.name, sl.batch_code, sl.expiry, sl.qty, sk.unit,"
        " sl.godown_id"
        " FROM stock_lots sl JOIN skus sk ON sk.id = sl.sku_id"
        " WHERE sl.qty > 0 AND TRIM(sl.expiry) != ''"
        " ORDER BY sl.expiry, sk.name"
    ):
        exp = r["expiry"] or ""
        if expiry_passed(exp) or expiry_soon(exp, days=days):
            rows.append({
                "sku_id": r["sku_id"],
                "name": r["name"],
                "batch_code": r["batch_code"],
                "expiry": exp,
                "qty": float(r["qty"] or 0),
                "unit": r["unit"] or "",
                "godown_id": r["godown_id"],
                "expired": expiry_passed(exp),
                "expiry_soon": expiry_soon(exp, days=days),
            })
    return rows


def stock_cards(c) -> list[dict]:
    """Stock room list: Kitab SKUs + lots/serials + ledger valuation."""
    from app import kitab
    out = []
    for s in kitab.list_skus():
        sid = s["id"]
        lots = _lots_marked(c, sid)
        val = valuation_of(c, sid)
        out.append({
            **s,
            "lots": lots,
            "serials_in": serials_in_count(c, sid),
            "value_paise": val["value_paise"],
            "value_sourced": val["sourced"],
            "unit_cost_paise": val["unit_cost_paise"],
            "bins": bins_of(c, sid),
            "expiry_flags": sum(
                1 for lot in lots if lot["expired"] or lot["expiry_soon"]),
        })
    return out


# ------------------------------------------------------------------ views

def sku_stock(c, sku_id: str) -> dict:
    """Stock room ka ek SKU card: qty, track, lots/serials, aakhri moves."""
    row = c.execute(
        "SELECT id, name, unit, brand, model, track, qty, schedule,"
        " thickness_mm, length_ft, width_ft, barcode, reorder_qty, last_rate, hsn"
        " FROM skus WHERE id = ?",
        (sku_id,)).fetchone()
    if row is None:
        raise KeyError(sku_id)
    val = valuation_of(c, sku_id)
    moves = [dict(m) for m in c.execute(
        "SELECT ts, qty, reason, batch_code, serial_code, note,"
        " instrument_id, godown_id, unit_cost_paise"
        " FROM stock_moves WHERE sku_id = ? ORDER BY id DESC LIMIT 80",
        (sku_id,))]
    return {
        **dict(row),
        "qty": float(row["qty"] or 0),
        "reorder_qty": float(row["reorder_qty"] or 0),
        "last_rate": float(row["last_rate"]) if row["last_rate"] is not None else None,
        "lots": _lots_marked(c, sku_id),
        "serials_in": [s["serial_code"] for s in serials_of(c, sku_id)],
        "moves": moves,
        "bins": bins_of(c, sku_id),
        "godowns": list_godowns(c),
        "value_paise": val["value_paise"],
        "value_sourced": val["sourced"],
        "unit_cost_paise": val["unit_cost_paise"],
        "value_method": val["method"],
    }
