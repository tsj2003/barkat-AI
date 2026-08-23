"""दुकान — shop identity is DATA, one row, id=1.

Junia is the seed, not the limit: any dukaan overwrites name/city/GSTIN/
prefix here and every stamp, PDF, and GST split follows. No second row,
no company wizard — one Bol, one sqlite, one dukaan.
"""
from __future__ import annotations

import json

from app import db


def current(conn=None):
    conn = conn or db.get_conn()
    return conn.execute("SELECT * FROM shop WHERE id = 1").fetchone()


def state_code(conn=None) -> str:
    row = current(conn)
    return (row["state_code"] or "07") if row else "07"


def update(legal_name: str, city: str = "", gstin: str = "", phone: str = "",
           state_code: str = "07", invoice_prefix: str = "JUNIA",
           fy_start_month: int = 4) -> dict:
    with db.tx() as c:
        c.execute(
            "UPDATE shop SET legal_name = ?, city = ?, gstin = ?, phone = ?,"
            " state_code = ?, invoice_prefix = ?, fy_start_month = ?"
            " WHERE id = 1",
            (legal_name.strip(), city.strip(), gstin.strip(), phone.strip(),
             (state_code or "07").strip(),
             (invoice_prefix or "JUNIA").strip().upper() or "JUNIA",
             int(fy_start_month)),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('shop_updated', 'shop', 1, ?)",
            (json.dumps({"legal_name": legal_name,
                         "invoice_prefix": invoice_prefix},
                        ensure_ascii=False),),
        )
    return dict(current())
