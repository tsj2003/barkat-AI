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
        "SELECT id, name, place, gstin, state_code, phone, salutation,"
        " khata_balance, opening_paise FROM parties"
        " ORDER BY name"
    ).fetchall()
    return [
        {"id": r["id"], "name": r["name"], "place": r["place"],
         "gstin": r["gstin"] or "",
         "state_code": r["state_code"] or "",
         "phone": r["phone"] or "",
         "salutation": r["salutation"] or "",
         "balance_paise": r["khata_balance"],
         "opening_paise": r["opening_paise"] or 0}
        for r in rows
    ]


def list_skus() -> list[dict]:
    conn = db.get_conn()
    out = []
    for r in conn.execute(
        "SELECT id, name, unit, hsn, gst_rate, last_rate, qty,"
        " brand, model, track, schedule, thickness_mm, length_ft, width_ft,"
        " barcode, reorder_qty"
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
            "brand": r["brand"], "model": r["model"],
            "track": r["track"] or "qty", "schedule": r["schedule"],
            "thickness_mm": r["thickness_mm"], "length_ft": r["length_ft"],
            "width_ft": r["width_ft"],
            "barcode": r["barcode"] or "",
            "reorder_qty": float(r["reorder_qty"] or 0),
        })
    return out


def suggest_catalog(q: str = "", sku_id: str = "", limit: int = 8) -> dict:
    """Typeahead — Tally item lookup + brand rack (shop data only).

    q: naam / brand / model / alias / barcode / serial prefix.
    sku_id: diya ho to sirf USI SKU ke in-stock serials (S/N dropdown).
    Serial kabhi invent nahi — sirf jo godown me 'in' hain.

    Extra keys (additive):
      brands[] — sam → Samsung when dukaan me hai
      rack     — led → brand shelf for that category
    """
    from app import rack as rack_mod

    q = (q or "").strip()
    sku_id = (sku_id or "").strip()
    limit = max(1, min(int(limit or 8), 20))
    conn = db.get_conn()
    needle = q.lower()

    if sku_id:
        like = f"%{needle}%" if needle else "%"
        serials = [
            {"code": r["serial_code"], "sku_id": sku_id,
             "sku_name": "", "model": "", "brand": "", "why": "serial"}
            for r in conn.execute(
                "SELECT serial_code FROM stock_serials"
                " WHERE sku_id = ? AND status = 'in'"
                " AND LOWER(serial_code) LIKE ?"
                " ORDER BY serial_code LIMIT ?",
                (sku_id, like, limit),
            )
        ]
        row = conn.execute(
            "SELECT name, model, brand FROM skus WHERE id = ?", (sku_id,)
        ).fetchone()
        if row:
            for s in serials:
                s["sku_name"] = row["name"]
                s["model"] = row["model"] or ""
                s["brand"] = row["brand"] or ""
        return {"items": [], "serials": serials, "brands": [], "rack": None}

    if len(needle) < 1:
        return {"items": [], "serials": [], "brands": [], "rack": None}

    scored: dict[str, int] = {}

    def bump(sid: str, pts: int) -> None:
        scored[sid] = max(scored.get(sid, 0), pts)

    like = f"%{needle}%"
    brand_hits = rack_mod.match_brands(q, conn, limit=limit)
    brand_keys = {b["key"] for b in brand_hits}

    for r in conn.execute(
        "SELECT id, name, brand, model, barcode FROM skus"
    ):
        sid = r["id"]
        name = (r["name"] or "").lower()
        brand = (r["brand"] or "").lower()
        model = (r["model"] or "").lower()
        bar = (r["barcode"] or "").lower()
        bkey = rack_mod.brand_key(r["brand"] or "")
        if name == needle or brand == needle or model == needle:
            bump(sid, 100)
        elif name.startswith(needle) or model.startswith(needle):
            bump(sid, 90)
        elif brand.startswith(needle) or bkey in brand_keys:
            bump(sid, 88 if bkey in brand_keys else 80)
        elif needle in name or needle in model or needle in brand:
            bump(sid, 70)
        elif bar and (bar == needle or needle in bar):
            bump(sid, 85)

    for r in conn.execute(
        "SELECT entity_id, alias_norm FROM aliases WHERE kind = 'sku'"
        " AND alias_norm LIKE ?",
        (like,),
    ):
        a = r["alias_norm"]
        bump(r["entity_id"], 95 if a == needle else (88 if a.startswith(needle) else 60))

    # stem expand: sam → also score Samsung SKUs hard
    brand_idx = rack_mod.shop_brand_index(conn)
    for b in brand_hits:
        for sid in brand_idx.get(b["key"], {}).get("sku_ids", []):
            bump(sid, max(scored.get(sid, 0), 85 + min(b["score"] // 20, 10)))

    ranked = sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    items = []
    for sid, pts in ranked:
        row = conn.execute(
            "SELECT id, name, unit, brand, model, track, qty, last_rate, barcode"
            " FROM skus WHERE id = ?", (sid,),
        ).fetchone()
        if row is None:
            continue
        why = "naam"
        if (row["model"] or "").lower().startswith(needle):
            why = "model"
        elif (row["brand"] or "").lower().startswith(needle):
            why = "brand"
        elif rack_mod.brand_key(row["brand"] or "") in brand_keys:
            why = "brand"
        items.append({
            "id": row["id"], "name": row["name"], "unit": row["unit"],
            "brand": row["brand"] or "", "model": row["model"] or "",
            "track": row["track"] or "qty",
            "qty": float(row["qty"] or 0),
            "last_rate": (float(row["last_rate"])
                          if row["last_rate"] is not None else None),
            "barcode": row["barcode"] or "",
            "why": why, "score": pts,
        })

    serials = []
    if len(needle) >= 2:
        for r in conn.execute(
            "SELECT ss.serial_code, ss.sku_id, sk.name, sk.model, sk.brand"
            " FROM stock_serials ss JOIN skus sk ON sk.id = ss.sku_id"
            " WHERE ss.status = 'in' AND LOWER(ss.serial_code) LIKE ?"
            " ORDER BY ss.serial_code LIMIT ?",
            (like, limit),
        ):
            serials.append({
                "code": r["serial_code"], "sku_id": r["sku_id"],
                "sku_name": r["name"], "model": r["model"] or "",
                "brand": r["brand"] or "", "why": "serial",
            })

    cat = rack_mod.category_rack(q, conn, limit=limit)
    # Prefer pure brand hits when needle looks like a brand stem
    brands = brand_hits
    if cat and cat.get("brands") and not brand_hits:
        brands = cat["brands"]
    elif cat and cat.get("brands") and brand_hits:
        # merge unique by key, brand_hits first
        seen = {b["key"] for b in brand_hits}
        for b in cat["brands"]:
            if b["key"] not in seen:
                brands.append(b)
                seen.add(b["key"])

    rack = None
    if brand_hits and not (cat and cat.get("sku_count", 0) > len(brand_hits)):
        rack = {
            "kind": "brand",
            "token": matcher.norm(q),
            "brands": brand_hits,
            "sku_count": sum(b["count"] for b in brand_hits),
        }
    elif cat:
        rack = cat

    # RAG multi-path boost (barcode / HSN / model / fuzzy / serial …)
    try:
        from app import rag as rag_mod
        boost = rag_mod.suggest_boost(q, limit=limit)
        seen_ids = {x["id"] for x in items}
        for it in boost.get("items") or []:
            if it["id"] not in seen_ids:
                # fill from DB for full suggest shape
                row = conn.execute(
                    "SELECT id, name, unit, brand, model, track, qty,"
                    " last_rate, barcode FROM skus WHERE id = ?",
                    (it["id"],),
                ).fetchone()
                if row:
                    items.append({
                        "id": row["id"], "name": row["name"],
                        "unit": row["unit"],
                        "brand": row["brand"] or "",
                        "model": row["model"] or "",
                        "track": row["track"] or "qty",
                        "qty": float(row["qty"] or 0),
                        "last_rate": (
                            float(row["last_rate"])
                            if row["last_rate"] is not None else None
                        ),
                        "barcode": row["barcode"] or "",
                        "why": it.get("why") or "rag",
                        "score": it.get("score") or 50,
                    })
                    seen_ids.add(it["id"])
        seen_codes = {s["code"].lower() for s in serials}
        for s in boost.get("serials") or []:
            if s.get("code") and s["code"].lower() not in seen_codes:
                serials.append(s)
                seen_codes.add(s["code"].lower())
        for b in boost.get("brands") or []:
            if not any(
                (x.get("key") or x.get("name", "").lower())
                == (b.get("key") or b.get("name", "").lower())
                for x in brands
            ):
                brands.append(b)
        rag_meta = boost.get("analysis")
    except Exception:  # noqa: BLE001
        rag_meta = None

    return {
        "items": items[:limit],
        "serials": serials[:limit],
        "brands": brands[:limit],
        "rack": rack,
        "rag": rag_meta,
    }


def _event(c, kind: str, payload: dict) -> None:
    c.execute(
        "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
        " VALUES (?, '', NULL, ?)",
        (kind, json.dumps(payload, ensure_ascii=False)),
    )


def create_party(name: str, place: str = "", gstin: str = "", conn=None,
               opening: float = 0, *, phone: str = "",
               salutation: str = "") -> dict:
    """Same exact naam = same ledger (no duplicate). New id only when unknown."""
    name = (name or "").strip()
    if not name:
        raise KitabError("naam likho pehle")
    if conn is None:
        with db.tx() as c:
            return _create_party(c, name, place, gstin, opening,
                                 phone=phone, salutation=salutation)
    return _create_party(conn, name, place, gstin, opening,
                         phone=phone, salutation=salutation)


def set_opening(party_id: str, rupees: float) -> dict:
    """Opening khata: +ve = unse lena. Balance hilta hai delta se."""
    from app import gst
    want = gst.to_paise(rupees)
    with db.tx() as c:
        row = c.execute(
            "SELECT opening_paise, khata_balance FROM parties WHERE id = ?",
            (party_id,),
        ).fetchone()
        if row is None:
            raise KitabError("party nahi mili")
        old = int(row["opening_paise"] or 0)
        delta = want - old
        c.execute(
            "UPDATE parties SET opening_paise = ?, khata_balance = khata_balance + ?"
            " WHERE id = ?",
            (want, delta, party_id),
        )
    return {"id": party_id, "opening_paise": want}


def _create_party(c, name: str, place: str, gstin: str,
                  opening: float = 0, *, phone: str = "",
                  salutation: str = "") -> dict:
    hit = c.execute(
        "SELECT entity_id FROM aliases WHERE kind = 'party' AND alias_norm = ?"
        " ORDER BY entity_id LIMIT 1",
        (matcher.norm(name),),
    ).fetchone()
    phone = (phone or "").strip()
    salutation = (salutation or "").strip()
    if hit is not None:
        pid = hit["entity_id"]
        if (place or "").strip():
            c.execute("UPDATE parties SET place = ? WHERE id = ?",
                      (place.strip(), pid))
        if (gstin or "").strip():
            from app import gst as gst_mod
            st = gst_mod.gstin_state(gstin) or ""
            if st:
                c.execute(
                    "UPDATE parties SET gstin = ?, state_code = ? WHERE id = ?",
                    (gstin.strip().upper(), st, pid),
                )
            else:
                c.execute("UPDATE parties SET gstin = ? WHERE id = ?",
                          (gstin.strip().upper(), pid))
        if phone:
            c.execute("UPDATE parties SET phone = ? WHERE id = ?",
                      (phone, pid))
        if salutation:
            c.execute("UPDATE parties SET salutation = ? WHERE id = ?",
                      (salutation, pid))
        prow = c.execute("SELECT name FROM parties WHERE id = ?",
                         (pid,)).fetchone()
        return {"created": False, "id": pid,
                "name": prow["name"] if prow else ""}
    pid = matcher.next_slug(c, name, "parties")
    pname = name.title()
    from app import gst, shop as shop_mod
    state = gst.gstin_state(gstin) or shop_mod.state_code(c)
    open_p = gst.to_paise(opening) if opening else 0
    c.execute(
        "INSERT INTO parties (id, name, place, gstin, state_code,"
        " khata_balance, opening_paise, phone, salutation)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (pid, pname, place.strip(), gstin.strip(), state, open_p, open_p,
         phone, salutation),
    )
    matcher.learn_alias("party", pid, name, c)
    _event(c, "party_created", {"id": pid, "name": pname})
    try:
        from app import rag as rag_mod
        rag_mod.reindex(c)
    except Exception:  # noqa: BLE001
        pass
    return {"created": True, "id": pid, "name": pname,
            "opening_paise": open_p}


def set_sku_hsn(sku_id: str, hsn: str, conn) -> None:
    """Tally-style item master: HSN optional, owner/OCR likhe to chipak jaaye."""
    conn.execute("UPDATE skus SET hsn = ? WHERE id = ?",
                 ((hsn or "").strip(), sku_id))


def create_sku(name: str, unit: str = "pcs", hsn: str = "",
               gst_rate: float | None = None, aliases: list[str] | None = None,
               last_rate: float | None = None, conn=None,
               brand: str = "", model: str = "", track: str = "qty",
               schedule: str = "", thickness_mm: float | None = None,
               length_ft: float | None = None,
               width_ft: float | None = None,
               barcode: str = "", reorder_qty: float = 0) -> dict:
    name = (name or "").strip()
    if not name:
        raise KitabError("naam likho pehle")
    track = track if track in ("qty", "batch", "serial") else "qty"
    if conn is None:
        with db.tx() as c:
            return _create_sku(c, name, unit, hsn, gst_rate, aliases,
                               last_rate, brand, model, track, schedule,
                               thickness_mm, length_ft, width_ft,
                               barcode, reorder_qty)
    return _create_sku(conn, name, unit, hsn, gst_rate, aliases, last_rate,
                       brand, model, track, schedule, thickness_mm,
                       length_ft, width_ft, barcode, reorder_qty)


def _create_sku(c, name: str, unit: str, hsn: str, gst_rate: float | None,
                aliases: list[str] | None, last_rate: float | None,
                brand: str = "", model: str = "", track: str = "qty",
                schedule: str = "", thickness_mm: float | None = None,
                length_ft: float | None = None,
                width_ft: float | None = None,
                barcode: str = "", reorder_qty: float = 0) -> dict:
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
        "INSERT INTO skus (id, name, unit, hsn, gst_rate, last_rate, qty,"
        " brand, model, track, schedule, thickness_mm, length_ft, width_ft,"
        " barcode, reorder_qty)"
        " VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (sid, sname, unit.strip() or "pcs", hsn.strip(),
         float(gst_rate) if gst_rate is not None else _default_gst_rate(),
         last_rate, brand.strip(), model.strip(), track, schedule.strip(),
         thickness_mm, length_ft, width_ft,
         (barcode or "").strip(), max(float(reorder_qty or 0), 0.0)),
    )
    for alias in [name, *(aliases or [])]:
        matcher.learn_alias("sku", sid, alias, c)
    from app import rack as rack_mod
    rack_mod.learn_brand_aliases(c, sid, brand)
    # Event + search index are side work. A failed statement on Postgres
    # aborts the whole transaction unless it sits in its own savepoint.
    try:
        c.execute("SAVEPOINT sku_side")
        _event(c, "sku_created", {"id": sid, "name": sname})
        from app import rag as rag_mod
        rag_mod.reindex(c)
        c.execute("RELEASE SAVEPOINT sku_side")
    except Exception:  # noqa: BLE001 — catalog row still stands
        try:
            c.execute("ROLLBACK TO SAVEPOINT sku_side")
            c.execute("RELEASE SAVEPOINT sku_side")
        except Exception:  # noqa: BLE001
            pass
    return {"created": True, "id": sid, "name": sname}
