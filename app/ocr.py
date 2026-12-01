"""OCR + paste — carton ka text, deterministic nikaal.

Religion (RESEARCH.md §13): OCR PROPOSE karta hai, checksum jaanchta hai,
insaan HAAN dabata hai. "100% OCR" jhooth hai — golden-path test hi
operational 100% hai. LLM kabhi serial invent nahi karta; jo raw_text me
nahi wo drop.

Default engine: RapidOCR (Apache-2.0, ONNX, CPU, offline). Missing engine
= plug OFF — paste-path hamesha chalta hai (STT jaisa hi pattern).
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_SERIAL_LABEL = re.compile(
    # (?<![A-Za-z]) so "HSN" never matches as "SN"
    r"(?<![A-Za-z])(?:S/?N|SN|SR|SERIAL|IMEI|CL\s*NO\.?)\s*[:#\-]?\s*"
    r"([A-Za-z0-9/\-]{4,})",
    re.IGNORECASE)
_BATCH_LABEL = re.compile(
    r"(?:BATCH|LOT|B\.?NO\.?|B\.?N)\s*[:#\-]?\s*([A-Za-z0-9/\-]{1,24})",
    re.IGNORECASE)
_MODEL_LABEL = re.compile(
    r"(?:MODEL|MODEL\s*NO\.?|MDL)\s*[:#\-]?\s*([A-Za-z0-9\-]{2,24})",
    re.IGNORECASE)
_BRAND_LABEL = re.compile(
    r"(?:BRAND|COMPANY|MFD\.?\s*BY|MKT\.?\s*BY)\s*[:#\-]?\s*([A-Za-z0-9 .]{2,30})",
    re.IGNORECASE)
_DATE_LABEL = re.compile(
    r"(MFG|MFD|MFG\.?DATE|EXP|EXPY|EXPIRY|BEST\s*BEFORE|USE\s*BY)\s*[:#\-]?\s*"
    r"([0-9]{1,4}[./\-][0-9]{1,2}[./\-][0-9]{2,4}|[0-9]{2}[./-][0-9]{4})",
    re.IGNORECASE)
_BARE_CODE = re.compile(r"^[A-Za-z0-9/\-]{5,40}$")
_QTY_LABEL = re.compile(
    r"(?:QTY|QTY\.?|NET\s*QTY|QUANTITY)\s*[:#\-x]?\s*(\d{1,6})", re.IGNORECASE)
# HSN sirf USI line par, label ke turant baad, 4/6/8 digit (GST heading).
# `\s` newline nahi — warna "HSN/SAC" column ke neeche amount/pincode
# (10000, 110006, 2026) fake HSN ban jaate the.
_HSN_LINE = re.compile(
    r"(?:HSN\s*/\s*SAC|HSN/?SAC|H\.S\.N\.?|HSN)"
    r"(?:\s*CODE)?"
    r"\s*[:#\-]?\s*"
    r"(\d{4}|\d{6}|\d{8})"
    r"(?!\d)",
    re.IGNORECASE,
)


def ean13_ok(digits: str) -> bool:
    """GS1 mod-10: check digit (rightmost) weight 1, uske baad 3,1,3,1…;
    poore 13 ka sum % 10 == 0."""
    d = [int(c) for c in digits]
    if len(d) != 13:
        return False
    total = sum(v * (1 if (i % 2) == 0 else 3)
                for i, v in enumerate(reversed(d)))
    return total % 10 == 0


def _norm_date(raw: str) -> str:
    """DD/MM/YYYY, DD-MM-YY, MM/YYYY ko ISO me; samajh na aaye to waisa hi."""
    raw = raw.strip()
    m = re.fullmatch(r"(\d{1,2})[./\-](\d{1,2})[./\-](\d{2,4})", raw)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
        return raw
    m = re.fullmatch(r"(\d{1,2})[./\-](\d{4})", raw)     # MM/YYYY (mahina)
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{m.group(2)}-{int(m.group(1)):02d}-01"
    return raw


def _is_year(code: str) -> bool:
    return len(code) == 4 and 1900 <= int(code) <= 2099


def explicit_hsn(raw: str) -> str:
    """Carton/bill par 'HSN: 8536' — column header + agla number nahi."""
    for line in (raw or "").splitlines():
        m = _HSN_LINE.search(line)
        if m and not _is_year(m.group(1)):
            return m.group(1)
    return ""


_BILL_HINT = re.compile(
    r"tax\s*invoice|gstin\s*[:#]?\s*\d{2}[a-z]{5}"
    r"|invoice\s*(?:no|number|#)"
    r"|bill\s*(?:no|number|#)"
    r"|taxable\s*value|\bcgst\b|\bsgst\b",
    re.IGNORECASE)
_SKIP_BILL_LINE = re.compile(
    r"invoice|gstin|taxable|cgst|sgst|igst|\bhsn\b|\bsac\b|"
    r"bill\s*no|party|address|phone|authorised|signature|rupees|"
    r"round|grand|sub\s*total|\bamount\b|\brate\b|description|"
    r"buyer|seller|place of supply|pincode|\bpin\b|e-?way|"
    r"\birn\b|\back\b|\bqr\b|original|duplicate|triplicate|"
    r"\btotal\b|\bdate\b|state code|reverse charge",
    re.IGNORECASE)
_UNIT_TAIL = r"(?:pcs|pkt|tin|bag|kg|ltr|ltrs?|nos|no\.?s?|qty|sheets?|piece|pkt)?"
_TAIL_QTY = re.compile(
    rf"^(.{{2,48}}?)\s+(\d{{1,5}}(?:\.\d+)?)\s*{_UNIT_TAIL}\s*$",
    re.IGNORECASE)
_QTY_X_NAME = re.compile(
    rf"^(\d{{1,5}}(?:\.\d+)?)\s*[x×]\s+(.{{2,48}})\s*$",
    re.IGNORECASE)
_NUM_ROW = re.compile(
    rf"^\d{{1,3}}\s+(.+?)\s+(\d{{1,5}}(?:\.\d+)?)\s+{_UNIT_TAIL}\b",
    re.IGNORECASE)
_GSTIN_BODY = re.compile(
    r"\b([0-9]{2}[A-Za-z]{5}[0-9]{4}[A-Za-z][0-9A-Za-z]Z[0-9A-Za-z])\b")
_INV_NO = re.compile(
    r"(?:invoice|bill)\s*(?:no\.?|num(?:ber)?|#)\s*[:.\-]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9\-/]{0,22})",
    re.IGNORECASE)
_INV_DATE = re.compile(
    r"(?:invoice\s*)?date\s*[:.\-]?\s*"
    r"(\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4})",
    re.IGNORECASE)
_TRAIL_NUM = re.compile(r"^\d+(?:\.\d+)?$")


def looks_like_bill(raw: str) -> bool:
    return bool(_BILL_HINT.search(raw or ""))


def _plausible_qty(q: float, raw_num: str) -> bool:
    if q <= 0 or q > 9999:
        return False
    if raw_num.endswith(".00") and q >= 50:
        return False                       # 150.00 = amount, qty nahi
    if q == int(q) and 1900 <= q <= 2100:
        return False                       # year
    return True


def _looks_hsn(token: str) -> bool:
    if not token.isdigit() or len(token) not in (4, 6, 8):
        return False
    return not _is_year(token)


def bill_header(raw: str) -> dict:
    """Upar wala block: GSTIN, invoice no, date, supplier naam. Invent nahi."""
    text = raw or ""
    out = {"supplier_gstin": "", "invoice_no": "", "invoice_date": "",
           "supplier_name": ""}
    g = _GSTIN_BODY.search(text)
    if g:
        out["supplier_gstin"] = g.group(1).upper()
    n = _INV_NO.search(text)
    if n:
        out["invoice_no"] = n.group(1).strip()
    d = _INV_DATE.search(text)
    if d:
        out["invoice_date"] = _norm_date(d.group(1))
    for line in text.splitlines()[:14]:
        l = line.strip()
        if len(l) < 3 or _SKIP_BILL_LINE.search(l) or _GSTIN_BODY.search(l):
            continue
        if _TRAIL_NUM.match(l):
            continue
        if not any(ch.isalpha() for ch in l):
            continue
        # item rows (qty at end) supplier nahi
        words = l.split()
        if words and _TRAIL_NUM.match(words[-1]) and len(words) >= 2:
            continue
        out["supplier_name"] = re.sub(r"\s+", " ", l)[:80]
        break
    return out


def _priced_from_trail(name: str, nums: list[str]) -> dict | None:
    """Bill row ke trailing numbers: qty | hsn+qty | qty+rate+amt | hsn+qty+rate+amt.
    Rate tabhi jab qty × rate ≈ amount line par likha ho — ghadna nahi."""
    if not nums or not name:
        return None
    hsn = ""
    vals = list(nums)
    if vals and _looks_hsn(vals[0]):
        hsn = vals.pop(0)
    if len(vals) >= 3:
        qty, rate, amt = float(vals[0]), float(vals[1]), float(vals[2])
        if _plausible_qty(qty, vals[0]) and rate > 0:
            expect = qty * rate
            if abs(expect - amt) <= max(1.0, 0.02 * amt):
                return {"raw_name": name[:60], "qty": qty, "hsn": hsn,
                        "rate": rate}
    if len(vals) == 1 and _plausible_qty(float(vals[0]), vals[0]):
        return {"raw_name": name[:60], "qty": float(vals[0]), "hsn": hsn,
                "rate": None}
    if len(vals) == 2 and hsn and _plausible_qty(float(vals[0]), vals[0]):
        return {"raw_name": name[:60], "qty": float(vals[0]), "hsn": hsn,
                "rate": None}
    return None


def bill_item_lines(raw: str) -> list[dict]:
    """Supplier TAX INVOICE se name + qty + (rate jab line par ho).
    Carton label par khali list. OCR propose karta hai — HAAN ke bina stock nahi hilta."""
    if not looks_like_bill(raw or ""):
        return []
    items: list[dict] = []
    seen: set[str] = set()
    for line in (raw or "").splitlines():
        l = line.strip()
        if len(l) < 3 or _SKIP_BILL_LINE.search(l):
            continue
        name, qty, qraw = "", 0.0, ""
        hsn, rate = "", None
        words = l.split()
        trail: list[str] = []
        while words and _TRAIL_NUM.match(words[-1]):
            trail.append(words.pop())
        trail.reverse()
        named = re.sub(r"\s+", " ", " ".join(words)).strip(" —–-")
        priced = _priced_from_trail(named, trail) if trail and named else None
        if priced:
            name, qty = priced["raw_name"], priced["qty"]
            qraw = str(int(qty) if qty == int(qty) else qty)
            hsn, rate = priced.get("hsn") or "", priced.get("rate")
        else:
            m = _QTY_X_NAME.match(l)
            if m:
                qty, name, qraw = float(m.group(1)), m.group(2).strip(), m.group(1)
            else:
                m = _NUM_ROW.match(l)
                if m:
                    name, qty, qraw = m.group(1).strip(" —–-\t"), float(m.group(2)), m.group(2)
                else:
                    m = _TAIL_QTY.match(l)
                    if m and any(ch.isalpha() for ch in m.group(1)):
                        name, qty, qraw = m.group(1).strip(), float(m.group(2)), m.group(2)
            name = re.sub(r"\s+", " ", name).strip(" —–-")
        key = name.lower()
        if not name or key in seen or not any(ch.isalpha() for ch in name):
            continue
        if not _plausible_qty(qty, qraw):
            continue
        seen.add(key)
        row = {"raw_name": name[:60], "qty": qty, "hsn": hsn}
        if rate is not None:
            row["rate"] = rate
        items.append(row)
    return items


def paste_extract(text: str) -> dict:
    """WhatsApp-copy ya OCR lines → structured fields. SIRF jo likha hai."""
    raw = text or ""
    fields: dict = {"raw_text": raw, "serials": [], "batch_code": "",
                    "expiry": "", "mfg": "", "ean": "", "model": "",
                    "brand": "", "qty": 0.0, "raw_name": "", "hsn": ""}

    for m in _SERIAL_LABEL.finditer(raw):
        fields["serials"].append(m.group(1).strip())
    for m in _BATCH_LABEL.finditer(raw):
        if not fields["batch_code"]:
            fields["batch_code"] = m.group(1).strip()
    for m in _MODEL_LABEL.finditer(raw):
        if not fields["model"]:
            fields["model"] = m.group(1).strip()
    for m in _BRAND_LABEL.finditer(raw):
        if not fields["brand"]:
            fields["brand"] = m.group(1).strip().rstrip(".,")
    for m in _DATE_LABEL.finditer(raw):
        tag, val = m.group(1).upper(), _norm_date(m.group(2))
        if tag.startswith(("EXP", "BEST", "USE")) and not fields["expiry"]:
            fields["expiry"] = val
        elif tag.startswith(("MFG", "MFD")) and not fields["mfg"]:
            fields["mfg"] = val
    for m in _QTY_LABEL.finditer(raw):
        fields["qty"] = fields["qty"] or float(m.group(1))
    fields["hsn"] = explicit_hsn(raw)

    for m in re.finditer(r"(?<!\d)(\d{13})(?!\d)", raw):
        if ean13_ok(m.group(1)):
            fields["ean"] = m.group(1)
            break

    # paste of many serials: ek line = ek code (akshar+ank dono ho to)
    for line in raw.splitlines():
        code = line.strip()
        if _BARE_CODE.match(code) and any(c.isdigit() for c in code) \
                and any(c.isalpha() for c in code):
            if code not in fields["serials"]:
                fields["serials"].append(code)

    # raw_name guess: sabse lambi label-free line (naam aksar akela chapta hai)
    best = ""
    for line in raw.splitlines():
        l = line.strip()
        if len(l) > len(best) and not _SERIAL_LABEL.search(l) \
                and not _BATCH_LABEL.search(l) and not _DATE_LABEL.search(l) \
                and not _MODEL_LABEL.search(l) and not _BRAND_LABEL.search(l) \
                and not _QTY_LABEL.search(l) and not _HSN_LINE.search(l) \
                and not _BARE_CODE.match(l):
            best = l
    fields["raw_name"] = best[:60]

    items = bill_item_lines(raw)
    if items:
        fields["lines"] = items
        fields["raw_name"] = items[0]["raw_name"][:60]
        if not fields["qty"]:
            fields["qty"] = float(items[0]["qty"])
        if items[0].get("hsn") and not fields["hsn"]:
            fields["hsn"] = items[0]["hsn"]
    if looks_like_bill(raw):
        fields.update({k: v for k, v in bill_header(raw).items() if v})
    return fields


_ocr = None


def _engine():
    """RapidOCR ek baar load — missing ho to RuntimeError (plug OFF)."""
    global _ocr
    if _ocr is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as e:
            raise RuntimeError(
                "ocr plug off — engine nahi hai; paste karo") from e
        _ocr = RapidOCR()
    return _ocr


def _prep_ocr_image(image_bytes: bytes):
    """Upscale tiny snaps + light contrast so RapidOCR reads phone photos better."""
    import io

    from PIL import Image, ImageEnhance, ImageOps

    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    long_edge = max(w, h)
    try:
        resample = Image.Resampling.LANCZOS
    except AttributeError:  # Pillow < 9
        resample = Image.LANCZOS  # type: ignore[attr-defined]
    if long_edge < 1200:
        scale = 1200 / long_edge
        img = img.resize((int(w * scale), int(h * scale)), resample)
    elif long_edge > 2800:
        scale = 2800 / long_edge
        img = img.resize((int(w * scale), int(h * scale)), resample)
    img = ImageOps.autocontrast(img, cutoff=1)
    img = ImageEnhance.Contrast(img).enhance(1.35)
    img = ImageEnhance.Sharpness(img).enhance(1.2)
    return img


def _vision_useful(fields: dict) -> bool:
    if not isinstance(fields, dict):
        return False
    if fields.get("lines"):
        return True
    if str(fields.get("raw_name") or "").strip():
        return True
    if fields.get("serials"):
        return True
    if str(fields.get("ean") or fields.get("barcode") or "").strip():
        return True
    return False


def read_photo(image_bytes: bytes) -> tuple[dict, str, list[str]]:
    """Sarvam Document AI first. Local RapidOCR when Sarvam is off or fails.

    `fields["reader"]` is `sarvam` or `local` so the counter can say which
    one actually read the photo. A failed Sarvam call never invents rows.
    """
    vision = None
    try:
        from app.providers.sarvam_vision import extract_stock_photo
        vision = extract_stock_photo(image_bytes)
    except Exception:  # noqa: BLE001 — photo path must still open
        vision = None
    if vision and _vision_useful(vision.get("fields") or {}):
        fields = dict(vision["fields"])
        fields["reader"] = "sarvam"
        return fields, vision.get("raw") or "", list(vision.get("uncertain") or [])
    fields, raw = ocr_extract(image_bytes)
    fields = dict(fields)
    fields["reader"] = "local"
    if fields.get("lines") and fields.get("kind") not in ("bill", "product"):
        fields["kind"] = "bill"
    return fields, raw, []


def _qty_text(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        text = value.strip()
    else:
        try:
            dec = Decimal(str(value))
        except InvalidOperation:
            return ""
        if not dec.is_finite() or dec <= 0 or dec > Decimal("9999"):
            return ""
        text = format(dec, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
    if not re.fullmatch(r"\d{1,4}(\.\d{1,3})?", text or ""):
        return ""
    if Decimal(text) <= 0:
        return ""
    return text


def _rate_paise(value) -> int | None:
    """Rupees on the page → integer paise. Float is not the stored money."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        from app import gst
        paise = gst.to_paise(value)
    except (InvalidOperation, ValueError, ArithmeticError):
        return None
    if not isinstance(paise, int) or isinstance(paise, bool):
        return None
    if paise <= 0 or paise > 10_000_000_00:
        return None
    return paise


def _hsn_text(value) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) not in (4, 6, 8):
        return ""
    if len(digits) == 4 and 1900 <= int(digits) <= 2099:
        return ""
    return digits


def _barcode_text(value) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) not in (8, 12, 13):
        return ""
    return digits


def _photo_name(value) -> str:
    name = re.sub(r"\s+", " ", str(value or "")).strip(" —–-")[:60]
    if len(name) < 2 or not any(ch.isalpha() for ch in name):
        return ""
    return name


_UNSURE_KEY = {
    "product_name": "name",
    "raw_name": "name",
    "name": "name",
    "qty": "qty",
    "rate": "rate",
    "hsn": "hsn",
    "barcode": "barcode",
    "ean": "barcode",
}


def _one_photo_line(row: dict, unsure: list[str]) -> dict | None:
    name = _photo_name(row.get("raw_name") or row.get("name") or row.get("product_name"))
    if not name:
        return None
    flags = []
    for key in unsure or []:
        mapped = _UNSURE_KEY.get(str(key), "")
        if mapped and mapped not in flags:
            flags.append(mapped)
    serials = []
    for bit in row.get("serials") or []:
        token = str(bit or "").strip()
        if 4 <= len(token) <= 40 and token not in serials:
            serials.append(token)
    given = row.get("rate_paise")
    if isinstance(given, int) and not isinstance(given, bool) and given > 0:
        rate_paise = given
    else:
        rate_paise = _rate_paise(row.get("rate"))
    return {
        "name": name,
        "qty": _qty_text(row.get("qty")),
        "rate_paise": rate_paise,
        "hsn": _hsn_text(row.get("hsn")),
        "barcode": _barcode_text(row.get("barcode") or row.get("ean")),
        "unit": (str(row.get("unit") or "pcs").strip() or "pcs")[:12],
        "serials": serials[:40],
        "batch_code": str(row.get("batch_code") or row.get("batch") or "").strip()[:24],
        "uncertain": flags,
    }


def present_photo(fields: dict, raw: str, uncertain: list[str] | None = None) -> dict:
    """Untrusted reader output → draft lines. Does not move stock.

    A line exists only when the reader returned a name. Money is integer paise.
    """
    fields = fields or {}
    shared = list(uncertain or [])
    lines: list[dict] = []
    seen: set[str] = set()
    src = fields.get("lines") if isinstance(fields.get("lines"), list) else []
    if src:
        for row in src:
            if not isinstance(row, dict):
                continue
            built = _one_photo_line(row, list(row.get("uncertain") or []))
            if not built or built["name"].lower() in seen:
                continue
            seen.add(built["name"].lower())
            lines.append(built)
        kind = "bill"
    else:
        built = _one_photo_line(
            {
                "raw_name": fields.get("raw_name"),
                "qty": fields.get("qty"),
                "rate": fields.get("rate"),
                "hsn": fields.get("hsn"),
                "barcode": fields.get("ean") or fields.get("barcode"),
                "unit": fields.get("unit") or "pcs",
                "serials": fields.get("serials") or [],
                "batch_code": fields.get("batch_code") or "",
            },
            shared,
        )
        if built:
            lines.append(built)
        kind = "bill" if looks_like_bill(raw or "") else "product"
    if fields.get("kind") in ("bill", "product") and not src:
        kind = fields["kind"]
    reader = fields.get("reader") if fields.get("reader") in ("sarvam", "local") else "local"
    return {"reader": reader, "kind": kind, "lines": lines, "raw": raw or ""}


def ocr_extract(image_bytes: bytes) -> tuple[dict, str]:
    """Image → raw text → wahi paste_extract. Engine absent = plug OFF."""
    engine = _engine()
    import numpy as np

    img = _prep_ocr_image(image_bytes)
    result, _ = engine(np.array(img))
    lines = [item[1] for item in (result or []) if item and len(item) > 1]
    raw = "\n".join(str(l) for l in lines)
    # Empty first pass: try a harder contrast pass (dull phone snaps).
    if not raw.strip():
        from PIL import ImageEnhance, ImageOps
        hard = ImageOps.autocontrast(img, cutoff=0)
        hard = ImageEnhance.Contrast(hard).enhance(1.8)
        hard = ImageEnhance.Sharpness(hard).enhance(1.5)
        result2, _ = engine(np.array(hard))
        lines = [item[1] for item in (result2 or []) if item and len(item) > 1]
        raw = "\n".join(str(l) for l in lines)
    return paste_extract(raw), raw
