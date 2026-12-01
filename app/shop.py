"""दुकान — shop identity is DATA, one row, id=1.

Junia is the seed, not the limit: any dukaan overwrites name/city/GSTIN/
prefix here and every stamp, PDF, and GST split follows. No second row,
no company wizard — one Bol, one sqlite, one dukaan.
"""
from __future__ import annotations

import json
from pathlib import Path

from app import db

MEDIA_ROOT = Path(__file__).resolve().parent.parent / "data" / "shop_media"
MAX_IMG_BYTES = 2_000_000

TRADES = ("general", "kirana", "electronics", "medical", "plywood")

# Columns we merge on update. Omitted kwargs keep the live row — so a logo
# upload cannot blank UPI, and a Shop-room save cannot wipe logo/QR paths.
_FIELDS = (
    "legal_name", "city", "gstin", "phone", "state_code", "invoice_prefix",
    "upi_id", "trade", "trade_name", "owner_name", "address1", "address2",
    "pincode", "email", "pan", "tax_inclusive", "default_gst",
    "fy_start_month", "logo_path", "upi_qr_path",
    "invoice_paper", "bank_name", "bank_account_name", "bank_account_no",
    "bank_account_type", "bank_ifsc", "invoice_terms",
)

PAPERS = ("a4_classic", "thermal_3inch")
# Indian bank / invoice abbreviations (SBI: CA Current, SB Savings Bank, CC Cash Credit)
ACCOUNT_TYPES = ("ca", "cc", "sb")


def normalize_account_type(raw: str | None) -> str:
    """Map CA / CC / SB (and older Current/Savings words) to stored codes."""
    t = (raw or "").strip().lower()
    t = t.replace(".", "").replace(" ", "").replace("_", "").replace("/", "")
    if t in ("ca", "current", "currentac", "currentaccount", "caccount"):
        return "ca"
    if t in ("cc", "cashcredit", "ccac", "cashcreditaccount"):
        return "cc"
    if t in ("sb", "sba", "sbac", "savings", "saving", "savingsbank",
             "savingbank", "savingsaccount"):
        return "sb"
    return ""


class MediaError(Exception):
    """png/jpg upload refused — HTTP layer maps this to 400/413."""

    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def current(conn=None):
    conn = conn or db.get_conn()
    return conn.execute("SELECT * FROM shop WHERE id = 1").fetchone()


def state_code(conn=None) -> str:
    row = current(conn)
    return (row["state_code"] or "07") if row else "07"


def _as_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


def has_pay_qr(row=None) -> bool:
    """Bill par scan-karo: personal UPI ID *ya* business QR photo."""
    row = row if row is not None else current()
    if row is None:
        return False
    if (row["upi_id"] or "").strip():
        return True
    keys = row.keys()
    if "upi_qr_path" not in keys:
        return False
    path = (row["upi_qr_path"] or "").strip()
    return bool(path and Path(path).exists())


def update(legal_name: str | None = None, *,
           city: str | None = None, gstin: str | None = None,
           phone: str | None = None, state_code: str | None = None,
           invoice_prefix: str | None = None, upi_id: str | None = None,
           trade: str | None = None, trade_name: str | None = None,
           owner_name: str | None = None, address1: str | None = None,
           address2: str | None = None, pincode: str | None = None,
           email: str | None = None, pan: str | None = None,
           tax_inclusive: bool | None = None, default_gst: float | None = None,
           fy_start_month: int | None = None, logo_path: str | None = None,
           upi_qr_path: str | None = None,
           invoice_paper: str | None = None,
           bank_name: str | None = None,
           bank_account_name: str | None = None,
           bank_account_no: str | None = None,
           bank_account_type: str | None = None,
           bank_ifsc: str | None = None,
           invoice_terms: str | None = None) -> dict:
    row = current()
    if row is None:
        raise RuntimeError("dukaan row nahi mili")
    d = _as_dict(row)
    incoming = {
        "legal_name": legal_name, "city": city, "gstin": gstin, "phone": phone,
        "state_code": state_code, "invoice_prefix": invoice_prefix,
        "upi_id": upi_id, "trade": trade, "trade_name": trade_name,
        "owner_name": owner_name, "address1": address1, "address2": address2,
        "pincode": pincode, "email": email, "pan": pan,
        "tax_inclusive": tax_inclusive, "default_gst": default_gst,
        "fy_start_month": fy_start_month, "logo_path": logo_path,
        "upi_qr_path": upi_qr_path,
        "invoice_paper": invoice_paper,
        "bank_name": bank_name, "bank_account_name": bank_account_name,
        "bank_account_no": bank_account_no,
        "bank_account_type": bank_account_type,
        "bank_ifsc": bank_ifsc,
        "invoice_terms": invoice_terms,
    }
    for key, val in incoming.items():
        if val is None or key not in d:
            continue
        if key == "trade":
            t = str(val).strip().lower()
            d[key] = t if t in TRADES else "general"
        elif key == "invoice_paper":
            p = str(val).strip().lower()
            d[key] = p if p in PAPERS else "a4_classic"
        elif key == "bank_account_type":
            d[key] = normalize_account_type(str(val))
        elif key == "invoice_prefix":
            d[key] = (str(val).strip().upper() or "BOL")
        elif key == "state_code":
            d[key] = (str(val).strip() or "07")
        elif key == "tax_inclusive":
            d[key] = 1 if val else 0
        elif key == "default_gst":
            d[key] = float(val if val is not None else 18)
        elif key == "fy_start_month":
            d[key] = int(val)
        elif isinstance(val, str):
            d[key] = val.strip()
        else:
            d[key] = val

    cols = [c for c in _FIELDS if c in d]
    with db.tx() as c:
        c.execute(
            "UPDATE shop SET " + ", ".join(f"{c} = ?" for c in cols)
            + " WHERE id = 1",
            tuple(d[c] for c in cols),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('shop_updated', 'shop', 1, ?)",
            (json.dumps({"legal_name": d.get("legal_name"),
                         "invoice_prefix": d.get("invoice_prefix"),
                         "invoice_paper": d.get("invoice_paper")},
                        ensure_ascii=False),),
        )
    return dict(current())


def save_media(kind: str, data: bytes, slug: str) -> str:
    """logo | upi_qr → data/shop_media/<slug>/, then patch the shop row."""
    if kind not in ("logo", "upi_qr"):
        raise MediaError("aisi file nahi")
    if not data:
        raise MediaError("khaali file")
    if len(data) > MAX_IMG_BYTES:
        raise MediaError("photo 2MB se chhota rakho", status=413)
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        ext = "png"
    elif data[:2] == b"\xff\xd8":
        ext = "jpg"
    else:
        raise MediaError("png ya jpg do")
    slug = (slug or "x").strip() or "x"
    folder = MEDIA_ROOT / slug
    folder.mkdir(parents=True, exist_ok=True)
    path = (folder / f"{kind}.{ext}").resolve()
    for old in folder.glob(f"{kind}.*"):
        if old.resolve() != path:
            old.unlink(missing_ok=True)
    path.write_bytes(data)
    col = "logo_path" if kind == "logo" else "upi_qr_path"
    update(**{col: str(path)})
    return str(path)
