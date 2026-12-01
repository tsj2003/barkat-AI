"""58 mm slip copies stamped paise. Webhook never invents a payment."""
from __future__ import annotations

import hashlib
import hmac
import json

from app import accounts, db, extract, shop, slip, stamping
from app.settings import settings
from conftest import make_client


def _stamp_cash_bill():
    shop.update("Junia Electricals", upi_id="junia@oksbi")
    from app import kitab
    kitab.create_sku("Bag", unit="pcs", aliases=["bag"], last_rate=30, gst_rate=18)
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    return stamping.stamp(d.draft_id)


def test_slip_paise_match_stamped_bill():
    stamped = _stamp_cash_bill()
    view = slip.view(stamped.instrument_id)
    bill = stamping.get_bill(stamped.instrument_id)
    assert view.grand_total_paise == bill.grand_total_paise == stamped.grand_total_paise
    assert view.cgst_paise == bill.draft.totals.cgst_paise
    assert view.sgst_paise == bill.draft.totals.sgst_paise
    assert view.cgst_paise == view.sgst_paise
    assert (
        view.taxable_paise + view.cgst_paise + view.sgst_paise
        + view.igst_paise + view.round_off_paise
    ) == view.grand_total_paise
    raw = slip.encode(view).decode("ascii", "replace")
    assert stamped.number in raw
    assert "TOTAL" in raw
    assert view.payment_confirmed is False
    assert "am=" in view.upi_uri
    accounts.grant("9811199998", "1234", "junia")
    token = make_client().post(
        "/api/login", json={"phone": "9811199998", "pin": "1234"},
    ).json()["token"]
    authed = make_client(token)
    js = authed.get(f"/api/bills/{stamped.instrument_id}/slip.json")
    assert js.status_code == 200
    assert js.json()["grand_total_paise"] == stamped.grand_total_paise
    raw = authed.get(f"/api/bills/{stamped.instrument_id}/slip")
    assert raw.status_code == 200
    assert raw.headers["content-type"].startswith("application/octet-stream")
    assert stamped.number.encode() in raw.content


def test_webhook_off_and_bad_signature_do_not_pay():
    stamped = _stamp_cash_bill()
    view = slip.view(stamped.instrument_id)
    assert view.payment_status == "pending"
    c = make_client()
    off = c.post("/api/payments/webhook", content=b"{}")
    assert off.status_code == 503
    assert slip.view(stamped.instrument_id).payment_confirmed is False

    settings.payment_webhook_secret = "test-secret"
    settings.payment_provider = "razorpay"
    try:
        body = json.dumps({
            "payload": {"payment": {"entity": {
                "id": "pay_bad",
                "amount": view.grand_total_paise,
                "status": "captured",
                "notes": {
                    "shop_slug": shop.current()["slug"],
                    "bill_number": stamped.number,
                },
            }}},
        }).encode()
        bad = c.post(
            "/api/payments/webhook",
            content=body,
            headers={"X-Razorpay-Signature": "nope"},
        )
        assert bad.status_code == 401
        assert slip.view(stamped.instrument_id).payment_status == "pending"
    finally:
        settings.payment_webhook_secret = ""
        settings.payment_provider = ""


def test_webhook_matching_amount_marks_paid_only():
    stamped = _stamp_cash_bill()
    view = slip.view(stamped.instrument_id)
    slug = shop.current()["slug"]
    # signup books live under shops_dir; legacy junia uses database_path.
    # book_path looks up shops. Register this book's path if needed.
    path = db.get_conn().execute("PRAGMA database_list").fetchone()
    # The test client uses the process book already set by conftest.
    accounts.grant("9811199998", "1234", slug or "junia")
    settings.payment_webhook_secret = "test-secret"
    settings.payment_provider = "razorpay"
    try:
        def post(amount: int, ref: str):
            body = json.dumps({
                "payload": {"payment": {"entity": {
                    "id": ref,
                    "amount": amount,
                    "status": "captured",
                    "notes": {"shop_slug": slug or "junia", "bill_number": stamped.number},
                }}},
            }).encode()
            sig = hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
            return make_client().post(
                "/api/payments/webhook",
                content=body,
                headers={"X-Razorpay-Signature": sig},
            )

        wrong = post(view.grand_total_paise + 1, "pay_wrong")
        assert wrong.status_code == 200, wrong.text
        assert wrong.json()["paid"] is False
        assert wrong.json()["status"] == "unknown", wrong.json()
        assert slip.view(stamped.instrument_id).payment_status == "unknown"

        # Reset unknown back to pending so a correct capture can still pay.
        db.get_conn().execute(
            "UPDATE payment_intents SET status = 'pending' WHERE bill_number = ?",
            (stamped.number,),
        )
        db.get_conn().commit()
        ok = post(view.grand_total_paise, "pay_ok")
        assert ok.status_code == 200
        assert ok.json()["paid"] is True
        assert slip.view(stamped.instrument_id).payment_confirmed is True
    finally:
        settings.payment_webhook_secret = ""
        settings.payment_provider = ""
    del path
