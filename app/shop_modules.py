"""Modules included with a plan: expenses, repeat bills, points, messages.

A repeat bill becomes a draft. It is not a sale until the shop says HAAN.
A customer message is a WhatsApp link. This does not mark it sent.
Loyalty points do not change a bill that is already stamped.
"""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import quote

from app import db, extract, gst, plans

_EXPENSE_MODES = ("cash", "upi", "bank")


class ModuleError(Exception):
    def __init__(self, detail: str, status: int = 403):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def _need(slug: str, feature: str) -> None:
    if not plans.allows(slug, feature):
        raise ModuleError("ye is plan mein shamil nahi")


def _day(raw: str) -> str:
    text = (raw or "").strip()[:10]
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        date.fromisoformat(text)
        return text
    return date.today().isoformat()


def list_expenses() -> list[dict]:
    rows = db.get_conn().execute(
        "SELECT id, spent_on, category, amount_paise, note, pay_mode, status"
        " FROM expenses WHERE status = 'open' ORDER BY spent_on DESC, id DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def add_expense(slug: str, spent_on: str, category: str, amount, note: str,
                pay_mode: str) -> dict:
    _need(slug, "expense")
    cat = (category or "").strip()
    if len(cat) < 2:
        raise ModuleError("kharcha ka naam likho", 400)
    try:
        paise = gst.to_paise(amount)
    except Exception as e:  # noqa: BLE001
        raise ModuleError("rashi sahi likho", 400) from e
    if paise <= 0:
        raise ModuleError("rashi zero se zyada honi chahiye", 400)
    mode = (pay_mode or "cash").strip().lower()
    if mode not in _EXPENSE_MODES:
        raise ModuleError("cash, upi, ya bank", 400)
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO expenses (spent_on, category, amount_paise, note, pay_mode)"
            " VALUES (?, ?, ?, ?, ?)",
            (_day(spent_on), cat[:80], paise, (note or "").strip()[:240], mode),
        )
        row_id = int(cur.lastrowid)
    return next(r for r in list_expenses() if r["id"] == row_id)


def void_expense(slug: str, expense_id: int) -> dict:
    _need(slug, "expense")
    with db.tx() as c:
        cur = c.execute(
            "UPDATE expenses SET status = 'void' WHERE id = ? AND status = 'open'",
            (expense_id,),
        )
        if cur.rowcount != 1:
            raise ModuleError("kharcha nahi mila", 404)
    return {"id": expense_id, "status": "void"}


def list_recurring() -> list[dict]:
    rows = db.get_conn().execute(
        "SELECT id, spoken, every_days, next_on, active, last_draft_id"
        " FROM recurring_bills ORDER BY id DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def add_recurring(slug: str, spoken: str, every_days: int, next_on: str) -> dict:
    _need(slug, "recurring")
    line = (spoken or "").strip()
    if len(line) < 8:
        raise ModuleError("bill ki line likho", 400)
    days = int(every_days or 30)
    if days < 1 or days > 365:
        raise ModuleError("1 se 365 din", 400)
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO recurring_bills (spoken, every_days, next_on)"
            " VALUES (?, ?, ?)",
            (line[:500], days, _day(next_on)),
        )
        row_id = int(cur.lastrowid)
    return next(r for r in list_recurring() if r["id"] == row_id)


def spawn_due(slug: str, today: str | None = None) -> dict:
    """Open a draft for each due repeat bill. Never stamps it."""
    _need(slug, "recurring")
    day = _day(today or "")
    due = db.get_conn().execute(
        "SELECT id, spoken, every_days FROM recurring_bills"
        " WHERE active = 1 AND next_on <= ? ORDER BY id",
        (day,),
    ).fetchall()
    made = []
    for row in due:
        draft = extract.hear(row["spoken"])
        nxt = date.fromisoformat(day) + timedelta(days=int(row["every_days"]))
        with db.tx() as c:
            c.execute(
                "UPDATE recurring_bills SET next_on = ?, last_draft_id = ?"
                " WHERE id = ?",
                (nxt.isoformat(), int(draft.draft_id), int(row["id"])),
            )
        made.append({"id": int(row["id"]), "draft_id": int(draft.draft_id)})
    return {"drafts": made}


def _sync_points() -> None:
    """1 point per ₹100 on a stamped sale that names a party. Idempotent."""
    rows = db.get_conn().execute(
        "SELECT number, party_id, grand_total_paise FROM instruments"
        " WHERE kind = 'sale' AND party_id IS NOT NULL AND party_id != ''"
    ).fetchall()
    with db.tx() as c:
        for row in rows:
            points = int(row["grand_total_paise"]) // 10000
            if points <= 0:
                continue
            c.execute(
                "INSERT OR IGNORE INTO loyalty_ledger"
                " (party_id, points, reason, bill_number)"
                " VALUES (?, ?, 'sale', ?)",
                (row["party_id"], points, row["number"]),
            )


def loyalty_balances(slug: str) -> list[dict]:
    _need(slug, "loyalty")
    _sync_points()
    rows = db.get_conn().execute(
        "SELECT p.id AS party_id, p.name AS name,"
        " COALESCE(SUM(l.points), 0) AS points"
        " FROM parties p"
        " LEFT JOIN loyalty_ledger l ON l.party_id = p.id"
        " GROUP BY p.id, p.name"
        " HAVING COALESCE(SUM(l.points), 0) != 0"
        " ORDER BY 3 DESC, p.name"
    ).fetchall()
    return [
        {"party_id": r["party_id"], "name": r["name"], "points": int(r["points"])}
        for r in rows
    ]


def redeem_points(slug: str, party_id: str, points: int) -> dict:
    _need(slug, "loyalty")
    _sync_points()
    pid = (party_id or "").strip()
    n = int(points or 0)
    if n <= 0:
        raise ModuleError("points zero se zyada", 400)
    row = db.get_conn().execute(
        "SELECT COALESCE(SUM(points), 0) AS points FROM loyalty_ledger WHERE party_id = ?",
        (pid,),
    ).fetchone()
    have = int(row["points"] if row else 0)
    if n > have:
        raise ModuleError("itne points nahi hain", 409)
    with db.tx() as c:
        c.execute(
            "INSERT INTO loyalty_ledger (party_id, points, reason, bill_number)"
            " VALUES (?, ?, 'redeem', '')",
            (pid, -n),
        )
    left = next((b for b in loyalty_balances(slug) if b["party_id"] == pid), None)
    return left or {"party_id": pid, "name": "", "points": have - n}


def list_messages() -> list[dict]:
    rows = db.get_conn().execute(
        "SELECT id, body, created_ts FROM shop_messages ORDER BY id DESC LIMIT 20"
    ).fetchall()
    return [dict(r) for r in rows]


def _wa_url(phone: str, body: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}?text={quote(body)}"


def add_message(slug: str, body: str) -> dict:
    """Save the words and the links. Delivery is the shop tapping WhatsApp."""
    _need(slug, "communication")
    text = (body or "").strip()
    if len(text) < 2:
        raise ModuleError("sandesh likho", 400)
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO shop_messages (body) VALUES (?)", (text[:500],),
        )
        mid = int(cur.lastrowid)
    ready = []
    for party in db.get_conn().execute(
        "SELECT name, phone FROM parties WHERE TRIM(phone) != '' ORDER BY name"
    ):
        ready.append({
            "name": party["name"],
            "phone": party["phone"],
            "url": _wa_url(party["phone"], text),
            "status": "ready",
        })
    return {"id": mid, "body": text, "status": "ready", "ready": ready}


def snapshot(slug: str) -> dict:
    """What this shop's plan includes, for the modules screen."""
    card = plans.of_slug(slug)
    feats = set(card["features"])
    return {
        "plan": card["plan"],
        "expense": "expense" in feats,
        "recurring": "recurring" in feats,
        "loyalty": "loyalty" in feats,
        "communication": "communication" in feats,
        "expenses": list_expenses() if "expense" in feats else [],
        "recurring_bills": list_recurring() if "recurring" in feats else [],
        "points": loyalty_balances(slug) if "loyalty" in feats else [],
        "messages": list_messages() if "communication" in feats else [],
    }
