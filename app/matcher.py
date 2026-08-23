"""The shop's mouth → the shop's ledger ids.

Normalization strips postpositions as WHOLE tokens (never substring replaces —
"jila" must survive "ji"). Two exact hits = ambiguous, we ask; we never pick
silently between two Rameshes. learn_alias() is the moat: every owner
correction teaches the graph.
"""
from __future__ import annotations

import re

from app import db
from app.models import PartyCandidate, PartyRef, SkuRef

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
        gstin=r["gstin"], state_code=r["state_code"] or "07", status="resolved",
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


def match_sku(raw: str, conn=None) -> SkuRef:
    conn = conn or db.get_conn()
    needle = norm(raw)
    if not needle:
        return SkuRef(name=raw or "Item", status="unlisted")

    hits = _exact_hits(conn, "sku", needle)
    if not hits:
        for r in conn.execute(
            "SELECT alias_norm, entity_id FROM aliases WHERE kind='sku'"
        ):
            a = r["alias_norm"]
            if len(a) >= 2 and len(needle) >= 2 and (a in needle or needle in a):
                hits.add(r["entity_id"])

    if len(hits) != 1:
        return SkuRef(name=raw.strip().title() or "Item", status="unlisted")

    r = conn.execute(
        "SELECT id, name, unit, hsn, gst_rate FROM skus WHERE id = ?", (hits.pop(),)
    ).fetchone()
    return SkuRef(
        id=r["id"], name=r["name"], unit=r["unit"], hsn=r["hsn"],
        gst_rate=float(r["gst_rate"]), status="resolved",
    )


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
    return cur.rowcount > 0


def next_slug(conn, base: str, table: str = "parties") -> str:
    """'Mahesh Store' -> 'mahesh-store', then '-2', '-3'… unique in its table."""
    b = "-".join(norm(base).split()) or table.rstrip("s")
    slug, n = b, 1
    while conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (slug,)).fetchone():
        n += 1
        slug = f"{b}-{n}"
    return slug
