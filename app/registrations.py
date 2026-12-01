"""GST registrations — separate from the generic shop row."""
from __future__ import annotations

from app import db, gst


class GstinError(Exception):
    pass


def list_all() -> list[dict]:
    rows = db.get_conn().execute(
        "SELECT * FROM gst_registrations ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def upsert(gstin: str, legal_name: str = "", state_code: str = "",
           address: str = "", einvoice: bool = False, ewb: bool = False) -> dict:
    g = (gstin or "").strip().upper()
    if len(g) != 15 or not gst.gstin_state(g):
        raise GstinError("GSTIN 15 character ka sahi likho")
    st = (state_code or gst.gstin_state(g) or "").strip()
    with db.tx() as c:
        hit = c.execute(
            "SELECT id FROM gst_registrations WHERE gstin = ?", (g,)
        ).fetchone()
        if hit:
            c.execute(
                "UPDATE gst_registrations SET legal_name=?, state_code=?, address=?,"
                " einvoice_enabled=?, ewb_enabled=? WHERE id=?",
                (legal_name, st, address, 1 if einvoice else 0, 1 if ewb else 0,
                 hit["id"]),
            )
            rid = hit["id"]
        else:
            c.execute(
                "INSERT INTO gst_registrations (gstin, legal_name, state_code,"
                " address, einvoice_enabled, ewb_enabled) VALUES (?,?,?,?,?,?)",
                (g, legal_name, st, address, 1 if einvoice else 0, 1 if ewb else 0),
            )
            rid = int(c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"])
    row = db.get_conn().execute(
        "SELECT * FROM gst_registrations WHERE id = ?", (rid,)
    ).fetchone()
    return dict(row)
