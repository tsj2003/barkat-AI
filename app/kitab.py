"""किताब — the catalog the owner grows without touching JSON.

A new party or SKU is created ONLY on explicit owner say-so (form or
"+ naya banao"). Exact-name dedupe keeps one naam = one ledger. Learned
aliases are the moat: seed INSERT-OR-IGNOREs, so it can never overwrite
what the owner taught us.
"""
from __future__ import annotations

import json

from app import db, matcher
from app.migrations import load_seed


class KitabError(Exception):
    pass


def _default_gst_rate() -> float:
    data = load_seed() or {}
    return float(data.get("default_gst_rate", 18))


def list_parties() -> list[dict]:
    rows = db.get_conn().execute(
        "SELECT id, name, place, khata_balance FROM parties ORDER BY name"
    ).fetchall()
    return [
        {"id": r["id"], "name": r["name"], "place": r["place"],
         "balance_paise": r["khata_balance"]}
        for r in rows
    ]


def list_skus() -> list[dict]:
    conn = db.get_conn()
    out = []
    for r in conn.execute(
        "SELECT id, name, unit, hsn, gst_rate, last_rate, qty"
        " FROM skus ORDER BY name"
    ):
        aliases = [
            a["alias_norm"] for a in conn.execute(
                "SELECT alias_norm FROM aliases WHERE kind = 'sku'"
                " AND entity_id = ? ORDER BY alias_norm",
                (r["id"],),
            )
        ]
        out.append({
            "id": r["id"], "name": r["name"], "unit": r["unit"],
            "hsn": r["hsn"], "gst_rate": float(r["gst_rate"]),
            "last_rate": float(r["last_rate"]) if r["last_rate"] is not None else None,
            "qty": float(r["qty"] or 0), "aliases": aliases,
        })
    return out


def _event(c, kind: str, payload: dict) -> None:
    c.execute(
        "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
        " VALUES (?, '', NULL, ?)",
        (kind, json.dumps(payload, ensure_ascii=False)),
    )


def create_party(name: str, place: str = "", gstin: str = "", conn=None) -> dict:
    """Same exact naam = same ledger (no duplicate). New id only when unknown."""
    name = (name or "").strip()
    if not name:
        raise KitabError("naam likho pehle")
    if conn is None:
        with db.tx() as c:
            return _create_party(c, name, place, gstin)
    return _create_party(conn, name, place, gstin)


def _create_party(c, name: str, place: str, gstin: str) -> dict:
    hit = c.execute(
        "SELECT entity_id FROM aliases WHERE kind = 'party' AND alias_norm = ?"
        " ORDER BY entity_id LIMIT 1",
        (matcher.norm(name),),
    ).fetchone()
    if hit is not None:
        prow = c.execute("SELECT name FROM parties WHERE id = ?",
                         (hit["entity_id"],)).fetchone()
        return {"created": False, "id": hit["entity_id"],
                "name": prow["name"] if prow else ""}
    pid = matcher.next_slug(c, name, "parties")
    pname = name.title()
    c.execute(
        "INSERT INTO parties (id, name, place, gstin) VALUES (?, ?, ?, ?)",
        (pid, pname, place.strip(), gstin.strip()),
    )
    matcher.learn_alias("party", pid, name, c)
    _event(c, "party_created", {"id": pid, "name": pname})
    return {"created": True, "id": pid, "name": pname}


def create_sku(name: str, unit: str = "pcs", hsn: str = "",
               gst_rate: float | None = None, aliases: list[str] | None = None,
               last_rate: float | None = None, conn=None) -> dict:
    name = (name or "").strip()
    if not name:
        raise KitabError("naam likho pehle")
    if conn is None:
        with db.tx() as c:
            return _create_sku(c, name, unit, hsn, gst_rate, aliases, last_rate)
    return _create_sku(conn, name, unit, hsn, gst_rate, aliases, last_rate)


def _create_sku(c, name: str, unit: str, hsn: str, gst_rate: float | None,
                aliases: list[str] | None, last_rate: float | None) -> dict:
    hit = c.execute(
        "SELECT entity_id FROM aliases WHERE kind = 'sku' AND alias_norm = ?"
        " ORDER BY entity_id LIMIT 1",
        (matcher.norm(name),),
    ).fetchone()
    if hit is not None:
        srow = c.execute("SELECT name FROM skus WHERE id = ?",
                         (hit["entity_id"],)).fetchone()
        return {"created": False, "id": hit["entity_id"],
                "name": srow["name"] if srow else ""}
    sid = matcher.next_slug(c, name, "skus")
    sname = name.title()
    c.execute(
        "INSERT INTO skus (id, name, unit, hsn, gst_rate, last_rate, qty)"
        " VALUES (?, ?, ?, ?, ?, ?, 0)",
        (sid, sname, unit.strip() or "pcs", hsn.strip(),
         float(gst_rate) if gst_rate is not None else _default_gst_rate(),
         last_rate),
    )
    for alias in [name, *(aliases or [])]:
        matcher.learn_alias("sku", sid, alias, c)
    _event(c, "sku_created", {"id": sid, "name": sname})
    return {"created": True, "id": sid, "name": sname}
