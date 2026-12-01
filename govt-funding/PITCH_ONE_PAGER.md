# Bol (Bowlville) — Pitch One-Pager
**Founder:** Tarandeep Singh Juneja  
**Product:** Bol · ek dukaan, ek kitab  
**Also known as:** Bowlville / (public face tests as Barkat)  
**Date:** Sep 2026  
**Stage:** Working product · first shop live · seeking DPIIT + govt funding path

---

## What Bol is

Bol is the **shop’s own book — on the shopkeeper’s phone**. The dukaanwala speaks the sauda in Hinglish; Bol drafts a GST-ready bill; the owner presses **HAAN**; the PDF rides to the customer’s WhatsApp with a UPI QR inside. One login = one dukaan = one isolated kitab (SQLite). Nothing is hardcoded per shop — any dukaan signs up with mobile + 4-digit PIN and gets an empty book.

> “Ramesh ko 40 bag 380 pe udhaar” → 3-second draft → HAAN → `PREFIX-2026-00001.pdf` → khata line + gold pair + WhatsApp share

Not Attainly. Not Tally. Bol **is** the simplified book: sale, return, receipt (पावती), payment, purchase (खरीद), purchase-return, cash↔bank (नकद-बैंक). Rooms: बोली Pad · खाता Khata · बिल Bills · दिब्बीया Dibiya · किताब Kitab · दुकान Shop · GST/CA.

---

## Problem

Indian MSME retail / wholesale (dukaan) still bleeds at the counter:

- Form-first apps (Vyapar, myBillBook, Khatabook, Tally/Busy/Marg) start **after** the sauda is already typed.
- Spoken Hinglish (“40 bag pe udhaar”) does not become a CA-acceptable tax invoice in one breath.
- Khata aging, night cash close, stock by batch/serial, and GST registers stay fragmented across tools.
- Cloud “AI billing” either leaks ledger data to vendors or invents compliance (fake IRN/QR) — both are trust killers.

---

## Solution

**Voice / type → draft → human HAAN → stamped instrument** (bill + stock + khata + settlement) in one canonical transaction.

1. Hold-to-speak (hi-IN / en-IN) or type on the Pad  
2. Fuzzy catalog match + learned aliases (“bag” sticks forever)  
3. Owner confirms HAAN / NAHI — wrong stamp is worse than a question  
4. Integer-paise GST math (CGST/SGST vs IGST), consecutive ≤16-char invoice serials, void-proof  
5. A4 tax invoice / credit note / pavti / khareed PDF + UPI QR + WhatsApp Web Share  
6. CA handoff: month register, CSV, **Tally XML** (sink only — Bol does not pretend to be GSP)

Trade helpers (kirana / electronics / medical / plywood) with qty · batch · serial stock tracks; OCR carton photo optional, offline.

---

## Tech moat

| Moat | Why it sticks |
|---|---|
| **Voice → bill loop** | Hinglish counter dialect in `rule_parser` first; LLM only proposes text; Python owns money |
| **Sovereign munim** | Rules-first; gold pairs (utterance → confirmed sauda) train **Bol-munim** locally — never upload khata/GSTIN to vendors |
| **Sovereign ear path** | Browser STT default; `STT_DRIVER=local` (Bol-kaan) for offline/HTTPS-independent mic |
| **Alias graph** | Matcher learns party/item nicknames per shop; seed never overwrites learned aliases |
| **GST / khata correctness** | Integer paise, Rule-46-aware fields, aging buckets, night drawer close — CA-grade without cloud ledger |
| **Per-shop isolation** | Registry maps mobile+PIN → kitab file; shops cannot see each other (tested) |
| **Honest compliance** | No fake IRN/EWB; unsigned JSON / slip for CA portal upload; import of real IRN marked `user_import` |

---

## Target market

- **Primary:** Indian dukaan / MSME retail & wholesale — kirana, hardware, electronics, medical, plywood, general trade  
- **Geography:** Hindi / Hinglish belt first (Delhi NCR design shop → India expansion)  
- **Buyer:** Owner-operator who bills on phone, wants WhatsApp share + udhaar track, not desktop Tally training  
- **Positioning (Phase 0):** Free GST billing habit → later Shop OS / compliance upgrades  

---

## Traction

- **Built first for Junia Trading Corporation, Delhi** — real wholesale counter dialect, GSTIN/state-code math, invoice face that a CA will accept  
- Multi-shop doorkeeper live: any dukaan self-registers; legacy Junia kitab can be linked to a mobile+PIN  
- Full rooms shipped: Pad, Khata, Bills, Dibiya, Kitab, Shop, GST/CA, Stock (qty/batch/serial)  
- Constitution-style test suite + browser e2e launch check (28 features)  
- Deploy paths documented (cloudflared demo tunnel · VPS+Caddy · Render/Railway/Fly with persistent disk)  
- Public product surface also exercised as **Barkat** on Azure: `https://app-barkat-prod-93ef.azurewebsites.net/`  

*Ask investors / schemes for: paying shops, retention, and MRR — not vanity downloads.*

---

## The ask

**Near-term (govt-funding-first):**  
1. Incorporate (Pvt Ltd / LLP) → **DPIIT recognition via NSWS** (gateway)  
2. Udyam + bank current account  
3. Apply open credit/assistance rails (CGSS via Jan Samarth) once DPIIT is live; park SISFS (closed May 2026) for next cycle  

**Use of funds (illustrative seed / grant):**  
- Sovereign weights (Bol-kaan / Bol-munim) + offline hardening  
- Phone UX / thermal bill polish for dukaan onboarding  
- First 100 paying shops (Delhi + 1 Hindi-belt city) + CA partner channel  
- Production hosting, backups, and GST/CA export reliability  

**Contact:** Tarandeep Singh Juneja · project: `~/bolbill`  
