"""Sanitized audit trail. Secrets kabhi nahi."""
from __future__ import annotations

import json

from app import db

_SECRET_KEYS = {"password", "pin", "secret", "otp", "token", "sek", "client_secret",
                "value", "irp_password", "irp_client_secret"}


def record(actor: str, action: str, entity: str = "", entity_id: str = "",
           meta: dict | None = None, correlation_id: str = "") -> None:
    clean = {}
    for k, v in (meta or {}).items():
        if str(k).lower() in _SECRET_KEYS:
            continue
        clean[k] = v
    blob = json.dumps(clean, ensure_ascii=False)[:800]
    with db.tx() as c:
        c.execute(
            "INSERT INTO audit_log (actor, action, entity, entity_id,"
            " correlation_id, meta_json) VALUES (?, ?, ?, ?, ?, ?)",
            (actor or "", action, entity, str(entity_id or ""),
             correlation_id or "", blob),
        )


def recent(limit: int = 50) -> list[dict]:
    rows = db.get_conn().execute(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]
