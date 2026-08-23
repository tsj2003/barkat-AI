# RESEARCH.md — Bol build facts (researched 2026-08-23)

Sourced notes behind the A–G build. Product decisions stay governed by CLAUDE.md;
this file governs tax fields, Tally XML shape, and counter dialect. Every fact has a source.
All sources re-verified August 2026.

## 1. GST tax invoice — mandatory fields (Rule 46, CGST Rules 2017)

- Rule 46 requires, per invoice: supplier name/address/GSTIN (a); **consecutive serial number,
  max 16 chars, letters/digits/-//, unique per financial year** (b) — `JUNIA-2026-00001` is exactly
  16 chars ✓; date of issue (c); recipient name/address/GSTIN when registered (d); HSN (g);
  description (h); quantity + unit (i); total value (j); taxable value (k); rate (l) and amount
  of tax (m) split CGST/SGST/IGST; place of supply **with State name for inter-State supply**
  (n); reverse-charge note where applicable (p); signature/digital signature (q).
  No prescribed format; only applicable fields mandatory.
  https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter6/rule46_v1.00.html
- Place of supply: statutory on the invoice face only for inter-State supplies (Rule 46(n)),
  CBIC Circular 90/09/2019-GST penalises its omission there. Safe behavior: always print it.
  https://cbic-gst.gov.in/pdf/circular-cgst-90.pdf
- E-invoicing: mandatory only at ≥ ₹5 crore AATO (any FY since 2017-18; Notif. 10/2023-CT).
  Junia is far below → no IRN/QR needed. 30-day IRP reporting starts at ≥ ₹10 cr.
  https://cleartax.in/s/einvoicing-gst-system
- HSN digits (Notif. 78/2020-CT): ≤ ₹5 cr AATO → 4-digit minimum on B2B; > ₹5 cr → 6-digit.
  B2C HSN optional below ₹5 cr. Our catalog carries HSN when the owner knows it.
  https://gstcouncil.gov.in/sites/default/files/2024-05/notfctn-78-central-tax-english-2020.pdf

## 2. Round-off practice

- Section 170, CGST Act: every sum payable/due is rounded to the **nearest rupee**
  (paise ≥ 50 up, < 50 down). Rounding to nearest ₹10 is not permitted. A visible
  "Round Off" line is standard trade practice and legally acceptable extra info.
  `app/gst.py::totals_for` already does nearest-rupee with the residue in `round_off_paise`. ✓
  https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/acts/2017_CGST_act/active/chapter21/section170_v1.00.html
  https://cleartax.in/s/section-170-cgst-rounding-off

## 3. Cash / udhaar / bank on a tax invoice

- Payment mode is **not** a Rule 46 field — printing "CASH BILL / UDHAAR / BANK TRANSFER"
  is voluntary commercial practice (extra information allowed), and small traders commonly
  mark bills Cash/Credit for khata tracking plus bank details for NEFT/UPI.
  https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter6/rule46_v1.00.html
  https://vyaparapp.in/guides/how-to-check-transaction-reports-in-vyapar-app

## 4. Delhi state code; intra vs inter

- Delhi GST state code = **07** (first two digits of a Delhi GSTIN). Intra-state (shop 07 →
  party 07) = CGST + SGST equally; inter-state = single IGST. Decided by place of supply.
  `app/gst.py::split_gst` implements this with odd paise landing on SGST. ✓
  https://cleartax.in/s/gstin-state-codes-indian-states-uts

## 5. How the counter talks (Hinglish dialect notes)

- Wholesale/kirana sale sentences are [party] + ko + [qty] + [item-unit] + [rate] + pe +
  [pay-mode]: "Ramesh ko 40 bag 380 pe udhaar", "Gupta ji 2 box 1500 cash", "10 bag aur 5 box
  200 pe" (one bhav covers the lot). Units spoken: bag/bori, peti/carton/box, darjan/dozen,
  piece/nos. Money words: nakad/naqd (cash), udhaar/udhar/khate (credit), neft/rtgs/upi/paytm/
  gpay (bank). Returns: "wapas", "return", "lautaya". Part payment & promises: "kal", "parso",
  "agle hafte". Rate memory: "rate kal wala". These are exactly the token tables in
  `app/rule_parser.py` (NUM_WORDS, MULT_MODS dedh/paune/sava, PAY_WORDS, RETURN_WORDS,
  LAST_RATE_HINTS, WHEN_WORDS).
- Sources are thin online (the dialect lives at counters, not on the web); Vyapar/myBillBook
  guides confirm cash-at-counter/by-route collection and udhaar tracking vocabulary:
  https://mybillbook.in , https://vyaparapp.in/use-cases/manage-due-dates

## 6. What shops use, where they still bleed

- Vyapar: strong GST invoices, inventory, **sales aging report (30/60/90+ configurable)**.
  Khatabook: digital bahi-khata, per-party udhaar balance, payment reminders, no formal aging.
  myBillBook/OkCredit similar ledger-first tools. Marg/Busy/TallyPrime: desktop accounting,
  keyboard+form entry, English-heavy UIs.
  https://vyaparapp.in/free/small-business-accounting-software/accounts-receivable
  https://khatabook.com/
- The gap none of them close: **inbound spoken/typed Hinglish → fuzzy catalog match →
  human-confirmed draft → stamped instrument** in one breath. They all start after the sauda
  is already typed into a form. That gap is Bol's whole product.

## 7. TallyPrime as SINK only (optional adapter)

- Transport: TallyPrime HTTP server, default `http://localhost:9000`, enabled via
  F1 → Settings → Advanced Configuration. POST XML, Content-Type text/xml.
  https://help.tallysolutions.com/xml-integration/
- Import envelope (short form confirmed by TallyHelp "Integration initiated from TPAs"):
  `<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>
  <REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME>…</REQUESTDESC><REQUESTDATA>…</REQUESTDATA>
  </IMPORTDATA></BODY></ENVELOPE>`; success response contains `CREATED=1 ERRORS=0`.
  https://help.tallysolutions.com/sample-xml/
- Sales voucher tags: `VOUCHER VCHTYPE="Sales" ACTION="Create" OBJVIEW="Invoice Voucher View"`,
  `DATE` yyyymmdd, `VOUCHERTYPENAME`, `VOUCHERNUMBER`, `PARTYLEDGERNAME`, `ISINVOICE`;
  items under `ALLINVENTORYENTRIES.LIST` (`STOCKITEMNAME`, `ACTUALQTY`/`BILLEDQTY` like
  `" 10 Nos"`, `RATE` like `"150.00/Nos"`, `AMOUNT`, optional `ACCOUNTINGALLOCATIONS.LIST`
  to the sales ledger); ledger legs under `LEDGERENTRIES.LIST` (`LEDGERNAME`,
  `ISDEEMEDPOSITIVE`, `ISPARTYLEDGER`, `AMOUNT`). Credit returns import as
  `VCHTYPE="Credit Note"` with mirrored signs. Ledger/stock masters must pre-exist in the
  company (import via REPORTNAME "All Masters").
  https://help.tallysolutions.com/sample-xml/
  https://github.com/NoumaanAhamed/tally-prime-api-docs/blob/main/index.md
- **Sign convention (critical)**: debits carry NEGATIVE amounts with ISDEEMEDPOSITIVE=Yes
  (the party leg); credits carry POSITIVE amounts with ISDEEMEDPOSITIVE=No (Sales account,
  CGST/SGST/IGST output, Round Off). Legs must sum to zero or Tally rejects the voucher
  ("Voucher totals do not match"). Our writer balances party −grand against taxable + taxes
  + round-off legs.

## 8. Indic speech that works offline

- Browser Web Speech (default ear): `SpeechRecognition.lang` takes BCP-47 tags; Chrome
  supports `hi-IN` (incl. newer on-device packs) and `en-IN` (server engine); Firefox does not.
  Classic Chrome recognition is server-based, so true offline = typed path or local ASR.
  https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/lang
  https://caniuse.com/mdn-api_speechrecognition_lang
- Local ASR plugs (future, same `app/extractors/stt.py` interface):
  `ai4bharat/indic-conformer-600m-multilingual` (600M, all 22 languages, MIT,
  transformers `trust_remote_code=True`)
  https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual ;
  CPU-friendlier Hindi-only `ai4bharat/indicconformer_stt_hi_hybrid_ctc_rnnt_large`
  (~120M, NVIDIA NeMo, CPU usage documented)
  https://huggingface.co/ai4bharat/indicconformer_stt_hi_hybrid_ctc_rnnt_large ;
  IndicWhisper (Whisper-medium 769M fine-tunes) exists but is not CPU-realtime friendly
  https://arxiv.org/pdf/2305.15386 . Sarvam stays an optional cloud plug; nothing here is required.

## 9. Night drawer + udhaar aging (real shop ops)

- Day close at a counter: take the day-end control total, count cash denomination-wise,
  tally UPI/card batches, list voids/returns, set aside tomorrow's float, record any
  difference that night on a signed sheet. Expected cash = opening float + cash sales −
  refunds; shortages post to a short/excess record, **never netted against sales**.
  Kirana reality: cash sits in the counter box ("dibiya"), often collected by route hands,
  so matching counted vs book cash nightly is the control.
  https://patronaccounting.com , https://www.o2vend.com , https://mybillbook.in
- Udhaar aging: apps segment unpaid sales by days outstanding (Vyapar 30/60/90+, ranges
  configurable; credit terms commonly 7/15/30 days). Buckets chosen for Bol: **0–7 /
  8–30 / 31–60 / 60+** days from stamp date, udhaar instruments only, return credits
  applied FIFO against the oldest udhaar bill first.
  https://vyaparapp.in/free/small-business-accounting-software/accounts-receivable
