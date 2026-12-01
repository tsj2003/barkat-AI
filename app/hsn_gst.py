"""HSN / SAC master for the counter.

Source of truth for *codes + descriptions* is the GST Portal directory
(not random websites, not the LLM):

  • Pre-login: Services → User Services → Search HSN Code
    https://services.gst.gov.in/services/searchhsnsac
    (“Download HSN Directory in Excel Format”)
  • Logged-in: GSTR-1 → Table 12 → “Download HSN Codes List”
  • IRP/e-invoice HSN is NIC-aligned; Bol never scrapes IRP.

Refresh: save that Excel as CSV and `python -m app.hsn_gst import FILE.csv`.
Stamp time still never calls GSTN/LLM (CLAUDE.md). Same HSN can carry
different GST rates — rates stay in hsn_gst.json as facilitation only.
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import date
from pathlib import Path

TABLE_PATH = Path(__file__).resolve().parent / "hsn_gst.json"
DIR_PATH = Path(__file__).resolve().parent / "hsn_directory.json"

GSTN_SOURCE = {
    "primary": "GST Portal Search HSN / SAC (pre-login) + GSTR-1 Table 12 "
               "Download HSN Codes List",
    "search_url": "https://services.gst.gov.in/services/searchhsnsac",
    "gstr1": "Returns Dashboard → GSTR-1 → Table 12 → Download HSN Codes List",
    "irp": "IRP HSN master is updated in alignment with NIC. Bol does not "
           "scrape IRP or GSTN HTML.",
    "note": "Prefer the official Excel. Do not scrape websites. GST rate is "
            "facilitation (notification-based); same heading can have "
            "different rates.",
}

_cached: dict | None = None
_mtime: float | None = None
_dir_cached: dict | None = None
_dir_mtime: float | None = None


class HsnImportError(ValueError):
    pass


def _table() -> dict:
    global _cached, _mtime
    m = TABLE_PATH.stat().st_mtime
    if _cached is None or _mtime != m:
        _cached = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
        _mtime = m
    return _cached


def _directory() -> dict:
    global _dir_cached, _dir_mtime
    if not DIR_PATH.exists():
        return {"_source": dict(GSTN_SOURCE), "codes": []}
    m = DIR_PATH.stat().st_mtime
    if _dir_cached is None or _dir_mtime != m:
        _dir_cached = json.loads(DIR_PATH.read_text(encoding="utf-8"))
        _dir_mtime = m
    return _dir_cached


def _digits(code: str) -> int:
    return len((code or "").strip())


def lookup(item_name: str) -> tuple[str, float]:
    """'Haier LED TV' -> ('852872', 18.0). Keyword substring, sabse lamba
    match jeetta hai; kuch na mile to dukaan ka default."""
    text = f" {(item_name or '').lower()} "
    best: tuple[str, float] | None = None
    best_len = 0
    for cat in _table()["categories"]:
        for key in cat["keys"]:
            if f" {key} " in text or (key in text and len(key) > best_len):
                if len(key) > best_len:
                    best = (cat["hsn"], float(cat["gst_rate"]))
                    best_len = len(key)
    if best is None:
        d = _table()["_default"]
        return d["hsn"], float(d["gst_rate"])
    return best


def _facilitation_rows() -> list[dict]:
    """Shop rate table — NOT the GSTN directory. Same heading, different rates."""
    out: list[dict] = []
    for cat in _table()["categories"]:
        out.append({
            "hsn": cat["hsn"],
            "gst_rate": float(cat["gst_rate"]),
            "label": cat.get("label") or cat["hsn"],
            "digits": _digits(cat["hsn"]),
            "kind": "goods",
            "keys": list(cat.get("keys") or []),
        })
    d = _table()["_default"]
    out.append({
        "hsn": d["hsn"],
        "gst_rate": float(d["gst_rate"]),
        "label": d.get("note") or "standard / other",
        "digits": _digits(d["hsn"]),
        "kind": "goods",
        "keys": [],
    })
    return out


def options() -> list[dict]:
    """Pad HSN dropdown — har category ek choice (HSN + slab + label)."""
    return [
        {k: v for k, v in row.items() if k != "keys"}
        for row in _facilitation_rows()
    ]


def _rate_for(code: str) -> float | None:
    code = (code or "").strip()
    if not code:
        return None
    for cat in _table()["categories"]:
        h = (cat["hsn"] or "").strip()
        if code == h or code.startswith(h) or h.startswith(code):
            return float(cat["gst_rate"])
    return None


def _all_codes() -> list[dict]:
    """Union: official directory (if imported) + shop facilitation rows."""
    seen: set[tuple[str, str]] = set()
    rows: list[dict] = []
    for row in (_directory().get("codes") or []):
        hsn = str(row.get("hsn") or "").strip()
        desc = str(row.get("description") or row.get("label") or "").strip()
        if not hsn:
            continue
        key = (hsn, desc.lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append({
            "hsn": hsn,
            "label": desc or hsn,
            "kind": (row.get("kind") or "goods").lower(),
            "digits": int(row.get("digits") or _digits(hsn)),
            "gst_rate": row.get("gst_rate"),
            "keys": list(row.get("aliases") or []),
        })
    for o in _facilitation_rows():
        key = (o["hsn"], (o["label"] or "").lower())
        if key in seen:
            continue
        seen.add(key)
        rows.append(o)
    return rows


def _related(code: str, pool: list[dict], *, limit: int = 6) -> list[str]:
    c = (code or "").strip()
    if not c:
        return []
    hits = []
    for row in pool:
        h = row["hsn"]
        if h == c:
            continue
        if h.startswith(c) or c.startswith(h):
            hits.append(h)
        if len(hits) >= limit:
            break
    # unique, shortest (heading) first
    uniq: list[str] = []
    for h in sorted(set(hits), key=lambda x: (len(x), x)):
        uniq.append(h)
        if len(uniq) >= limit:
            break
    return uniq


def search(q: str = "", limit: int = 12) -> dict:
    """GST Portal Search HSN analogue: code prefix OR description.

    Empty q → facilitation list (counter defaults). Never calls GSTN.
    """
    cap = int(limit or 0)
    if cap < 0:
        cap = 12
    if cap > 40:
        cap = 40
    pool = _all_codes()
    needle = (q or "").strip().lower()
    src = dict(GSTN_SOURCE)
    imported = _directory().get("_source") or {}
    if imported.get("imported_at"):
        src["imported_at"] = imported["imported_at"]
        src["imported_rows"] = imported.get("imported_rows", 0)

    if not needle:
        # No q: full facilitation list (legacy /api/hsn). limit>0 slices it.
        rows = _facilitation_rows()
        if cap:
            rows = rows[:cap]
        return {
            "source": src,
            "options": [_public(r, pool) for r in rows],
        }

    digits_q = "".join(ch for ch in needle if ch.isdigit())
    ranked: list[tuple[int, dict]] = []
    for row in pool:
        hsn = row["hsn"]
        label = (row.get("label") or "").lower()
        keys = [str(k).lower() for k in (row.get("keys") or [])]
        blob = f"{label} {' '.join(keys)}"
        score = 0
        if digits_q and hsn == digits_q:
            score = 100
        elif digits_q and hsn.startswith(digits_q):
            score = 80 - min(len(hsn) - len(digits_q), 20)
        elif digits_q and digits_q.startswith(hsn) and len(hsn) >= 4:
            score = 55
        if needle and needle in blob:
            score = max(score, 50 + min(len(needle), 20))
        for key in keys:
            if key and key in needle:
                score = max(score, 70 + min(len(key), 15))
            elif key and needle in key:
                score = max(score, 48)
        for tok in needle.split():
            if len(tok) >= 3 and tok in blob:
                score = max(score, 42)
        if score:
            ranked.append((score, row))
    ranked.sort(key=lambda x: (-x[0], len(x[1]["hsn"]), x[1]["hsn"]))
    picked: list[dict] = []
    seen_h: set[str] = set()
    for _s, row in ranked:
        if row["hsn"] in seen_h and len(picked) >= 3:
            if sum(1 for p in picked if p["hsn"] == row["hsn"]) >= 2:
                continue
        seen_h.add(row["hsn"])
        picked.append(row)
        if cap and len(picked) >= cap:
            break
    if not cap:
        picked = picked[:40]
    else:
        picked = _with_family(picked, pool, cap)
    return {
        "source": src,
        "options": [_public(r, pool) for r in picked],
    }


def _with_family(picked: list[dict], pool: list[dict], cap: int) -> list[dict]:
    """GST Portal style: heading hit also lists 6/8-digit relatives."""
    if not picked:
        return picked
    seen = {r["hsn"] for r in picked}
    extra: list[dict] = []
    for row in list(picked):
        for h in _related(row["hsn"], pool, limit=16):
            if h in seen:
                continue
            match = next((p for p in pool if p["hsn"] == h), None)
            if not match:
                continue
            extra.append(match)
            seen.add(h)
            if cap and len(picked) + len(extra) >= cap:
                return picked + extra
    return picked + extra


def _public(row: dict, pool: list[dict]) -> dict:
    rate = row.get("gst_rate")
    if rate is None:
        rate = _rate_for(row["hsn"])
    out = {
        "hsn": row["hsn"],
        "label": row.get("label") or row["hsn"],
        "digits": int(row.get("digits") or _digits(row["hsn"])),
        "kind": row.get("kind") or "goods",
        "related": _related(row["hsn"], pool),
    }
    if rate is not None:
        out["gst_rate"] = float(rate)
    return out


def _norm_header(h: str) -> str:
    return "".join(ch for ch in (h or "").lower() if ch.isalnum())


_HSN_HEADERS = {
    "hsn", "hsncode", "hsnsac", "sac", "saccode", "code", "hsnsaccode",
    "hsncodeasperp", "chapterhead",
}
_DESC_HEADERS = {
    "description", "descriptionasperhsn", "hsndescription",
    "productdescription", "desc", "goodsservicesdescription",
    "commonlyusedtradedescriptions", "technicaldescription",
}
_KIND_HEADERS = {"type", "kind", "goodsservices", "goodsservice"}


def _open_gstn_csv(raw: str):
    """GSTN Excel-as-CSV often has a title row above the real header."""
    lines = raw.splitlines()
    sample = raw[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    for skip in range(min(25, max(len(lines), 1))):
        reader = csv.DictReader(lines[skip:], dialect=dialect)
        if not reader.fieldnames:
            continue
        hmap = {_norm_header(h): h for h in reader.fieldnames if h}
        hsn_col = next((hmap[k] for k in hmap if k in _HSN_HEADERS), None)
        desc_col = next((hmap[k] for k in hmap if k in _DESC_HEADERS), None)
        kind_col = next((hmap[k] for k in hmap if k in _KIND_HEADERS), None)
        if hsn_col:
            return hsn_col, desc_col, kind_col, reader
    raise HsnImportError(
        "HSN/SAC column nahi mili. GSTN file me 'HSN Code' / 'HSN/SAC' chahiye."
    )


def import_gstn_csv(path: str | Path) -> dict:
    """Load official GSTN HSN/SAC Excel-saved-as-CSV into the local directory.

    Does not invent GST rates. Existing facilitation table is untouched.
    """
    p = Path(path)
    if not p.exists():
        raise HsnImportError(f"file nahi mili: {p}")
    if p.suffix.lower() in {".xlsx", ".xls"}:
        raise HsnImportError(
            "GST Portal Excel ko CSV me save karo "
            "(File → Save As → CSV), phir wahi import karo."
        )
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    parsed = _open_gstn_csv(raw)
    hsn_col, desc_col, kind_col, reader = parsed
    codes: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for rec in reader:
        hsn = "".join(ch for ch in str(rec.get(hsn_col) or "") if ch.isdigit())
        if len(hsn) < 4:
            continue
        desc = (str(rec.get(desc_col) or "").strip() if desc_col else "")
        kind_raw = (str(rec.get(kind_col) or "").strip().lower() if kind_col else "")
        kind = "services" if "service" in kind_raw or kind_raw == "sac" else "goods"
        key = (hsn, desc.lower())
        if key in seen:
            continue
        seen.add(key)
        codes.append({
            "hsn": hsn,
            "description": desc or hsn,
            "kind": kind,
            "digits": _digits(hsn),
        })
    if not codes:
        raise HsnImportError("CSV se koi HSN row nahi nikli")
    payload = {
        "_source": {
            **GSTN_SOURCE,
            "imported_at": date.today().isoformat(),
            "imported_rows": len(codes),
            "imported_file": p.name,
        },
        "codes": codes,
    }
    DIR_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    global _dir_cached, _dir_mtime
    _dir_cached = None
    _dir_mtime = None
    return {"ok": True, "rows": len(codes), "path": str(DIR_PATH)}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        sys.stdout.write(
            "Bol HSN master (GST Portal directory, no scrape)\n"
            "  python -m app.hsn_gst search LED\n"
            "  python -m app.hsn_gst search 8528\n"
            "  python -m app.hsn_gst import /path/to/GSTN_HSN.csv\n"
        )
        return 0
    cmd = args[0]
    if cmd == "search":
        q = " ".join(args[1:])
        out = search(q)
        sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
        return 0
    if cmd == "import":
        if len(args) < 2:
            sys.stderr.write("usage: python -m app.hsn_gst import FILE.csv\n")
            return 2
        try:
            out = import_gstn_csv(args[1])
        except HsnImportError as e:
            sys.stderr.write(str(e) + "\n")
            return 1
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        return 0
    sys.stderr.write(f"unknown command: {cmd}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
