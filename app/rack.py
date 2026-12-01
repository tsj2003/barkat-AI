"""Rack — shopkeeper ke apne data se brand / category shelf.

Server pe jo SKUs hain (API / Kitab / HAAN se seekhe), unse:
  brand rack  — "sam" → Samsung (sirf jab dukaan me Samsung ho)
  category    — "led" → Samsung, Bronx, Haier (jo LED bechte hain)
  stem expand — chhota bolna → poora brand (shop me maujood ho to)

Tax / stock / HAAN yahan nahi. Sirf resolution + typeahead.
Kabhi dusri dukaan ka data mix nahi — current book only.
"""
from __future__ import annotations

from collections import defaultdict

from app import matcher

# Short mouth → canonical brand token. Apply ONLY if shop already has that brand.
STEM_EXPAND: dict[str, str] = {
    "sam": "samsung", "sams": "samsung", "samsu": "samsung",
    "samsun": "samsung", "samsung": "samsung",
    "bron": "bronx", "bronx": "bronx",
    "hai": "haier", "haie": "haier", "haier": "haier",
    "lg": "lg",
    "sony": "sony",
    "pana": "panasonic", "panason": "panasonic",
    "micr": "micromax", "micromax": "micromax",
    "real": "realme", "realme": "realme",
    "redm": "redmi", "redmi": "redmi",
    "xia": "xiaomi", "xiao": "xiaomi", "mi": "xiaomi",
    "onep": "oneplus", "oneplus": "oneplus",
    "volt": "volta", "volta": "volta",
    "exid": "exide", "exide": "exide",
    "cent": "century", "century": "century",
    "fort": "fortune", "fortune": "fortune",
    "phil": "philips", "philip": "philips",
    "orie": "orient", "orient": "orient",
    "crom": "crompton", "cromp": "crompton",
    "bajaj": "bajaj", "usha": "usha", "havells": "havells",
    "syska": "syska", "wipro": "wipro",
}


def brand_key(brand: str) -> str:
    return matcher.norm(brand or "")


def stems_for_brand(brand: str) -> list[str]:
    """Samsung → samsung, sam, sams (for alias / suggest)."""
    key = brand_key(brand)
    if not key or len(key) < 2:
        return []
    out = [key]
    # progressive prefixes ≥3 (sam, sams, samsu…)
    for n in range(3, min(len(key), 7)):
        out.append(key[:n])
    # known stem reverse: if key is samsung, include sam
    for stem, canon in STEM_EXPAND.items():
        if canon == key and stem not in out:
            out.append(stem)
    # unique preserve order
    seen: set[str] = set()
    uniq = []
    for s in out:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def expand_needle(needle: str) -> set[str]:
    """sam → {sam, samsung}."""
    n = matcher.norm(needle)
    if not n:
        return set()
    out = {n}
    if n in STEM_EXPAND:
        out.add(STEM_EXPAND[n])
    # also if needle is prefix of a known canon
    for stem, canon in STEM_EXPAND.items():
        if stem.startswith(n) or n.startswith(stem):
            out.add(canon)
            out.add(stem)
    return out


def shop_brand_index(conn) -> dict[str, dict]:
    """brand_key → {name, count, sku_ids, samples}."""
    idx: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT id, name, brand, model FROM skus"
        " WHERE brand IS NOT NULL AND TRIM(brand) != ''"
    ):
        key = brand_key(r["brand"])
        if not key:
            continue
        slot = idx.get(key)
        if slot is None:
            slot = {
                "key": key,
                "name": (r["brand"] or "").strip(),
                "count": 0,
                "sku_ids": [],
                "samples": [],
            }
            idx[key] = slot
        slot["count"] += 1
        slot["sku_ids"].append(r["id"])
        if len(slot["samples"]) < 3:
            label = r["name"]
            if r["model"]:
                label = f"{label} · {r['model']}"
            slot["samples"].append(label)
    return idx


def match_brands(q: str, conn, limit: int = 8) -> list[dict]:
    """Typeahead brands from THIS shop only. sam → Samsung if stocked."""
    needle = matcher.norm(q)
    if len(needle) < 1:
        return []
    expanded = expand_needle(needle)
    idx = shop_brand_index(conn)
    scored: list[tuple[int, dict]] = []
    for key, slot in idx.items():
        pts = 0
        why = "brand"
        if key in expanded or any(e == key for e in expanded):
            pts = 100
            why = "exact"
        elif any(key.startswith(e) or e.startswith(key) for e in expanded if len(e) >= 2):
            pts = 92
            why = "stem"
        elif key.startswith(needle):
            pts = 90
            why = "prefix"
        elif needle in key and len(needle) >= 2:
            pts = 70
            why = "contains"
        else:
            # stem list of this brand
            for stem in stems_for_brand(slot["name"]):
                if stem == needle or stem in expanded:
                    pts = max(pts, 95)
                    why = "stem"
                    break
                if stem.startswith(needle) and len(needle) >= 2:
                    pts = max(pts, 88)
                    why = "stem_prefix"
        if pts:
            scored.append((pts, {
                "name": slot["name"],
                "key": key,
                "count": slot["count"],
                "samples": list(slot["samples"]),
                "why": why,
                "score": pts,
            }))
    scored.sort(key=lambda x: (-x[0], x[1]["name"].lower()))
    return [s for _, s in scored[:limit]]


def category_rack(q: str, conn, limit: int = 8) -> dict | None:
    """led → brands that sell LED in this shop (from name/alias hits)."""
    needle = matcher.norm(q)
    if len(needle) < 2:
        return None
    like = f"%{needle}%"
    # SKUs whose name/model/alias contains needle
    sku_ids: set[str] = set()
    for r in conn.execute(
        "SELECT id, name, model FROM skus"
    ):
        name = (r["name"] or "").lower()
        model = (r["model"] or "").lower()
        if needle in matcher.norm(name) or needle in matcher.norm(model):
            sku_ids.add(r["id"])
        elif name.startswith(needle) or needle in name:
            sku_ids.add(r["id"])
    for r in conn.execute(
        "SELECT entity_id FROM aliases WHERE kind = 'sku' AND alias_norm LIKE ?",
        (like,),
    ):
        sku_ids.add(r["entity_id"])

    if len(sku_ids) < 1:
        return None

    by_brand: dict[str, dict] = defaultdict(
        lambda: {"name": "", "count": 0, "sku_ids": [], "samples": []}
    )
    unbranded = 0
    for sid in sku_ids:
        row = conn.execute(
            "SELECT id, name, brand, model FROM skus WHERE id = ?", (sid,)
        ).fetchone()
        if row is None:
            continue
        b = (row["brand"] or "").strip()
        if not b:
            unbranded += 1
            continue
        key = brand_key(b)
        slot = by_brand[key]
        slot["name"] = b
        slot["count"] += 1
        slot["sku_ids"].append(sid)
        if len(slot["samples"]) < 2:
            slot["samples"].append(row["name"])

    brands = sorted(
        [{"name": v["name"], "key": k, "count": v["count"],
          "samples": v["samples"], "why": "category", "score": 80}
         for k, v in by_brand.items()],
        key=lambda x: (-x["count"], x["name"].lower()),
    )[:limit]

    if not brands and unbranded == 0:
        return None
    return {
        "kind": "category",
        "token": needle,
        "sku_count": len(sku_ids),
        "unbranded": unbranded,
        "brands": brands,
    }


def filter_sku_ids_by_brand(conn, sku_ids: set[str], brand_hint: str) -> set[str]:
    """Ambiguous LEDs me se Samsung wale chuno jab brand bola ho."""
    hint = brand_key(brand_hint)
    if not hint or not sku_ids:
        return sku_ids
    expanded = expand_needle(hint)
    kept: set[str] = set()
    for sid in sku_ids:
        row = conn.execute(
            "SELECT brand FROM skus WHERE id = ?", (sid,)
        ).fetchone()
        if row is None:
            continue
        bk = brand_key(row["brand"] or "")
        if not bk:
            continue
        if bk in expanded or any(
            bk.startswith(e) or e.startswith(bk) for e in expanded if len(e) >= 2
        ):
            kept.add(sid)
    return kept or sku_ids


def brand_hint_from_raw(raw: str, conn) -> str:
    """'samsung led' / 'sam ki led' → samsung if shop has it."""
    tokens = matcher.norm(raw).split()
    if not tokens:
        return ""
    idx = shop_brand_index(conn)
    # try multi-token brand first, then each token
    for i in range(len(tokens)):
        for j in range(len(tokens), i, -1):
            chunk = " ".join(tokens[i:j])
            expanded = expand_needle(chunk)
            for key in idx:
                if key in expanded or key.startswith(chunk) or chunk.startswith(key):
                    return idx[key]["name"]
    return ""


def learn_brand_aliases(conn, sku_id: str, brand: str) -> None:
    """SKU create/update: brand + short stems → alias graph (shop moat)."""
    brand = (brand or "").strip()
    if not brand:
        return
    for stem in stems_for_brand(brand):
        if len(stem) >= 2:
            matcher.learn_alias("sku", sku_id, stem, conn)
