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

## 12. Bol Dual Constitution — teacher-student, self-learning (researched 2026-08-24)

**The architecture (name it, ship it):**
- **Constitution (frozen, Python):** `app/rule_parser.py` + `app/matcher.py` + `app/gst.py` paise. Never trained, never bent.
- **Student (neural, local):** Bol-munim (slots) + Bol-kaan (ear). Emits TEXT JSON only; `gst.py` remains the only calculator; money heads do not exist.
- **Gate (human):** HAAN. The student never stamps. Uncertainty is a question, not a guess.

**Base model choice (dated 2026-08-24): Qwen3-0.6B-Instruct, Apache-2.0** — https://huggingface.co/Qwen/Qwen3-0.6B
Llama 3.2's community license carries "Built with Llama" attribution and output-training naming clauses even below the 700M-MAU line (https://github.com/meta-llama/llama-models/blob/main/models/llama3_2/LICENSE); Qwen3 is OSI-clean Apache-2.0, trains fp32 LoRA on 8–16GB Mac MPS (no bitsandbytes/QLoRA on MPS — https://github.com/bitsandbytes-foundation/bitsandbytes/issues/1460), and has a live GGUF export path (https://github.com/ggml-org/llama.cpp/blob/master/convert_lora_to_gguf.py). Escalate to Qwen3-1.7B only if 0.6B underfits the teacher's sauda distribution.

**Citations by technique (all verified live 2026-08-24):**

1. *Rule teacher → neural student (weak supervision lineage):* Snorkel labeling functions → denoised student labels (Ratner et al., PVLDB 2017, https://www.vldb.org/pvldb/vol11/p269-ratner.pdf); noisy rules → HMM → sequence tagger (Safranchik et al., AAAI 2020, https://ojs.aaai.org/index.php/AAAI/article/view/6009); TALLOR self-training with logical rules (Qian et al., ACL 2021, https://aclanthology.org/2021.acl-long.352/). No published precedent of a frozen Python billing parser teaching an LoRA'd LLM — that gap is Bol's.
2. *Why naive pseudo-labeling collapses:* confirmation bias self-reinforces wrong early labels (Arazo et al., IJCNN 2020, https://arxiv.org/abs/2001.06001); FixMatch's τ=0.95 guardrail (Sohn et al., NeurIPS 2020, https://arxiv.org/abs/2001.07685); FreeMatch's adaptive thresholds (ICLR 2023, https://arxiv.org/abs/2205.07246). Bol's answer is stronger than thresholds: **human HAAN as the gate**.
3. *Constrained decoding beats free generation (constitution wins):* PICARD turned T5 "passable" into SOTA Spider (Scholak et al., EMNLP 2021, https://aclanthology.org/2021.emnlp-main.779/); Synchromesh SQL validity 43%→72% (Agrawal et al., ICLR 2022, https://arxiv.org/abs/2201.11205); grammar-constrained decoding helps smaller models most (ACL 2025 Industry, https://aclanthology.org/2025.acl-industry.34/). Caveat honored: minimally-invasive constraints only (ICML 2024, https://proceedings.mlr.press/v235/beurer-kellner24a.html).
4. *Rehearsal buffers:* iCaRL herding (Rebuffi et al., CVPR 2017, https://arxiv.org/abs/1611.07725); ER/TEM buffers of 100–1000 suffice (Chaudhry et al., 2019, https://arxiv.org/abs/1902.10486); DER++ α=β=0.5 (Buzzega et al., NeurIPS 2020, https://arxiv.org/abs/2004.07211). Bol's mixer: 70/20/10 gold/silver/skill, drop-in the day HAAN lands.
5. *Speech chain (cycle consistency):* ASR↔TTS closed loop, −4.6% CER unsupervised (Tjandra et al., ASRU 2017, https://arxiv.org/abs/1707.04879); recent code-mix reuse via synthetic CS speech (Interspeech 2025, https://www.isca-archive.org/interspeech_2025/biswas25_interspeech.html). Bol runs the TEXT cycle today (scramble → teacher → match); TTS joins when weights land.
6. *Ear choice:* IndicVoices Hindi WER — IndicConformer-lineage 15.0% vs Meta MMS 38.9% vs Whisper 34.0% (AI4Bharat, Findings of ACL 2024, https://arxiv.org/abs/2403.01926); accented Hindi LAHAJA: 16.7 vs MMS 34.4 (https://arxiv.org/abs/2408.11440). IndicConformer-600M is **MIT** (https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual). MMS/SeamlessM4T only if it cannot run.
7. *Code-mix context:* hin-eng is ~11% of code-switch ASR work; best MUCS WER ≈22%; no standard benchmark (survey, Jul 2025, https://arxiv.org/html/2507.07741v1); joint ASR+LID −19.1% WER (Interspeech 2024, https://www.isca-archive.org/interspeech_2024/jakhar24_interspeech.html).
8. *On-device:* mlx-lm LoRA/QLoRA first-class on Apple silicon (https://github.com/ml-explore/mlx-lm); ExecuTorch 1.0 production XNNPACK+CoreML, Llama 1B/3B quantized demos (Oct 2025, https://pytorch.org/blog/introducing-executorch-1-0/).

**The hidden insight (encoded, not name-dropped):** the missing dataset is not "more Hindi" — it is **aligned triples (audio, Hinglish text, commercial frame)**. Until HAAN gold exists, Bol synthesizes the FRAME from its own teacher (silver) and borrows AUDIO from Kathbath for the EAR only — never to invent parties. Fake sauda labeled gold is poison; empty files labeled "trained" are fraud.

**What actually ran on this machine (2026-08-24, measured):**
- `build_training_mix.py`: 52,348 records (MASSIVE hi-IN 12,626 quality-gated / Hinglish-TOP 10,896 / COMI-LINGUA NER 24,826 majority-voted / synth 4,000), every row task+source+license tagged, verify PASS.
- `silver_from_teacher.py`: 201/400 synth lines → silver (plug forced OFF); rest honest disagreements.
- `mix_replay.py`: 20,000-row mix; silver quota-starved (201 available) and the mixer SAYS SO.
- `train_munim.py --base unit`: 200 rows × 300 epochs, final_loss 0.1431, checkpoint saved with `bol-munim-unit` manifest that `local_llm.py` refuses honestly.
- `self_learn.py`: student 93.1% valid JSON, 58.6% kind, 37.9% full agreement vs teacher on held-out; **cycle-consistency 100%** (10 scrambled lines). Report: `data/train/self_learn_report.json`.
- `train_kaan.py --smoke`: 100% held-out on tone fixtures — audio→loss→checkpoint loop proof, NOT ASR.
- **Status line:** student is gym-trained; the TEACHER still stamps. Bol-munim is not production until real HAAN gold says so.

## 13. Inventory + OCR — chaar trade, ek engine (researched 2026-08-24)

**Item master vs Batch vs Serial vs Warehouse:** Vyapar ties batch+expiry to the
ITEM (enable per item; "Add Stock – Batches" popup: Batch No, Mfg, Exp, Opening
Qty) and prompts batch selection during sale (https://vyaparapp.in/guides/how-to-add-item-batches-serial-numbers-in-vyapar,
https://vyaparapp.in/guides/how-to-add-expiry-dates-of-items-in-vyapar-app).
Bol mapping: one shop = one godown (v1, no warehouses); item master = `skus`
(+brand/model/track/size/schedule), lots = `stock_lots`, serials =
`stock_serials`, every change = append-only `stock_moves`.

**Kirana / FSSAI:** batch/lot number, date of manufacture/packing and
"Best before / Use by / Expiry" are MANDATORY on pre-packed food labels
(FSSAI Labelling & Display Regulations 2020, https://www.fssai.gov.in/upload/uploadfiles/files/Comp_Labelling.pdf;
FAQ https://fssai.gov.in/faqs/?p=1777). Bread/milk exempt; ≤100 cm² packs exempt
from batch. So kirana `track=batch` is law-shaped, not gold-plating.

**Medical / Rule 65:** Drugs & Cosmetics Rules 1945 — Rule 65(3)/(4): chemists
must record manufacturer, **batch number and expiry** in sale/purchase registers
for Schedule H/H1/C drugs; H1 registers kept 3 years (Rule 65 full text:
https://drugscontrol.org/pdf/licence_sales_allopathic.pdf; Rules:
https://cdsco.gov.in/opencms/resources/UploadCDSCOWeb/2022/drug_rules/Drugs%20Rules%201945_2024%2009.pdf).
Bol: Schedule H/H1 is a FLAG on the SKU (`schedule`), batch MANDATORY when
track=batch on a medical trade — a shop book, not e-prescription; no narcotics
registers.

**Plywood:** sold by sheet (8x4 ft standard) or sqft; thickness 6/12/18/19mm;
brand on the sheet (Century/Greenply/Kitply); serials rare. Dimensions live on
the SKU so "18mm 8x4 Century" ≠ "12mm 8x4 Century" — never smash into one qty.

**Negative stock:** Tally defaults to WARN only (F12 "Warn on negative stock
balance"; blocking needs custom TDL — https://help.tallysolutions.com/docs/te9rel61/Voucher_Entry/Configuring_Warning_Message_for_Negative_Stock_Balance.htm);
Marg can block per operator (https://care.margcompusoft.com/margerp/inventory/1818/1/inffast).
Bol: **ASK, never silent** — the father decides with eyes open.

**Serial / IMEI:** phone IMEI is 15 digits with Luhn checksum; cartons print
S/N / model / brand. Serial uniqueness per shop enforced at DB level
(`UNIQUE (sku_id, serial_code)`).

**GS1 / EAN-13:** GTIN-13 checksum = mod-10, weights alternate 3,1 from the
rightmost (check digit makes the weighted sum ≡ 0 mod 10) —
https://www.gs1.org/services/how-calculate-check-digit-manually. Bol validates
but never invents a GTIN.

**OCR engine (default, offline, empty .env):** RapidOCR
(`rapidocr-onnxruntime`, **Apache-2.0**, PP-OCRv4/v5 ONNX models, CPU-first,
no Paddle framework needed — https://pypi.org/project/rapidocr-onnxruntime/,
https://github.com/RapidAI/RapidOCR). Engine missing → plug OFF, paste-path
still works (same pattern as STT). PaddleOCR rejected: heavy; pytesseract
rejected: needs system binary.

**"100% OCR" is a lie:** production truth = propose (OCR) + deterministic
extractors + unique-serial check + **human HAAN**. UI never claims 100%;
tests prove the golden path (fixture PNG → exact serial after HAAN).

**Batch-sale policy (documented choice):** Vyapar prompts batch at sale; Rule 65
needs batch on the register. Bol **ASKS which batch** on sale of track=batch —
no silent FIFO the father didn't choose. Serialized sale: must name the serial
(ASK if not spoken) — never a random unit.

## 14. Tally/CA export — research (dated 2026-08-25)

**CLAUDE.md pehle:** pad par Tally button NAHI, Tally clone NAHI. Jo bana
wo GST/CA room ka **export** hai — CA apne TallyPrime me khud import karta
hai (Gateway of Tally → Import Data → Vouchers). Hum kisi ki company me
kuch push nahi karte.

- TallyPrime XML import: `ENVELOPE → HEADER/TALLYREQUEST "Import Data" →
  REQUESTDESC/REPORTNAME "Vouchers" → REQUESTDATA/TALLYMESSAGE/VOUCHER`
  with `VCHTYPE/ACTION/OBJVIEW` + `PERSISTEDVIEW`; dates **YYYYMMDD**;
  masters (ledgers) pehle hone chahiye ya import naya bana deta hai;
  Dr total == Cr total warna reject (https://help.tallysolutions.com/sample-xml/,
  https://help.tallysolutions.com/import-data-from-xml-or-json/).
  Practical mapping guide (invoice no→voucher no, party→ledger, CGST/SGST/
  IGST→duty ledgers): https://www.ozydo.com/blog/tally-import-sales-voucher-xml-india
- Tally sign convention: Dr = `ISDEEMEDPOSITIVE Yes` + NEGATIVE amount.
- JSON import sirf TallyPrime 7.0+; XML sab jagah — isliye hum XML dete hain.
- CA ko mahine me kya chahiye: sales register, purchase register, credit/
  debit notes, HSN-wise summary (GSTR-1 Table 12), documents issued (Table
  13); records Rule 56 ke hisaab se 72 months (https://cadialogue.in/gst-bookkeeping-small-business-india/,
  https://tutorial.gst.gov.in/userguide/returns/GSTR_1.htm,
  https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter7/rule56_v1.00.html).

**Bol ka jawab (ban gaya, test-backed):** GST/CA room me teen naye export —
`/api/ca/tally.xml` (mahine ke saare vouchers: Sales/Credit Note/Receipt/
Payment/Purchase/Debit Note; accounting-only, stock Bol me rehta hai),
`/api/ca/purchase.csv` (input register, GSTR-2B milaan),
`/api/ca/hsn.csv` (Table 12). Contra v1 me XML me nahi jaata (Tally me
haath se — do drawer ka hisaab waise hi dibiya sambhalta hai).

## 15. Pad dialect 2026-08-25 — pehla friction (dated 25 Aug 2026)

Papa ji ne bola "Rajko ko ek jhalar 600 pe cash" — screen ne party 'एक',
item 'उधर', qty 380 dikhaya. Roots: Chrome hi-IN **Devanagari** likhta hai
(Web Speech STT output), numbers shabdon me aate hain ("chhe sau"), aur
STT postpositions jod deta hai ("राजको" = राज+को).

- Hindi SOV + postposition glue: "X ko" ek unit bolte hain, STT often
  "Xko" likhta hai (https://www.hindipod101.com/blog/2020/08/07/hindi-word-order/).
- Kirana sale ki asli bolchal: "X ko Y di", "600 mein ek", "Yeh kitne ka
  hai?", "ek thaila de dijiye" — rate "mein/ka/pe" se aata hai, verb "di/
  diya/de dijiye" dena hai (https://www.talkdrill.com/blog/basic-english-sentences-hindi-meaning/).
- Web Speech hi-IN ka output Devanagari hai; Roman Hinglish parser ke liye
  invisible — isliye `_tokens()` ab Devanagari→Roman transliterate karta
  hai (short matras + trailing-a cut: रमेश→ramesh, उधार→udhar, बाग→bag).
- रुपये/रुपए/₹ = paisa ka unit, party ya item ka naam NAHI.
- Retail form ka saccha shape (Vyapar/khatabook jaisa): party box hamesha
  visible, kam-se-kam EK item row (naam + qty + rate), bada confirm button.
  Khali invoice table = dukaanwala atak gaya — isliye Bol ab zero-line
  goods draft par bhi ek unlisted row deta hai.
- "100% ASR/parse" jhooth hai: galat parse bhi aisa FORM chhodta hai jo
  ungli se theek ho sake — HAAN phir bhi insaan ka hai.

Bol ka fix (test-backed, tests/test_pad_jhalar_sauda.py): Devanagari
transliteration + Hindi number words (एक…सौ/हज़ार) + glued-postposition
split + "mein/ka/rupaye" rate markers + "di/diya" goods-tail + zero-line
fallback + always-editable pad rows.

## 16. GST rate table + inclusive pricing (dated 25 Aug 2026)

- Rate schedule: CBIC/GST Council ka current schedule electronics ke liye —
  TV/monitor/DTH 8528@18%, handset 8517@18%, cables/chargers 8544@18%,
  LED bulb/tube 9405@12%, white goods 8415/8418@18%, default 8528@18%.
  Static file `app/hsn_gst.json` (versioned, test-backed) — stamp time par
  LLM/API rate NAHI dekhta (CLAUDE.md hard-no).
- Tax-inclusive pricing: Indian counter default — jo bhav bola WAHI milta
  hai, GST uske andar se. taxable = round(total×100/(100+rate)) paise me,
  gst = total − taxable (identity kabhi nahi tooti), CGST/SGST half split
  (odd paisa SGST ko). `gst.inclusive_from_line` + `gst.totals_inclusive`.
  Exclusive math tested alternate hai (shop flag off).
- UPI QR: `upi://pay?pa=&pn=&am=&cu=INR&tn=` — am EXACTLY KUL, 2 decimal.
  QR ≥28mm quiet-zone ke saath, UPI ID Courier me neeche. segno + pypng
  zaroori; UPI khaali to HAAN Hindi me mana karta hai.
