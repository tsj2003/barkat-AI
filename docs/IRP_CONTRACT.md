# IRP / e-Invoice API contract (pinned)

Bol does not invent endpoints or crypto. Production success is only a
provider `Status=1` body that contains a real `Irn`.

**Sources (read 2026-09-01):**

- https://einv-apisandbox.nic.in/version1.04/authentication.html
- https://einv-apisandbox.nic.in/einvapiclient/EncDesc/ApiEndsPoint.aspx
- https://einv-apisandbox.nic.in/FaqsonAPI.html
- https://einvoice6.gst.gov.in/content/core-apis-wiki/

**Base URL:** operator sets `IRP_SANDBOX_URL` / `IRP_PRODUCTION_URL`.
Never hard-coded into invoice routes. Empty URL = no HTTP, no IRN.

## Paths (relative to base, no trailing slash)

| Op | Method | Path |
|---|---|---|
| Auth | POST | `/eivital/v1.04/auth` |
| Generate IRN | POST | `/eicore/v1.03/Invoice` |
| Cancel IRN | POST | `/eicore/v1.03/Invoice/Cancel` |
| Get IRN | GET | `/eicore/v1.03/Invoice/irn/{irn}` |
| Get by document | GET | `/eicore/v1.03/Invoice/irnbydocdetails?doctype=&docnum=&docdate=` |

## Headers

`client_id`, `client_secret`, `Gstin`. After auth: `user_name`, `AuthToken`.

## Crypto (FAQ #3)

- Auth `Data`: JSON credentials → Base64 → RSA/ECB/PKCS1Padding with IRP public key (`IRP_PUBLIC_KEY` PEM).
- Auth fields: `UserName`, `Password`, `AppKey` (32 random bytes, Base64), `ForceRefreshAccessToken`.
- `Sek` in auth response: AES-256/ECB/PKCS5Padding (PKCS7) with AppKey.
- POST payloads / encrypted `Data`: AES-256/ECB/PKCS5Padding with decrypted SEK.

## Honesty

Timeout ≠ failure of IRN generation and ≠ success. Mark `UNKNOWN`, then
**Get by document** before any second Generate.

E-Way by IRN: IRIS wiki marks it not fully live. Bol only POSTs
`IRP_EWB_PATH` when that env is set by the operator. Empty = no EWB HTTP,
no invented EWB number.
