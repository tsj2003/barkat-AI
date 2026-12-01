# BOL architecture audit

Date: 2026-09-01. Source of truth: `CLAUDE.md` (shop OS + SaaS + GSP + live IRP/EWB in this repo).

This file is an intermediate snapshot, not a stop.

## What exists

| Layer | Today |
|---|---|
| Runtime | FastAPI (`app/main.py`), one-page pad `web/counter.html`, port 8787 |
| Shop book | SQLite per dukaan (`data/shops/{slug}.db`), migrations in `app/migrations.py` |
| Doorkeeper | `app/accounts.py` — phone+PIN, HMAC token, one book per login |
| Counter loop | speak/type → `rule_parser` → draft → HAAN `stamping.py` |
| GST / money | `app/gst.py`, integer paise |
| Stock / khata | `app/stock.py`, `app/khata.py` |
| PDF / UPI | `app/pdf.py` — UPI QR ≠ government QR |
| e-Invoice JSON | `app/sarkar.py` unsigned pack; no top-level `IRN` |
| Compliance plane | `app/compliance/*` — vault AES-GCM, jobs, onboarding, NIC adapter |
| Isolation | Two phones never share a sqlite file (`tests/test_auth_shops.py`) |

## Mapping to CLAUDE hierarchy

```
Tenant     → accounts shop slug (doorkeeper)
Business   → shop row inside that book
Branch     → single counter (no godown split yet)
GSTIN      → shop.gstin + gst_registrations (v13)
Users/RBAC → shop_users.role on accounts.db
Plan       → subscriptions.plan on accounts.db
```

Browser never chooses the book: token → slug → `db.set_book`.

## Live IRP

Adapter: `app/compliance/nic.py`. Contract: `docs/IRP_CONTRACT.md`.

Empty `.env` still boots. HAAN never waits on IRP. SUCCESS only if
provider JSON has `Irn`. Timeout → UNKNOWN → lookup, never duplicate Generate.

## Still thin (not stubbed as success)

- Extra branches / godowns as first-class rooms
- Full ERP P&L / balance sheet
- IRIS taxpayer OTP HTTP — only if `IRP_OTP_SEND_URL` is set (NIC OTP is portal-side)
- EWB HTTP — only if `IRP_EWB_PATH` is set
- KMS envelope beyond app-level AES-GCM + `COMPLIANCE_KEY`
- Postgres / Redis — optional `DATABASE_URL` (Flexible Server later) + `REDIS_URL` cache; SQLite files remain the offline/default book. See `docs/DATABASE.md`.

## Non-negotiables held

No fake IRN / Ack / signed QR / EWB. No IRP secrets in the pad.
AI is not financial truth. HAAN is required to stamp.
