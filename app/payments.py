"""UPI collect intents. A slip QR is not a receipt.

`paid` is written only after a verified provider webhook whose amount
matches the stamped bill. A timeout or a bad signature leaves the intent
pending or unknown — never paid.
"""
from __future__ import annotations

import hashlib
import hmac

from app import accounts, db
from app.settings import settings


def webhook_enabled() -> bool:
    return bool((settings.payment_webhook_secret or "").strip())


def ensure_pending(instrument_id: int, bill_number: str, shop_slug: str,
                   amount_paise: int, upi_uri: str) -> str:
    """Return the current status. Does not flip a pending row to paid."""
    conn = db.get_conn()
    row = conn.execute(
        "SELECT status FROM payment_intents WHERE instrument_id = ?"
        " ORDER BY id DESC LIMIT 1",
        (instrument_id,),
    ).fetchone()
    if row is not None:
        return row["status"]
    conn.execute(
        "INSERT INTO payment_intents (instrument_id, bill_number, shop_slug,"
        " amount_paise, upi_uri, provider, status)"
        " VALUES (?, ?, ?, ?, ?, ?, 'pending')",
        (instrument_id, bill_number, shop_slug, amount_paise, upi_uri,
         settings.payment_provider or ""),
    )
    conn.commit()
    return "pending"


def status_for(instrument_id: int) -> str:
    row = db.get_conn().execute(
        "SELECT status FROM payment_intents WHERE instrument_id = ?"
        " ORDER BY id DESC LIMIT 1",
        (instrument_id,),
    ).fetchone()
    return row["status"] if row else "none"


def verify_signature(raw: bytes, header: str | None, *, kind: str) -> bool:
    secret = (settings.payment_webhook_secret or "").strip()
    if not secret or not header:
        return False
    digest = hmac.new(secret.encode(), raw, hashlib.sha256)
    if kind == "cashfree":
        import base64
        expected = base64.b64encode(digest.digest()).decode()
    else:
        expected = digest.hexdigest()
    return hmac.compare_digest(expected, header.strip())


def parse_captured(payload: dict, provider: str) -> tuple[str, str, int, str] | None:
    """Pull shop, bill, paise, and provider id. None means do not touch status."""
    if provider == "cashfree":
        data = payload.get("data") or {}
        order = data.get("order") or {}
        tags = order.get("order_tags") or {}
        payment = data.get("payment") or {}
        ok = (
            payload.get("type") == "PAYMENT_SUCCESS_WEBHOOK"
            or payment.get("payment_status") == "SUCCESS"
        )
        if not ok:
            return None
        try:
            amount = int(round(float(order.get("order_amount") or 0) * 100))
        except (TypeError, ValueError):
            return None
        slug = str(tags.get("shop_slug") or "")
        number = str(tags.get("bill_number") or "")
        ref = str(payment.get("cf_payment_id") or order.get("order_id") or "")
    else:
        entity = (
            (payload.get("payload") or {}).get("payment") or {}
        ).get("entity") or {}
        if entity.get("status") not in ("captured", "authorized"):
            return None
        notes = entity.get("notes") or {}
        try:
            amount = int(entity.get("amount") or 0)
        except (TypeError, ValueError):
            return None
        slug = str(notes.get("shop_slug") or "")
        number = str(notes.get("bill_number") or "")
        ref = str(entity.get("id") or "")
    if not slug or not number or amount <= 0:
        return None
    return slug, number, amount, ref


def apply_captured(shop_slug: str, bill_number: str, amount_paise: int,
                   provider_ref: str) -> str:
    """Match amount to the intent. Mismatch -> unknown. Match -> paid."""
    path = accounts.book_path(shop_slug)
    if not path:
        return "unknown"
    tok = db.set_book(path)
    try:
        conn = db.get_conn()
        row = conn.execute(
            "SELECT id, amount_paise, status FROM payment_intents"
            " WHERE bill_number = ? AND shop_slug = ?"
            " ORDER BY id DESC LIMIT 1",
            (bill_number, shop_slug),
        ).fetchone()
        if row is None:
            return "unknown"
        if row["status"] == "paid":
            return "paid"
        if int(row["amount_paise"]) != int(amount_paise):
            conn.execute(
                "UPDATE payment_intents SET status = 'unknown',"
                " provider_ref = ? WHERE id = ?",
                (provider_ref, row["id"]),
            )
            conn.commit()
            return "unknown"
        conn.execute(
            "UPDATE payment_intents SET status = 'paid', provider_ref = ?"
            " WHERE id = ?",
            (provider_ref, row["id"]),
        )
        conn.commit()
        return "paid"
    finally:
        db.reset_book(tok)
