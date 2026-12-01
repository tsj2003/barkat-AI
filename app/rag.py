"""RAG — Retrieval-Augmented Generation for THIS shop's book.

Not brand-only. Every mouth → retrieve pehle, phir answer/LLM context.

Sources (privacy-safe; no balances / GSTIN / secrets / IRP):
  sku, brand, model, alias, barcode, hsn, attribute (size/track),
  serial (in-stock codes), party, place, gold (utterance patterns), faq,
  instrument number (bill id only)

Retrieve paths:
  FTS5 · exact barcode/HSN · model/serial prefix · attribute ·
  party/place · gold · FAQ · fuzzy typo (edit distance) ·
  sauda-stopword strip + intent

Cloud: sirf aliases / names / brands / models — kabhi khata nahi.
"""
from __future__ import annotations

import json
import re
from typing import Any

from app import db, matcher

# ---- kinds -----------------------------------------------------------------
KIND_SKU = "sku"
KIND_BRAND = "brand"
KIND_MODEL = "model"
KIND_ALIAS = "alias"
KIND_BARCODE = "barcode"
KIND_HSN = "hsn"
KIND_ATTR = "attr"
KIND_SERIAL = "serial"
KIND_PARTY = "party"
KIND_PLACE = "place"
KIND_GOLD = "gold"
KIND_FAQ = "faq"
KIND_BILL = "bill"

_WORD = re.compile(r"[a-zA-Z0-9\u0900-\u097F]+", re.UNICODE)
_DIGITS = re.compile(r"\d+")

_SAUDA_STOP = {
    "ko", "ke", "ki", "ka", "se", "pe", "par", "me", "mein", "ji", "hai",
    "ho", "do", "de", "lo", "le", "ek", "teen", "char", "paanch",
    "cash", "udhaar", "udhar", "bank", "upi", "piece", "pcs", "qty",
    "bola", "bolo", "batao", "dikhao", "wala", "wale", "wali",
    "chala", "gaya", "daalo", "daal", "stock", "becho", "bech",
    "rupee", "rupaye", "rs", "inr", "kaunsa", "kaunsi", "kaun",
    "kitna", "kitni", "please", "ya", "aur", "the", "a", "an",
}

_INTENT_HELP = {"kaise", "how", "help", "kya", "matlab", "samjhao", "faq"}
_INTENT_PARTY = {
    "party", "customer", "supplier", "khata", "udhaar", "lena",
    "dena", "hisaab", "balance", "outstanding",
}
_INTENT_ITEM = {"saaman", "item", "sku", "product", "maal", "cheez"}
_INTENT_STOCK = {"serial", "sn", "imei", "batch", "godown", "stock"}
_INTENT_BILL = {"bill", "invoice", "number", "billno"}


def _table_ready(conn) -> bool:
    from app.db_engine import table_exists
    return table_exists(conn, "rag_chunks")


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if abs(len(a) - len(b)) > 3:
        return 99
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            ins, delete, sub = cur[j - 1] + 1, prev[j] + 1, prev[j - 1]
            if ca != cb:
                sub += 1
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


def _safe_fts_query(q: str) -> str:
    toks = _WORD.findall((q or "").lower())
    toks = [t for t in toks if len(t) >= 2 and t not in _SAUDA_STOP][:12]
    if not toks:
        return ""
    return " OR ".join(f'"{t}" OR {t}*' for t in toks)


def analyze_query(q: str) -> dict[str, Any]:
    raw = (q or "").strip()
    lower = raw.lower()
    # keep SN-RAG-1 / UA32T-4410 as one token; still split plain words
    compound = re.findall(
        r"[a-zA-Z0-9\u0900-\u097F]+(?:-[a-zA-Z0-9\u0900-\u097F]+)+",
        lower,
    )
    toks = [t for t in _WORD.findall(lower) if t]
    for c in compound:
        if c not in toks:
            toks.append(c)
    content = [
        t for t in toks
        if t not in _SAUDA_STOP and not (t.isdigit() and len(t) <= 2)
    ]
    digits = _DIGITS.findall(raw)
    barcode_like = [d for d in digits if 8 <= len(d) <= 14]
    hsn_like = [d for d in digits if 4 <= len(d) <= 8]
    serial_like = []
    for t in toks + compound:
        if re.match(r"^(sn|imei)[-_]?[a-z0-9\-]+$", t, re.I) or (
            "-" in t and any(c.isdigit() for c in t) and len(t) >= 4
        ) or (
            any(c.isdigit() for c in t)
            and any(c.isalpha() for c in t)
            and len(t) >= 5
            and not re.search(r"(mm|cm|ft|kg)$", t)
        ):
            serial_like.append(t)

    intents: set[str] = set()
    if any(t in _INTENT_HELP for t in toks) or "?" in raw:
        intents.add("help")
    if any(t in _INTENT_PARTY for t in toks):
        intents.add("party")
    if any(t in _INTENT_ITEM for t in toks):
        intents.add("item")
    if any(t in _INTENT_STOCK for t in toks) or serial_like:
        intents.add("stock")
    if any(t in _INTENT_BILL for t in toks) or re.search(
        r"\b[A-Z]{2,8}-?\d{4}-?\d+\b", raw, re.I
    ):
        intents.add("bill")
    if not intents:
        intents.add("general")

    # size only when unit suffix OR 2+ digit measure (not bare "1")
    attrs = [
        t for t in toks
        if re.search(
            r"\d+\s*(mm|cm|ft|inch|in|kg|g|ltr|ml|mtr|meter)$", t
        )
        or re.match(r"^\d{2,}(mm|cm|ft)?$", t)
    ]

    return {
        "raw": raw,
        "tokens": toks,
        "content": content,
        "needle": " ".join(content) if content else matcher.norm(raw),
        "digits": digits,
        "barcode_like": barcode_like,
        "hsn_like": hsn_like,
        "serial_like": list(dict.fromkeys(serial_like)),
        "attrs": attrs,
        "intents": sorted(intents),
        "fts_query": _safe_fts_query(
            " ".join(content + compound) if (content or compound) else raw
        ),
    }


def _dedupe(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for c in chunks:
        if c["chunk_id"] in seen:
            continue
        seen.add(c["chunk_id"])
        out.append(c)
    return out


def build_chunks(conn) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []

    for r in conn.execute(
        "SELECT id, name, brand, model, unit, hsn, barcode, track,"
        " schedule, thickness_mm, length_ft, width_ft FROM skus ORDER BY name"
    ):
        sid = r["id"]
        aliases = [
            a["alias_norm"]
            for a in conn.execute(
                "SELECT alias_norm FROM aliases WHERE kind='sku' AND entity_id=?",
                (sid,),
            )
        ]
        brand = (r["brand"] or "").strip()
        model = (r["model"] or "").strip()
        unit = (r["unit"] or "").strip()
        hsn = (r["hsn"] or "").strip()
        bar = (r["barcode"] or "").strip()
        track = (r["track"] or "qty").strip()
        schedule = (r["schedule"] or "").strip()
        th, ln, wd = r["thickness_mm"], r["length_ft"], r["width_ft"]

        title = f"{brand} · {r['name']}" if brand else r["name"]
        attr_bits = []
        if th is not None:
            attr_bits.append(f"{th}mm")
        if ln is not None:
            attr_bits.append(f"{ln}ft")
        if wd is not None:
            attr_bits.append(f"{wd}ft")
        if schedule:
            attr_bits.append(f"schedule {schedule}")
        if track and track != "qty":
            attr_bits.append(track)

        body = " ".join(
            x
            for x in [
                r["name"], brand, model, unit, hsn, bar, track, schedule,
                *attr_bits, *aliases, "item saaman product sku",
            ]
            if x
        )
        meta = {
            "brand": brand, "model": model, "aliases": aliases,
            "unit": unit, "hsn": hsn, "barcode": bar, "track": track,
            "attrs": attr_bits, "name": r["name"],
        }
        chunks.append({
            "chunk_id": f"sku:{sid}", "kind": KIND_SKU, "entity_id": sid,
            "title": title, "body": body, "meta": meta,
        })
        if brand:
            chunks.append({
                "chunk_id": f"brand:{matcher.norm(brand)}",
                "kind": KIND_BRAND, "entity_id": matcher.norm(brand),
                "title": brand,
                "body": f"{brand} company brand {matcher.norm(brand)} {r['name']}",
                "meta": {"brand": brand, "sku_id": sid},
            })
        if model:
            chunks.append({
                "chunk_id": f"model:{sid}:{matcher.norm(model)}",
                "kind": KIND_MODEL, "entity_id": sid,
                "title": f"{model} · {r['name']}",
                "body": f"model {model} {r['name']} {brand}",
                "meta": {"model": model, "brand": brand, "sku_id": sid,
                         "name": r["name"]},
            })
        for al in aliases:
            if not al or len(al) < 2:
                continue
            chunks.append({
                "chunk_id": f"alias:{sid}:{al}",
                "kind": KIND_ALIAS, "entity_id": sid,
                "title": f"{al} → {r['name']}",
                "body": f"alias bolte {al} matlab {r['name']} {brand} {model}",
                "meta": {"alias": al, "sku_id": sid, "name": r["name"],
                         "brand": brand},
            })
        if bar:
            chunks.append({
                "chunk_id": f"barcode:{sid}",
                "kind": KIND_BARCODE, "entity_id": sid,
                "title": f"barcode {bar}",
                "body": f"barcode {bar} scan {r['name']}",
                "meta": {"barcode": bar, "sku_id": sid, "name": r["name"]},
            })
        if hsn:
            chunks.append({
                "chunk_id": f"hsn:{sid}:{hsn}",
                "kind": KIND_HSN, "entity_id": sid,
                "title": f"HSN {hsn} · {r['name']}",
                "body": f"hsn sac {hsn} {r['name']} tax code",
                "meta": {"hsn": hsn, "sku_id": sid, "name": r["name"]},
            })
        if attr_bits:
            chunks.append({
                "chunk_id": f"attr:{sid}",
                "kind": KIND_ATTR, "entity_id": sid,
                "title": f"{r['name']} ({', '.join(attr_bits)})",
                "body": (
                    f"{' '.join(attr_bits)} size thickness length width "
                    f"{r['name']} {brand} plywood board sheet"
                ),
                "meta": {"attrs": attr_bits, "sku_id": sid, "name": r["name"]},
            })

    try:
        for r in conn.execute(
            "SELECT ss.serial_code, ss.sku_id, sk.name, sk.brand, sk.model"
            " FROM stock_serials ss JOIN skus sk ON sk.id = ss.sku_id"
            " WHERE ss.status = 'in' LIMIT 2000"
        ):
            code = r["serial_code"]
            chunks.append({
                "chunk_id": f"serial:{code}",
                "kind": KIND_SERIAL, "entity_id": r["sku_id"],
                "title": f"S/N {code}",
                "body": (
                    f"serial sn imei {code} {r['name']} "
                    f"{r['brand'] or ''} {r['model'] or ''} stock in"
                ),
                "meta": {
                    "code": code, "sku_id": r["sku_id"], "name": r["name"],
                    "brand": r["brand"] or "", "model": r["model"] or "",
                },
            })
    except Exception:  # noqa: BLE001
        pass

    for r in conn.execute("SELECT id, name, place FROM parties ORDER BY name"):
        place = (r["place"] or "").strip()
        chunks.append({
            "chunk_id": f"party:{r['id']}",
            "kind": KIND_PARTY, "entity_id": r["id"],
            "title": r["name"],
            "body": f"{r['name']} party customer supplier {place}",
            "meta": {"place": place},
        })
        if place:
            chunks.append({
                "chunk_id": f"place:{matcher.norm(place)}:{r['id']}",
                "kind": KIND_PLACE, "entity_id": r["id"],
                "title": f"{place} · {r['name']}",
                "body": f"place shehar area {place} party {r['name']}",
                "meta": {"place": place, "party": r["name"]},
            })
        for a in conn.execute(
            "SELECT alias_norm FROM aliases WHERE kind='party' AND entity_id=?",
            (r["id"],),
        ):
            chunks.append({
                "chunk_id": f"partyalias:{r['id']}:{a['alias_norm']}",
                "kind": KIND_PARTY, "entity_id": r["id"],
                "title": r["name"],
                "body": f"alias {a['alias_norm']} party {r['name']} {place}",
                "meta": {"place": place, "alias": a["alias_norm"]},
            })

    try:
        for r in conn.execute(
            "SELECT id, raw_text, sauda_json FROM gold_pairs"
            " ORDER BY id DESC LIMIT 300"
        ):
            try:
                sauda = json.loads(r["sauda_json"] or "{}")
            except json.JSONDecodeError:
                sauda = {}
            names = []
            for ln in (sauda.get("lines") or [])[:8]:
                if isinstance(ln, dict):
                    names.append(str(ln.get("raw_name") or ln.get("name") or ""))
            party = ""
            p = sauda.get("party") or {}
            if isinstance(p, dict):
                party = str(p.get("raw") or p.get("name") or "")
            elif isinstance(sauda.get("party_raw"), str):
                party = sauda["party_raw"]
            kind = str(sauda.get("kind") or "sale")
            body = f"{r['raw_text']} {party} {' '.join(names)} {kind} sauda pehle"
            chunks.append({
                "chunk_id": f"gold:{r['id']}",
                "kind": KIND_GOLD, "entity_id": str(r["id"]),
                "title": (r["raw_text"] or "")[:80],
                "body": body,
                "meta": {
                    "party": party,
                    "items": [n for n in names if n],
                    "kind": kind,
                },
            })
    except Exception:  # noqa: BLE001
        pass

    try:
        for r in conn.execute(
            "SELECT number, kind, dated FROM instruments"
            " ORDER BY id DESC LIMIT 150"
        ):
            chunks.append({
                "chunk_id": f"bill:{r['number']}",
                "kind": KIND_BILL, "entity_id": r["number"],
                "title": r["number"],
                "body": f"bill invoice number {r['number']} {r['kind']} {r['dated']}",
                "meta": {
                    "number": r["number"], "kind": r["kind"], "dated": r["dated"],
                },
            })
    except Exception:  # noqa: BLE001
        pass

    from app.munim_help import FAQ
    for i, (keys, reply) in enumerate(FAQ):
        chunks.append({
            "chunk_id": f"faq:{i}",
            "kind": KIND_FAQ, "entity_id": str(i),
            "title": " · ".join(keys[:4]),
            "body": f"{' '.join(keys)} {reply}",
            "meta": {"keys": list(keys)},
        })

    return _dedupe(chunks)


def reindex(conn=None) -> dict:
    conn = conn or db.get_conn()
    if not _table_ready(conn):
        return {"ok": False, "chunks": 0, "reason": "rag_chunks missing — migrate"}
    chunks = build_chunks(conn)
    conn.execute("DELETE FROM rag_chunks")
    conn.execute("DELETE FROM rag_meta")
    by_kind: dict[str, int] = {}
    for c in chunks:
        conn.execute(
            "INSERT INTO rag_chunks "
            "(chunk_id, kind, entity_id, title, body, meta_json)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                c["chunk_id"], c["kind"], c["entity_id"], c["title"], c["body"],
                json.dumps(c.get("meta") or {}, ensure_ascii=False),
            ),
        )
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
    conn.execute(
        "INSERT INTO rag_meta (k, v) VALUES ('chunk_count', ?)",
        (str(len(chunks)),),
    )
    conn.execute(
        "INSERT INTO rag_meta (k, v) VALUES ('built_at',"
        " datetime('now','localtime'))"
    )
    conn.execute(
        "INSERT INTO rag_meta (k, v) VALUES ('by_kind', ?)",
        (json.dumps(by_kind, ensure_ascii=False),),
    )
    # A caller already inside db.tx() commits once. Committing here on
    # Postgres aborts the rest of that unit (SKU + stock move).
    if not db.in_tx():
        try:
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "chunks": len(chunks), "by_kind": by_kind}


def _ensure_index(conn) -> None:
    if not _table_ready(conn):
        return
    n = conn.execute("SELECT COUNT(*) AS n FROM rag_chunks").fetchone()["n"]
    if n == 0:
        reindex(conn)


def _hit_from_chunk(c: dict, score: float, why: str) -> dict:
    return {
        "chunk_id": c["chunk_id"],
        "kind": c["kind"],
        "entity_id": c["entity_id"],
        "title": c["title"],
        "snippet": (c.get("body") or "")[:160],
        "score": float(score),
        "why": why,
        "meta": c.get("meta") or {},
    }


def _merge_hits(bucket: dict[str, dict], hit: dict) -> None:
    cid = hit["chunk_id"]
    old = bucket.get(cid)
    if old is None or hit["score"] > old["score"]:
        bucket[cid] = hit


def _fts_hits(
    conn, fts_q: str, limit: int, kinds: list[str] | None
) -> list[dict]:
    if not fts_q or not _table_ready(conn):
        return []
    try:
        sql = (
            "SELECT chunk_id, kind, entity_id, title, body, meta_json,"
            " bm25(rag_chunks) AS score"
            " FROM rag_chunks WHERE rag_chunks MATCH ?"
        )
        params: list[Any] = [fts_q]
        if kinds:
            ph = ",".join("?" * len(kinds))
            sql += f" AND kind IN ({ph})"
            params.extend(kinds)
        sql += " ORDER BY score LIMIT ?"
        params.append(limit * 2)
        out = []
        for r in conn.execute(sql, params):
            try:
                meta = json.loads(r["meta_json"] or "{}")
            except json.JSONDecodeError:
                meta = {}
            raw = float(r["score"] or 0)
            out.append({
                "chunk_id": r["chunk_id"], "kind": r["kind"],
                "entity_id": r["entity_id"], "title": r["title"],
                "snippet": (r["body"] or "")[:160],
                "score": -raw + 50,
                "why": "fts", "meta": meta,
            })
        return out
    except Exception:  # noqa: BLE001
        return []


def _exact_sql_hits(conn, analysis: dict) -> list[dict]:
    hits: list[dict] = []
    for bar in analysis["barcode_like"]:
        row = conn.execute(
            "SELECT id, name, brand, model, barcode FROM skus WHERE barcode = ?",
            (bar,),
        ).fetchone()
        if row:
            hits.append({
                "chunk_id": f"barcode:{row['id']}", "kind": KIND_BARCODE,
                "entity_id": row["id"], "title": f"barcode {bar}",
                "snippet": row["name"], "score": 200.0, "why": "barcode_exact",
                "meta": {
                    "barcode": bar, "sku_id": row["id"], "name": row["name"],
                    "brand": row["brand"] or "",
                },
            })
    for hsn in analysis["hsn_like"]:
        for row in conn.execute(
            "SELECT id, name, brand, hsn FROM skus WHERE hsn = ? OR hsn LIKE ?",
            (hsn, f"{hsn}%"),
        ):
            hits.append({
                "chunk_id": f"hsn:{row['id']}:{row['hsn']}", "kind": KIND_HSN,
                "entity_id": row["id"],
                "title": f"HSN {row['hsn']} · {row['name']}",
                "snippet": row["name"], "score": 180.0, "why": "hsn",
                "meta": {
                    "hsn": row["hsn"], "sku_id": row["id"], "name": row["name"],
                },
            })
    for tok in analysis["content"] + analysis["tokens"]:
        if len(tok) < 3:
            continue
        for row in conn.execute(
            "SELECT id, name, brand, model FROM skus"
            " WHERE LOWER(model) LIKE ? LIMIT 8",
            (f"{tok.lower()}%",),
        ):
            if not row["model"]:
                continue
            hits.append({
                "chunk_id": f"model:{row['id']}:{matcher.norm(row['model'])}",
                "kind": KIND_MODEL, "entity_id": row["id"],
                "title": f"{row['model']} · {row['name']}",
                "snippet": row["name"], "score": 170.0, "why": "model_prefix",
                "meta": {
                    "model": row["model"], "brand": row["brand"] or "",
                    "sku_id": row["id"], "name": row["name"],
                },
            })
    for code in analysis["serial_like"]:
        try:
            for row in conn.execute(
                "SELECT ss.serial_code, ss.sku_id, sk.name, sk.brand, sk.model"
                " FROM stock_serials ss JOIN skus sk ON sk.id = ss.sku_id"
                " WHERE ss.status='in' AND LOWER(ss.serial_code) LIKE ?"
                " LIMIT 8",
                (f"{code.lower()}%",),
            ):
                hits.append({
                    "chunk_id": f"serial:{row['serial_code']}",
                    "kind": KIND_SERIAL, "entity_id": row["sku_id"],
                    "title": f"S/N {row['serial_code']}",
                    "snippet": row["name"], "score": 190.0, "why": "serial",
                    "meta": {
                        "code": row["serial_code"], "sku_id": row["sku_id"],
                        "name": row["name"], "brand": row["brand"] or "",
                        "model": row["model"] or "",
                    },
                })
        except Exception:  # noqa: BLE001
            pass
    needle = analysis["raw"]
    if len(needle) >= 4:
        try:
            for row in conn.execute(
                "SELECT number, kind, dated FROM instruments"
                " WHERE number LIKE ? LIMIT 5",
                (f"%{needle}%",),
            ):
                hits.append({
                    "chunk_id": f"bill:{row['number']}", "kind": KIND_BILL,
                    "entity_id": row["number"], "title": row["number"],
                    "snippet": f"{row['kind']} {row['dated']}",
                    "score": 160.0, "why": "bill_number",
                    "meta": {
                        "number": row["number"], "kind": row["kind"],
                        "dated": row["dated"],
                    },
                })
        except Exception:  # noqa: BLE001
            pass
    # attribute / size tokens → plywood etc.
    for attr in analysis.get("attrs") or []:
        like = f"%{attr.lower()}%"
        for row in conn.execute(
            "SELECT id, name, brand, thickness_mm, length_ft, width_ft FROM skus"
            " WHERE CAST(thickness_mm AS TEXT) LIKE ?"
            " OR CAST(length_ft AS TEXT) LIKE ?"
            " OR CAST(width_ft AS TEXT) LIKE ?"
            " OR LOWER(name) LIKE ? LIMIT 8",
            (like, like, like, like),
        ):
            bits = []
            if row["thickness_mm"] is not None:
                bits.append(f"{row['thickness_mm']}mm")
            if row["length_ft"] is not None:
                bits.append(f"{row['length_ft']}ft")
            hits.append({
                "chunk_id": f"attr:{row['id']}", "kind": KIND_ATTR,
                "entity_id": row["id"],
                "title": f"{row['name']} ({', '.join(bits)})",
                "snippet": row["name"], "score": 150.0, "why": "attr",
                "meta": {
                    "attrs": bits, "sku_id": row["id"], "name": row["name"],
                    "brand": row["brand"] or "",
                },
            })
    # party / place name tokens
    for tok in analysis["content"]:
        if len(tok) < 3:
            continue
        like = f"%{tok}%"
        for row in conn.execute(
            "SELECT id, name, place FROM parties"
            " WHERE LOWER(name) LIKE ? OR LOWER(place) LIKE ? LIMIT 8",
            (like, like),
        ):
            hits.append({
                "chunk_id": f"party:{row['id']}", "kind": KIND_PARTY,
                "entity_id": row["id"], "title": row["name"],
                "snippet": row["place"] or "", "score": 155.0,
                "why": "party_like",
                "meta": {"place": row["place"] or ""},
            })
            if row["place"] and tok in (row["place"] or "").lower():
                hits.append({
                    "chunk_id": f"place:{matcher.norm(row['place'])}:{row['id']}",
                    "kind": KIND_PLACE, "entity_id": row["id"],
                    "title": f"{row['place']} · {row['name']}",
                    "snippet": row["name"], "score": 158.0, "why": "place_like",
                    "meta": {"place": row["place"], "party": row["name"]},
                })
    return hits


def _fuzzy_hits(conn, analysis: dict, limit: int = 6) -> list[dict]:
    toks = [t for t in analysis["content"] if len(t) >= 3]
    if not toks:
        return []
    hits: list[dict] = []
    rows = conn.execute(
        "SELECT id, name, brand, model FROM skus"
    ).fetchall()
    aliases = conn.execute(
        "SELECT entity_id, alias_norm FROM aliases WHERE kind='sku'"
    ).fetchall()
    alias_map: dict[str, list[str]] = {}
    for a in aliases:
        alias_map.setdefault(a["entity_id"], []).append(a["alias_norm"])

    for tok in toks:
        for r in rows:
            candidates = [
                (matcher.norm(r["name"] or ""), "name"),
                (matcher.norm(r["brand"] or ""), "brand"),
                (matcher.norm(r["model"] or ""), "model"),
                *[(a, "alias") for a in alias_map.get(r["id"], [])],
            ]
            for cand, field in candidates:
                if not cand:
                    continue
                for p in [cand, *cand.split()]:
                    if len(p) < 3:
                        continue
                    if p.startswith(tok) or tok.startswith(p):
                        continue
                    d = _edit_distance(tok, p)
                    max_d = 1 if len(tok) <= 4 else 2
                    if d <= max_d:
                        hits.append({
                            "chunk_id": f"sku:{r['id']}",
                            "kind": KIND_SKU, "entity_id": r["id"],
                            "title": (
                                f"{r['brand']} · {r['name']}"
                                if r["brand"] else r["name"]
                            ),
                            "snippet": f"typo? {tok}≈{p} ({field})",
                            "score": 120.0 - d * 15,
                            "why": f"fuzzy_{field}",
                            "meta": {
                                "brand": r["brand"] or "",
                                "model": r["model"] or "",
                                "name": r["name"],
                                "aliases": alias_map.get(r["id"], []),
                                "fuzzy": {"from": tok, "to": p, "dist": d},
                            },
                        })
                        break
    hits.sort(key=lambda h: -h["score"])
    return hits[:limit]


def _lexical_fallback(
    analysis: dict, chunks: list[dict], limit: int
) -> list[dict]:
    toks = set(analysis["content"] or analysis["tokens"])
    if not toks:
        return []
    scored: list[tuple[float, dict]] = []
    intents = set(analysis["intents"])
    for c in chunks:
        body = matcher.norm(f"{c['title']} {c['body']}")
        words = set(body.split())
        hit = sum(1 for t in toks if t in body)
        if not hit:
            continue
        bonus = 0.0
        for t in toks:
            if any(w.startswith(t) for w in words):
                bonus += 0.5
        if c["kind"] == KIND_FAQ and "help" in intents:
            bonus += 2
        if c["kind"] in (KIND_PARTY, KIND_PLACE) and "party" in intents:
            bonus += 2
        if c["kind"] == KIND_SERIAL and "stock" in intents:
            bonus += 2
        if c["kind"] == KIND_BILL and "bill" in intents:
            bonus += 2
        scored.append((hit + bonus, c))
    scored.sort(key=lambda x: (-x[0], x[1]["title"]))
    return [
        _hit_from_chunk(c, float(s), "lexical") for s, c in scored[:limit]
    ]


def _prefer_kinds(analysis: dict) -> list[str] | None:
    intents = set(analysis["intents"])
    if intents == {"help"}:
        return [KIND_FAQ]
    if "bill" in intents and len(analysis["content"]) <= 1:
        return [KIND_BILL, KIND_FAQ]
    if "stock" in intents and analysis["serial_like"]:
        return [KIND_SERIAL, KIND_SKU, KIND_MODEL]
    return None


def retrieve(
    q: str, *, limit: int = 8, kinds: list[str] | None = None, conn=None
) -> dict:
    conn = conn or db.get_conn()
    analysis = analyze_query(q)
    limit = max(1, min(int(limit or 8), 20))
    if not analysis["raw"]:
        return {
            "hits": [], "context": "", "cloud_aliases": [],
            "source": "empty", "analysis": analysis,
        }

    _ensure_index(conn)
    prefer = kinds or _prefer_kinds(analysis)
    bucket: dict[str, dict] = {}

    for h in _exact_sql_hits(conn, analysis):
        _merge_hits(bucket, h)
    for h in _fts_hits(conn, analysis["fts_query"], limit, prefer):
        _merge_hits(bucket, h)
    for h in _fuzzy_hits(conn, analysis):
        _merge_hits(bucket, h)

    hits = sorted(bucket.values(), key=lambda h: (-h["score"], h["title"]))
    source = "multi"
    if not hits:
        chunks = build_chunks(conn)
        if prefer:
            chunks = [c for c in chunks if c["kind"] in prefer]
        hits = _lexical_fallback(analysis, chunks, limit)
        source = "lexical"
    else:
        hits = hits[:limit]

    return {
        "hits": hits,
        "context": format_context(hits),
        "cloud_aliases": cloud_safe_aliases(hits),
        "source": source,
        "analysis": {
            "intents": analysis["intents"],
            "needle": analysis["needle"],
            "barcode_like": analysis["barcode_like"],
            "hsn_like": analysis["hsn_like"],
            "serial_like": analysis["serial_like"],
            "attrs": analysis["attrs"],
        },
    }


def format_context(hits: list[dict]) -> str:
    if not hits:
        return ""
    lines = []
    for h in hits:
        kind = h.get("kind", "")
        title = h.get("title", "")
        meta = h.get("meta") or {}
        why = h.get("why") or ""
        tag = f"[{kind}" + (f"/{why}" if why else "") + "]"
        if kind == KIND_SKU:
            extra = " · ".join(
                x for x in (
                    meta.get("brand"), meta.get("model"),
                    meta.get("hsn") and f"HSN {meta['hsn']}",
                    *(meta.get("attrs") or []),
                ) if x
            )
            lines.append(f"{tag} {title}" + (f" ({extra})" if extra else ""))
        elif kind == KIND_SERIAL:
            lines.append(f"{tag} {title} → {meta.get('name', '')}")
        elif kind == KIND_BARCODE:
            lines.append(f"{tag} {title} → {meta.get('name', '')}")
        elif kind in (KIND_HSN, KIND_MODEL, KIND_ALIAS, KIND_ATTR, KIND_BRAND):
            lines.append(f"{tag} {title}")
        elif kind == KIND_PARTY:
            place = meta.get("place") or ""
            lines.append(f"{tag} {title}" + (f" · {place}" if place else ""))
        elif kind == KIND_PLACE:
            lines.append(f"{tag} {title}")
        elif kind == KIND_GOLD:
            lines.append(f"{tag} pehle: {title}")
        elif kind == KIND_FAQ:
            lines.append(f"{tag} {title}: {(h.get('snippet') or '')[:100]}")
        elif kind == KIND_BILL:
            lines.append(
                f"{tag} {title} ({meta.get('kind', '')} {meta.get('dated', '')})"
            )
        else:
            lines.append(f"{tag} {title}")
    return "\n".join(lines)


def cloud_safe_aliases(hits: list[dict]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    allow = {
        KIND_SKU, KIND_BRAND, KIND_MODEL, KIND_ALIAS, KIND_BARCODE,
        KIND_HSN, KIND_ATTR, KIND_SERIAL, KIND_GOLD,
    }
    for h in hits:
        if h.get("kind") not in allow:
            continue
        meta = h.get("meta") or {}
        for a in meta.get("aliases") or []:
            n = matcher.norm(str(a))
            if n and n not in seen:
                seen.add(n)
                out.append(n)
        for key in (
            "brand", "model", "alias", "name", "code", "hsn", "barcode"
        ):
            v = matcher.norm(str(meta.get(key) or ""))
            if v and v not in seen:
                seen.add(v)
                out.append(v)
        for a in meta.get("attrs") or []:
            n = matcher.norm(str(a))
            if n and n not in seen:
                seen.add(n)
                out.append(n)
    return out[:60]


def answer_from_hits(q: str, hits: list[dict]) -> str | None:
    if not hits:
        return None
    top = hits[0]
    kind = top.get("kind")
    meta = top.get("meta") or {}
    why = top.get("why") or ""

    if kind == KIND_FAQ:
        try:
            from app.munim_help import FAQ
            i = int(top.get("entity_id"))
            if 0 <= i < len(FAQ):
                return FAQ[i][1]
        except (TypeError, ValueError):
            pass
        return (top.get("snippet") or "")[:300] or None

    if kind == KIND_BARCODE:
        return (
            f"Barcode {meta.get('barcode')} = {meta.get('name')} "
            f"(Kitab). Pad pe scan/type karo."
        )
    if kind == KIND_HSN:
        others = [h for h in hits if h.get("kind") == KIND_HSN][:5]
        names = ", ".join(h["title"] for h in others)
        return f"HSN match: {names}. (RAG — ghada nahi)"
    if kind == KIND_MODEL:
        return (
            f"Model {meta.get('model')} → {top.get('title')}. "
            f"Brand {meta.get('brand') or '—'}."
        )
    if kind == KIND_SERIAL:
        return (
            f"Serial {meta.get('code')} stock me → {meta.get('name')} "
            f"({meta.get('brand') or ''} {meta.get('model') or ''}). "
            f"Sale pe yehi S/N."
        )
    if kind == KIND_ALIAS:
        return (
            f"Bolte ho '{meta.get('alias')}' → "
            f"{meta.get('name')}"
            f"{(' · ' + meta['brand']) if meta.get('brand') else ''}."
        )
    if kind == KIND_ATTR:
        attrs = ", ".join(meta.get("attrs") or [meta.get("unit") or ""])
        return f"Size/unit: {top.get('title')} ({attrs})."
    if kind == KIND_BRAND:
        related = [
            h for h in hits
            if h.get("kind") == KIND_SKU
            and (h.get("meta") or {}).get("brand", "").lower()
            == (top.get("title") or "").lower()
        ] or [
            h for h in hits
            if h.get("kind") in (KIND_SKU, KIND_MODEL, KIND_ALIAS)
        ][:5]
        names = ", ".join(h["title"] for h in related[:5]) or "items Kitab me"
        return f"Brand {top.get('title')}: {names}."
    if kind == KIND_SKU:
        bits = [f"Kitab: {top.get('title')}"]
        if meta.get("brand"):
            bits.append(f"brand {meta['brand']}")
        if meta.get("model"):
            bits.append(f"model {meta['model']}")
        if meta.get("hsn"):
            bits.append(f"HSN {meta['hsn']}")
        if meta.get("barcode"):
            bits.append(f"barcode {meta['barcode']}")
        if meta.get("attrs"):
            bits.append("size " + ", ".join(meta["attrs"]))
        if meta.get("aliases"):
            bits.append("bolte: " + ", ".join(meta["aliases"][:6]))
        if meta.get("fuzzy"):
            bits.append(
                f"typo {meta['fuzzy'].get('from')}→{meta['fuzzy'].get('to')}"
            )
        if why:
            bits.append(f"via {why}")
        bits.append("(RAG)")
        return " · ".join(bits)
    if kind == KIND_PARTY:
        place = meta.get("place") or ""
        return (
            f"Party: {top.get('title')}"
            + (f" · {place}" if place else "")
            + ". Udhaar: 'X ka kitna udhaar?' (balance yahan nahi)."
        )
    if kind == KIND_PLACE:
        return f"Jagah '{meta.get('place')}': party {meta.get('party')}."
    if kind == KIND_GOLD:
        items = ", ".join(meta.get("items") or [])
        return (
            f"Pehle: \"{top.get('title')}\""
            + (f" → {items}" if items else "")
            + ". Dubara try / HAAN se seekho."
        )
    if kind == KIND_BILL:
        return (
            f"Bill {meta.get('number')} "
            f"({meta.get('kind')} · {meta.get('dated')}). "
            f"Bills room — amount RAG me nahi."
        )
    return None


def enrich_catalog_brief(q: str, brief: dict | None) -> dict:
    brief = dict(brief or {})
    got = retrieve(q, limit=10)
    aliases = list(brief.get("aliases") or [])
    for a in got.get("cloud_aliases") or []:
        if a not in aliases:
            aliases.append(a)
    brief["aliases"] = aliases[:80]
    brief["rag_context"] = got.get("context") or ""
    brief["rag_analysis"] = got.get("analysis") or {}
    return brief


def suggest_boost(q: str, limit: int = 8) -> dict:
    got = retrieve(q, limit=limit)
    items, brands, serials = [], [], []
    for h in got["hits"]:
        meta = h.get("meta") or {}
        if h["kind"] in (
            KIND_SKU, KIND_ALIAS, KIND_MODEL, KIND_ATTR, KIND_BARCODE, KIND_HSN
        ):
            sid = meta.get("sku_id") or (
                h["entity_id"] if h["kind"] == KIND_SKU else None
            )
            if sid:
                items.append({
                    "id": sid,
                    "name": meta.get("name") or h["title"],
                    "brand": meta.get("brand") or "",
                    "model": meta.get("model") or "",
                    "why": h.get("why") or h["kind"],
                    "score": h["score"],
                })
        elif h["kind"] == KIND_BRAND:
            brands.append({
                "name": h["title"], "key": h["entity_id"], "count": 1,
                "why": "rag", "score": h["score"], "samples": [],
            })
        elif h["kind"] == KIND_SERIAL:
            serials.append({
                "code": meta.get("code"), "sku_id": h["entity_id"],
                "sku_name": meta.get("name") or "",
                "model": meta.get("model") or "",
                "brand": meta.get("brand") or "", "why": "rag_serial",
            })
    return {
        "items": items, "brands": brands, "serials": serials,
        "hits": got["hits"], "analysis": got.get("analysis"),
        "context": got.get("context"),
    }
