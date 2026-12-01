"""Explainable business state — deterministic facts from existing SQLite.

No new ledger. No LLM numbers. instruments / khata_lines / settlements /
stock_moves / stock_serials ARE the business memory; this module only
reads them and speaks Hinglish.

Slice 1 questions:
  "Ramesh ka paisa kaise hua?"
  "bag stock kaise?"
  "SN111 ka kya hua?"
  "aaj cash kyun itna?"
"""
from __future__ import annotations

import re
from datetime import date

from app import db, gst, khata, matcher, stamping, stock as stockmod

_EXPLAIN_HINTS = (
    "kaise", "kaisa", "kaisi", "kyun", "kyu", "kyon", "kahan", "kaha",
    "kya hua", "kya hua?", "batao", "samjhao", "explain", "kaise bana",
    "kaise hua", "kaise aaya", "trail", "history", "itikhas",
)
_CASH_HINTS = ("cash", "dibiya", "drawer", "nakad", "nagd", "bank")
_STOCK_HINTS = ("stock", "godown", "qty", "matra", "kitna stock", "maal")
_QUERY_PHRASES = (
    "kitna lena", "kitna dena", "kitna udhaar", "khata kitna",
    "paisa kahan", "paisa kaise", "hisaab", "stock kam", "kam stock",
    "kam hai", "low stock", "kitna stock", "aaj kitna", "aaj sale",
    "aaj cash", "aaj kitna sale", "ka balance", "kitna bika",
)
_SERIAL_RE = re.compile(
    r"^[a-z][a-z0-9-]*\d[a-z0-9-]*$|^[a-z0-9-]*\d[a-z0-9-]*[a-z-][a-z0-9-]*$",
    re.IGNORECASE,
)
_STOP = {
    "ka", "ki", "ke", "ko", "ne", "se", "kaun", "kitna", "kitni", "udhaar",
    "lena", "dena", "hisaab", "balance", "outstanding", "batao", "bata",
    "dikhao", "dikha", "pura", "hai", "the", "of", "party", "ji", "paisa",
    "paise", "rupees", "rs", "stock", "godown", "qty", "maal", "item",
    "serial", "sn", "s/n", "imei", "cash", "dibiya", "aaj", "kyun", "kyu",
    "kaise", "kaisa", "kahan", "kya", "hua", "bana", "aaya", "me", "mein",
    "wala", "wali", "number", "bill", "explain", "samjhao", "trail",
}


def _looks_serial(tok: str) -> bool:
    t = (tok or "").strip()
    if len(t) < 4 or t.isdigit():
        return False
    if re.fullmatch(r"\d{1,3}(mm|cm|ft|ltr|kg)?", t, re.I) or re.fullmatch(
            r"\d+x\d+", t):
        return False
    return bool(_SERIAL_RE.match(t))


def _needle(text: str) -> str:
    q = (text or "").strip().lower()
    for h in _EXPLAIN_HINTS:
        q = q.replace(h, " ")
    toks = [t for t in re.findall(r"[\w/-]+", q, re.UNICODE)
            if t not in _STOP and not (t.isdigit() and len(t) < 3)]
    return " ".join(toks).strip()


def _wants_explain(text: str) -> bool:
    q = (text or "").strip().lower()
    if any(h in q for h in _EXPLAIN_HINTS):
        return True
    # bare serial ask: "SN111?" / "SN111 ka kya"
    toks = re.findall(r"[\w/-]+", q, re.UNICODE)
    return any(_looks_serial(t) for t in toks) and len(toks) <= 4


# ------------------------------------------------------------------ party


def party_balance(party_id: str) -> dict:
    """Balance = opening + khata_lines. Evidence from instruments + settlements."""
    conn = db.get_conn()
    led = khata.ledger(party_id)
    facts: list[dict] = []
    running = 0
    open_p = 0
    prow = conn.execute(
        "SELECT opening_paise FROM parties WHERE id = ?", (party_id,)
    ).fetchone()
    if prow:
        open_p = int(prow["opening_paise"] or 0)
    if open_p:
        running = open_p
        facts.append({
            "kind": "opening", "number": "OPENING", "dated": "",
            "entry": "debit" if open_p > 0 else "credit",
            "amount_paise": abs(open_p), "balance_after_paise": running,
            "text": f"OPENING · {gst.format_rs(open_p)}",
        })

    rows = conn.execute(
        "SELECT k.entry_type, k.amount_paise, k.balance_after_paise,"
        " i.number, i.dated, i.kind, i.pay_mode, i.grand_total_paise,"
        " i.paid_paise,"
        " COALESCE((SELECT SUM(s.amount_paise) FROM settlements s"
        "           WHERE s.sale_instrument_id = i.id"
        "             AND s.receipt_id != i.id), 0) AS settled_later"
        " FROM khata_lines k JOIN instruments i ON i.id = k.instrument_id"
        " WHERE k.party_id = ? ORDER BY k.id ASC",
        (party_id,),
    ).fetchall()
    for r in rows:
        verb = {
            "sale": "udhaar sale",
            "return": "sales return",
            "receipt": "receipt (mila)",
            "payment": "payment (diya)",
            "purchase": "purchase (dena)",
            "purchase_return": "purchase return",
        }.get(r["kind"], r["kind"])
        note = f"{r['number']} · {verb} {gst.format_rs(r['amount_paise'])}"
        if r["kind"] == "sale" and r["pay_mode"] == "udhaar" and r["paid_paise"]:
            note += f" (abhi mila {gst.format_rs(r['paid_paise'])})"
        if r["kind"] == "receipt" and r["settled_later"]:
            note += f" · settled {gst.format_rs(r['settled_later'])}"
        facts.append({
            "kind": r["kind"], "number": r["number"], "dated": r["dated"],
            "entry": r["entry_type"], "amount_paise": r["amount_paise"],
            "balance_after_paise": r["balance_after_paise"],
            "text": note,
        })
        running = r["balance_after_paise"]

    bal = led.balance_paise
    if bal > 0:
        headline = f"{led.name}: unse lena {gst.format_rs(bal)}"
    elif bal < 0:
        headline = f"{led.name}: unko dena {gst.format_rs(-bal)}"
    else:
        headline = f"{led.name}: hisaab saaf ({gst.format_rs(0)})"
    if led.outstanding_udhaar_paise and led.outstanding_udhaar_paise != abs(bal):
        headline += f" · open udhaar {gst.format_rs(led.outstanding_udhaar_paise)}"
    aging = " · ".join(
        f"{k} {gst.format_rs(v)}" for k, v in (led.aging or {}).items() if v)
    parts = [headline]
    if aging:
        parts.append(f"aging: {aging}")
    if facts:
        parts.append(f"{len(facts)} lines — neeche evidence")
    else:
        parts.append("abhi koi khata line nahi")
    parts.append("(kitab se — cloud nahi)")
    return {
        "answer": " · ".join(parts),
        "source": "explain",
        "kind": "party",
        "party_id": led.party_id,
        "name": led.name,
        "balance_paise": bal,
        "outstanding_udhaar_paise": led.outstanding_udhaar_paise,
        "facts": facts,
    }


# ------------------------------------------------------------------ stock


def stock_qty(sku_id: str) -> dict:
    conn = db.get_conn()
    card = stockmod.sku_stock(conn, sku_id)
    moves = [dict(m) for m in conn.execute(
        "SELECT ts, qty, reason, batch_code, serial_code, note, instrument_id"
        " FROM stock_moves WHERE sku_id = ? ORDER BY id ASC",
        (sku_id,),
    )]
    facts = []
    running = 0.0
    for m in moves:
        running += float(m["qty"] or 0)
        bits = [f"{m['qty']:+g}", m["reason"] or ""]
        if m.get("batch_code"):
            bits.append(f"batch {m['batch_code']}")
        if m.get("serial_code"):
            bits.append(f"SN {m['serial_code']}")
        if m.get("instrument_id"):
            num = conn.execute(
                "SELECT number FROM instruments WHERE id = ?",
                (m["instrument_id"],),
            ).fetchone()
            if num:
                bits.append(num["number"])
        facts.append({
            "ts": m["ts"], "qty": m["qty"], "reason": m["reason"],
            "batch_code": m.get("batch_code") or "",
            "serial_code": m.get("serial_code") or "",
            "running": running,
            "text": " · ".join(b for b in bits if b),
        })
    qty = float(card.get("qty") or 0)
    unit = card.get("unit") or "pcs"
    name = card.get("name") or sku_id
    headline = f"{name}: stock {qty:g} {unit}"
    if abs(running - qty) > 1e-6:
        headline += f" (moves sum {running:g} — drift?)"
    return {
        "answer": f"{headline} · {len(facts)} moves (kitab se — cloud nahi)",
        "source": "explain",
        "kind": "stock",
        "sku_id": sku_id,
        "name": name,
        "qty": qty,
        "facts": facts,
    }


# ------------------------------------------------------------------ serial


def serial_trail(serial_code: str) -> dict:
    conn = db.get_conn()
    code = (serial_code or "").strip()
    rows = [dict(r) for r in conn.execute(
        "SELECT ss.sku_id, ss.serial_code, ss.status, sk.name AS sku_name"
        " FROM stock_serials ss JOIN skus sk ON sk.id = ss.sku_id"
        " WHERE ss.serial_code = ? COLLATE NOCASE",
        (code,),
    )]
    if not rows:
        return {
            "answer": f"'{code}' is dukaan ke serial record me nahi.",
            "source": "explain", "kind": "serial", "facts": [],
        }
    facts = []
    for r in rows:
        moves = conn.execute(
            "SELECT m.ts, m.qty, m.reason, m.instrument_id, i.number, i.kind,"
            " i.party_id, p.name AS party_name"
            " FROM stock_moves m"
            " LEFT JOIN instruments i ON i.id = m.instrument_id"
            " LEFT JOIN parties p ON p.id = i.party_id"
            " WHERE m.sku_id = ? AND m.serial_code = ? COLLATE NOCASE"
            " ORDER BY m.id ASC",
            (r["sku_id"], code),
        ).fetchall()
        for m in moves:
            who = m["party_name"] or ""
            bill = m["number"] or ""
            bits = [m["ts"] or "", f"{m['qty']:+g}", m["reason"] or "",
                    r["sku_name"], bill, who]
            facts.append({
                "ts": m["ts"], "qty": m["qty"], "reason": m["reason"],
                "sku_id": r["sku_id"], "sku_name": r["sku_name"],
                "status": r["status"], "number": bill, "party": who,
                "text": " · ".join(b for b in bits if b),
            })
        if not moves:
            facts.append({
                "sku_id": r["sku_id"], "sku_name": r["sku_name"],
                "status": r["status"],
                "text": f"{r['sku_name']} · status={r['status']} · koi move nahi",
            })
    status = rows[0]["status"]
    name = rows[0]["sku_name"]
    return {
        "answer": (
            f"SN {rows[0]['serial_code']}: {name} · abhi '{status}' · "
            f"{len(facts)} events (kitab se — cloud nahi)"
        ),
        "source": "explain",
        "kind": "serial",
        "serial": rows[0]["serial_code"],
        "status": status,
        "facts": facts,
    }


# ------------------------------------------------------------------ cash


def cash_today(day: str | None = None) -> dict:
    d = day or date.today().isoformat()
    conn = db.get_conn()
    buckets, count = stamping.day_buckets(conn, d)
    rows = conn.execute(
        "SELECT i.number, i.kind, i.pay_mode, i.grand_total_paise,"
        " i.paid_paise, i.paid_mode, p.name AS party_name"
        " FROM instruments i LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.dated = ? ORDER BY i.id ASC",
        (d,),
    ).fetchall()
    facts = []
    for r in rows:
        who = r["party_name"] or "(walk-in)"
        facts.append({
            "number": r["number"], "kind": r["kind"], "pay_mode": r["pay_mode"],
            "amount_paise": r["grand_total_paise"],
            "paid_paise": r["paid_paise"] or 0,
            "text": (
                f"{r['number']} · {r['kind']} · {r['pay_mode']} · "
                f"{who} · {gst.format_rs(r['grand_total_paise'])}"
            ),
        })
    return {
        "answer": (
            f"aaj ({d}): cash {gst.format_rs(buckets['cash'])} · "
            f"bank {gst.format_rs(buckets['bank'])} · "
            f"udhaar {gst.format_rs(buckets['udhaar'])} · "
            f"{count} bills (kitab se — cloud nahi)"
        ),
        "source": "explain",
        "kind": "cash",
        "date": d,
        "cash_paise": buckets["cash"],
        "bank_paise": buckets["bank"],
        "udhaar_paise": buckets["udhaar"],
        "facts": facts,
    }


def looks_like_query(text: str) -> bool:
    """Munim sawaal, not a sale draft. Used by /voice to skip HAAN."""
    q = (text or "").strip().lower()
    if not q:
        return False
    if any(h in q for h in _EXPLAIN_HINTS):
        return True
    if any(h in q for h in _QUERY_PHRASES):
        return True
    toks = re.findall(r"[\w/-]+", q, re.UNICODE)
    serials = [t for t in toks if _looks_serial(t)]
    return len(serials) == 1 and len(toks) <= 4


def low_stock_now() -> dict:
    """Kam stock list from the same SKU qty the dashboard uses."""
    from app.dashboard_service import _low_stock
    rows = _low_stock(db.get_conn(), limit=8)
    if not rows:
        return {
            "answer": "abhi koi kam stock nahi (kitab se — cloud nahi)",
            "source": "explain", "kind": "stock", "facts": [],
        }
    facts = []
    bits = []
    for r in rows:
        qty = r.get("current_quantity") or 0
        unit = r.get("unit") or ""
        name = r.get("name") or r.get("product_id") or ""
        bits.append(f"{name} {qty:g}{(' ' + unit) if unit else ''}")
        facts.append({
            "name": name, "qty": qty, "unit": unit,
            "text": f"{name}: {qty:g} {unit}".strip(),
        })
    return {
        "answer": "kam stock: " + " · ".join(bits) + " (kitab se — cloud nahi)",
        "source": "explain",
        "kind": "stock",
        "facts": facts,
    }


def try_explain(text: str) -> dict | None:
    """Hinglish sawaal → structured explain. None = ye explain nahi."""
    q = (text or "").strip()
    if not q:
        return None
    ql = q.lower()
    if not looks_like_query(ql) and not _wants_explain(ql):
        toks = re.findall(r"[\w/-]+", ql, re.UNICODE)
        serials = [t for t in toks if _looks_serial(t)]
        if len(serials) == 1 and len(toks) <= 3:
            return serial_trail(serials[0])
        return None

    toks = re.findall(r"[\w/-]+", ql, re.UNICODE)
    for t in toks:
        if _looks_serial(t):
            return serial_trail(t)

    if any(h in ql for h in _CASH_HINTS) and (
            any(h in ql for h in _EXPLAIN_HINTS) or "aaj" in ql
            or "kitna" in ql):
        return cash_today()
    if "aaj kitna" in ql or ("aaj" in ql and "kitna" in ql):
        return cash_today()

    needle = _needle(q)
    # stock before party: "bag stock kaise"
    if any(h in ql for h in _STOCK_HINTS) or "stock" in ql:
        sku_needle = needle or " ".join(
            t for t in toks if t not in _STOCK_HINTS and t not in _STOP)
        if sku_needle:
            ref = matcher.match_sku(sku_needle)
            if ref.status == "ambiguous":
                names = " / ".join(c.name for c in ref.candidates)
                return {"answer": f"kaunsa '{sku_needle}'? — {names}",
                        "source": "explain", "kind": "stock", "facts": []}
            if ref.status == "resolved" and ref.id:
                return stock_qty(ref.id)
            if any(h in ql for h in ("kam", "low", "kitna")):
                return low_stock_now()
            return {"answer": f"'{sku_needle}' list me nahi — pehle Kitab me banao.",
                    "source": "explain", "kind": "stock", "facts": []}
        return low_stock_now()

    if needle:
        pref = matcher.match_party(needle)
        if pref.status == "ambiguous":
            names = " / ".join(c.name for c in pref.candidates)
            return {"answer": f"kaunsa '{needle}'? — {names}",
                    "source": "explain", "kind": "party", "facts": []}
        if pref.status == "resolved" and pref.id:
            return party_balance(pref.id)
        # maybe it's a sku without the word stock
        sref = matcher.match_sku(needle)
        if sref.status == "resolved" and sref.id and any(
                h in ql for h in ("kaise", "stock", "qty", "kitna")):
            return stock_qty(sref.id)
        if any(h in ql for h in ("paisa", "udhaar", "lena", "dena", "khata",
                                 "hisaab", "balance")):
            return {"answer": f"'{needle}' khata me nahi. Kitab me party banao.",
                    "source": "explain", "kind": "party", "facts": []}

    if any(h in ql for h in _CASH_HINTS):
        return cash_today()

    return None
