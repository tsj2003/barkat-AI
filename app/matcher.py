"""The shop's mouth → the shop's ledger ids.

Normalization strips postpositions as WHOLE tokens (never substring replaces —
"jila" must survive "ji"). Two exact hits = ambiguous, we ask; we never pick
silently between two Rameshes. learn_alias() is the moat: every owner
correction teaches the graph.
"""
from __future__ import annotations

import re

from app import db
from app.models import PartyCandidate, PartyRef, SkuCandidate, SkuRef

STOPWORDS = {"ji", "ko", "ke", "se", "pe", "ka", "ki", "me", "mein", "hai", "wale", "wala"}

_WORD = re.compile(r"\w+", re.UNICODE)


def norm(text: str) -> str:
    return " ".join(t for t in _WORD.findall(text.lower()) if t not in STOPWORDS)


def _party_row(conn, party_id: str) -> PartyRef:
    r = conn.execute(
        "SELECT id, name, place, gstin, state_code FROM parties WHERE id = ?",
        (party_id,),
    ).fetchone()
    if r is None:
        return PartyRef(raw="", status="unresolved")
    return PartyRef(
        raw="", id=r["id"], name=r["name"], place=r["place"],
        gstin=r["gstin"],
        state_code=r["state_code"] or "",
        status="resolved",
    )


def _exact_hits(conn, kind: str, needle: str) -> set[str]:
    """Exact alias hits; a learned row outranks seed rows (the pick sticks)."""
    rows = conn.execute(
        "SELECT entity_id, source FROM aliases WHERE kind = ? AND alias_norm = ?",
        (kind, needle),
    ).fetchall()
    learned = {r["entity_id"] for r in rows if r["source"] == "learned"}
    return learned or {r["entity_id"] for r in rows}


def match_party(raw: str, conn=None) -> PartyRef:
    conn = conn or db.get_conn()
    needle = norm(raw)
    if not needle:
        return PartyRef(raw=raw, name="(party?)", status="unresolved")

    hits = _exact_hits(conn, "party", needle)
    fuzzy = not hits
    if fuzzy:
        for r in conn.execute(
            "SELECT alias_norm, entity_id FROM aliases WHERE kind='party'"
        ):
            a = r["alias_norm"]
            if len(a) >= 3 and len(needle) >= 3 and (a in needle or needle in a):
                hits.add(r["entity_id"])

    if len(hits) == 1:
        ref = _party_row(conn, hits.pop())
        ref.raw = raw
        return ref
    if len(hits) > 1:
        cands = [
            PartyCandidate(id=cid, name=_party_row(conn, cid).name)
            for cid in sorted(hits)
        ]
        return PartyRef(raw=raw, name=raw.title(), status="ambiguous", candidates=cands)
    return PartyRef(raw=raw, name=raw.strip().title() if raw.strip() else "(party?)",
                    status="unresolved")


def _sku_row(conn, sku_id: str, raw: str = "") -> SkuRef:
    r = conn.execute(
        "SELECT id, name, unit, hsn, gst_rate, brand, model, track, qty"
        " FROM skus WHERE id = ?", (sku_id,),
    ).fetchone()
    if r is None:
        return SkuRef(name=raw or "Item", status="unlisted")
    return SkuRef(
        id=r["id"], name=r["name"], unit=r["unit"], hsn=r["hsn"],
        gst_rate=float(r["gst_rate"]), status="resolved",
        brand=r["brand"] or "", model=r["model"] or "",
        track=(r["track"] or "qty"), stock_qty=float(r["qty"] or 0),
    )


def match_sku(raw: str, conn=None, *, exact_only: bool = False) -> SkuRef:
    """Two exact hits = ambiguous, we ask. Never pick silently between two LEDs.

    Brand-aware: 'sam led' / shop brand column / stems filter the hit set.
    Ambiguous chips carry brand + model so owner dekhe rack.
    """
    from app import rack as rack_mod

    conn = conn or db.get_conn()
    needle = norm(raw)
    if not needle:
        return SkuRef(name=raw or "Item", status="unlisted")

    hits = _exact_hits(conn, "sku", needle)
    if not hits and not exact_only and needle.isdigit() and 8 <= len(needle) <= 14:
        row = conn.execute(
            "SELECT id FROM skus WHERE barcode = ?", (needle,)
        ).fetchone()
        if row:
            hits.add(row["id"])
    if not hits and not exact_only:
        for r in conn.execute(
            "SELECT alias_norm, entity_id FROM aliases WHERE kind='sku'"
        ):
            a = r["alias_norm"]
            if len(a) >= 2 and len(needle) >= 2 and (a in needle or needle in a):
                hits.add(r["entity_id"])

    # Brand column + stem expand (sam → Samsung SKUs in THIS shop)
    if not exact_only:
        expanded = rack_mod.expand_needle(needle)
        for r in conn.execute(
            "SELECT id, brand FROM skus"
            " WHERE brand IS NOT NULL AND TRIM(brand) != ''"
        ):
            bk = rack_mod.brand_key(r["brand"])
            if bk and (bk in expanded or any(
                bk.startswith(e) or e.startswith(bk)
                for e in expanded if len(e) >= 2
            )):
                # pure brand query → include; compound "sam led" handled below
                if len(needle.split()) == 1 and (
                    bk.startswith(needle) or needle in rack_mod.stems_for_brand(r["brand"])
                    or bk in expanded
                ):
                    hits.add(r["id"])

    hint = rack_mod.brand_hint_from_raw(raw, conn)
    if hint and hits:
        filtered = rack_mod.filter_sku_ids_by_brand(conn, hits, hint)
        if filtered:
            hits = filtered

    if len(hits) == 1:
        ref = _sku_row(conn, hits.pop(), raw)
        return ref
    if len(hits) > 1:
        cands = []
        for cid in sorted(hits):
            one = _sku_row(conn, cid)
            cands.append(SkuCandidate(
                id=cid, name=one.name,
                brand=one.brand or "", model=one.model or "",
            ))
        return SkuRef(
            name=raw.strip().title() or "Item", status="ambiguous",
            candidates=cands,
        )
    return SkuRef(name=raw.strip().title() or "Item", status="unlisted")


def learn_alias(kind: str, entity_id: str, text: str, conn=None) -> bool:
    """Write the owner's mouth back into the graph. Returns True if new."""
    needle = norm(text)
    if not needle:
        return False
    conn = conn or db.get_conn()
    cur = conn.execute(
        "INSERT INTO aliases (alias_norm, kind, entity_id, source)"
        " VALUES (?, ?, ?, 'learned')"
        " ON CONFLICT (alias_norm, kind, entity_id)"
        " DO UPDATE SET source = 'learned'",   # an owner pick outranks seed
        (needle, kind, entity_id),
    )
    return int(getattr(cur, "rowcount", 0) or 0) > 0


def next_slug(conn, base: str, table: str = "parties") -> str:
    """'Mahesh Store' -> 'mahesh-store', then '-2', '-3'… unique in its table."""
    b = "-".join(norm(base).split()) or table.rstrip("s")
    slug, n = b, 1
    while conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (slug,)).fetchone():
        n += 1
        slug = f"{b}-{n}"
    return slug
