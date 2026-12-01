# Live / Demo Notes — Bol (Bowlville)
**Pulled from:** `~/bolbill/README.md`, `DEPLOY.md`, `docs/LINKEDIN_PAGE.md`, invoice/demo artifacts  
**Do not commit secrets.** `.env` was not read for this pack.

---

## Product one-liner (demo script)

Bol is the shop’s book on the phone. Speak or type Hinglish → draft → **HAAN** → GST PDF + UPI QR → WhatsApp share → khata updates.

Example utterance:
```
"Ramesh ko 40 bag 380 pe udhaar"
```
→ draft in ~3s → HAAN → numbered PDF (e.g. `JUNIA-2026-00001.pdf`) → gold pair saved for sovereign munim learning.

---

## First customer / design partner

- **Junia Trading Corporation, Delhi** — product built first against this dukaan’s dialect and GST needs  
- Legacy book: `bol.db`; link to login via:
  ```bash
  .venv/bin/python -m app.accounts <10-digit-mobile> <4-digit-pin> --slug junia
  ```
- Sample invoice artifacts present under `~/bolbill/invoices/` (e.g. `JUNIA-2026-00001.pdf`, purchase variants, multiple test shop slugs)

---

## Local run (dev demo)

```bash
cd ~/bolbill
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8787   # http://127.0.0.1:8787
```

Empty `.env` is valid — product boots without API keys.  
Tests: `python -m pytest -q` · launch check: `.venv/bin/python scripts/e2e_check.py` (28 features, real browser).

---

## Phone / mic demo (HTTPS required for browser mic)

**Fastest (5 min, free tunnel):**
```bash
uvicorn app.main:app --port 8787
cloudflared tunnel --url http://localhost:8787
# open https://<random>.trycloudflare.com on phone → allow mic → Boliye
```
URL rotates each restart — fine for launch-day demos.

**Permanent:** VPS + Caddy reverse proxy (~₹300/mo) or Render/Railway/Fly **with persistent disk** (SQLite must not be ephemeral).

**Sovereign mic (no Google Web Speech):**
```bash
.venv/bin/python -m app.extractors.local_stt --download
echo "STT_DRIVER=local" >> .env   # restart
```

---

## Public / Azure surface (Barkat branding)

From `docs/LINKEDIN_PAGE.md` (Sep 2026):

| Role | URL |
|---|---|
| Sign-in / product | https://app-barkat-prod-93ef.azurewebsites.net/ |
| Hindi share / LinkedIn unfurl | https://app-barkat-prod-93ef.azurewebsites.net/in |

Note: public LinkedIn copy uses **Barkat (बरकत)** as company face; engineering product name in repo remains **Bol**. For funding forms, use **Bol / Bowlville** consistently and mention Barkat only if that Azure deployment is the live demo you want reviewers to click.

---

## First-time dukaan flow (show this in demos)

1. Open URL → “nayi dukaan? naya account banao” → naam, mobile, 4-digit PIN  
2. **Kitab:** add items + parties (aliases learn on speak)  
3. **दुकान Shop:** GSTIN, city, state, **UPI ID** (enables invoice QR)  
4. Phone browser → Add to Home Screen → feels like an app  
5. Pad → speak/type → HAAN → share PDF on WhatsApp  

Auth model (honest): mobile + scrypt-hashed PIN; HMAC session ~30 days; no third-party auth mandatory. Google OAuth deferred (brand verification lag).

---

## Rooms to click through in a funding demo

| Room | Show |
|---|---|
| बोली Pad | Hold-to-speak / type → HAAN/NAHI · honesty line (`kaan` / `munim` / gold pairs) |
| खाता | LENA/DENA · aging 0–7 / 8–30 / 31–60 / 60+ |
| बिल | Day register · reprint · voided numbers never reuse |
| दिब्बीया | Night cash counted vs book |
| किताब | Parties/items growth |
| दुकान | Identity + UPI |
| GST/CA | Month register, CSV, Tally XML |
| स्टॉक | qty / batch / serial · optional carton OCR |

---

## Backup story (trust for banks / schemes)

Backup = `bol-accounts.db` + `data/shops/` + legacy `bol.db`. Khata stays with the shop’s book — not a vendor cloud ledger.

---

## What NOT to claim in demos / applications

- Do **not** claim live government IRN generation or fake signed QR  
- Bol prepares unsigned JSON / e-way slip; CA/owner uploads on portal; imported IRN labelled external  
- Do **not** claim SISFS funding in-progress (window closed May 2026)  

