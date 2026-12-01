# BOL — Shop-side HLD (not a GSP)

**Product:** Bol — one dukaan, one sqlite kitab  
**Date:** 2026-08-31

Bol is a **shop operating system**. GSP / live IRP / NIC is a **separate product**.

```
HAAN → invoice + stock + khata commit → PDF → unsigned JSON / e-Way slip
                                              → owner/CA uploads outside
                                              → optional import of official IRN/EWB
```

The shop bill never waits on a government API.

## Planes

| Inside Bol | Outside Bol |
|---|---|
| Billing, stock, khata, payments, GST math, PDF, UPI QR, WhatsApp, CA export | IRP / NIC / GST portal |
| Unsigned e-Invoice JSON | Generate IRN |
| e-Way preparation slip | Official EWB number |
| Import of user-supplied IRN/EWB (marked `user_import`) | OTP, Portal ID, client secrets |

## Forbidden in this repo

Live Generate/Cancel IRN, live EWB APIs, IRP credential vaults, `/api/v1/tenants`, SaaS RBAC across businesses, fake IRN/EWB/QR.

## Canonical sale

One sqlite transaction: instrument + tax lines + stock + khata/payment + event. Then PDF from that snapshot. Then optional unsigned JSON / slip.

## Compliance state (book vs portal)

- `invoice_status`: draft / stamped / voided (existing)
- `external_compliance.status`: `NOT_SUBMITTED` | `EXTERNAL_IRN_IMPORTED` | `EXTERNAL_EWB_IMPORTED` | `EXTERNAL_BOTH_IMPORTED`

IRN on a PDF is only printed when imported and labelled **portal/CA se, Bol nahi**. UPI QR is a payment QR, never a signed government QR.

## Modules (existing)

`app/extract.py` ear · `app/stamping.py` HAAN · `app/gst.py` money · `app/stock.py` · `app/khata.py` · `app/sarkar.py` JSON/slip/import · `app/pdf.py` · `app/accounts.py` doorkeeper (one book per login).

## AI

Munim FAQ + local `khata.ledger`. Cloud may see utterance + catalog aliases only — never balances, never GSTIN lists.
