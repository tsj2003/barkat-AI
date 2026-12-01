# Bol · ek dukaan, ek kitab

Bol is the shop's own book — on the shopkeeper's **phone**. You speak the
sauda — Bol writes it as a bill a CA will accept, after **you** press HAAN,
and the PDF rides to the customer's WhatsApp. Built first for Junia Trading
Corporation, Delhi; **any dukaan signs itself up** (mobile number + 4-digit
PIN) and gets its own empty book. Nothing is hardcoded.

```
"Ramesh ko 40 bag 380 pe udhaar"  →  3-second draft  →  HAAN
                                  →  SHARMA-2026-00001.pdf (UPI QR andar)
                                  →  khata line + gold pair + WhatsApp share
```

This is not Attainly. This is not Tally. No Tally button exists and none is
needed — Bol IS the simplified book: sale, return, receipt (पावती), payment,
purchase (खरीद), purchase-return, cash↔bank (नकद-बैंक). Nothing more.

## Run

```bash
cd ~/bolbill
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8787        # http://127.0.0.1:8787
```

No keys needed. An **empty `.env` boots and stamps** — if it doesn't, the
build is broken. Tests are the constitution:

```bash
python -m pytest -q                      # unit/constitution
.venv/bin/python scripts/e2e_check.py    # launch check: 28 features, real browser
```

Phone se mic chalana hai (Boliye button)? HTTPS chahiye — dekho
**[DEPLOY.md](DEPLOY.md)** (cloudflared tunnel = 5 minute free).

## The doorkeeper (one login = one dukaan = one sqlite)

Signup se har dukaan ki **apni kitab file** banti hai (`data/shops/<slug>.db`)
— parties, items, aliases, bills sab usi me. The registry
(`bol-accounts.db`) sirf mobile+PIN → kitab ka naksha hai; khata ya GSTIN
kabhi usme nahi. Ek dukaan ki kitab se doosri dukaan kuch nahi dekhti —
tests iska gawah hain (`tests/test_auth_shops.py`).

## The rooms

| Room | What it does |
|---|---|
| बोली Pad | hold-to-speak (hi-IN/en-IN) or type → draft → **HAAN / NAHI**. Unknown party or item? "+ naya banao" teaches it forever. |
| खाता Khata | LENA (they owe) / DENA (we owe), every debit-credit with bill numbers, aging 0–7 / 8–30 / 31–60 / 60+ days on open udhaar. |
| बिल Bills | day register of ALL kinds; reprint any PDF; voided numbers never come back. |
| दिब्बीया Dibiya | night cash: counted vs book, difference written down, one close per date. Cash receipts/payments/contras all count. |
| किताब Kitab | grow parties & items without JSON; aliases are learned, seed never overwrites them. |
| दुकान Shop | naam, shehar, state code, GSTIN, phone, bill prefix, **UPI ID** — identity is data. |
| GST / CA | month register + CSV, **Tally XML** (CA apne TallyPrime me import karega), purchase register, HSN summary — hum file nahi karte, sirf dete hain. |

Stamped bill par: **UPI QR** (dukaan ki UPI ID + amount + bill number) aur
**WhatsApp share** — asli PDF seedha customer ki chat me (Web Share), token
kahin bahar nahi jaata.

## The sentences it hears

```
Ramesh ko 40 bag 380 pe udhaar          (sale)
Ramesh ka 2 bag vapas                   (sales return)
Ramesh ne 5000 diye                     (receipt — FIFO off the oldest udhaar)
transport ko 800 diye cash              (payment/kharcha)
mill se 100 bag 350 pe udhaar           (purchase — stock up, dena up)
mill ko 10 bag vapas                    (purchase return)
pachas hazaar bank mein dale            (cash → bank)
bees hazaar bank se nikaale             (bank → cash)
```

If a sentence is ambiguous, Bol ASKS. A wrong stamp is worse than a question.

## The ear and the munim are ours (sovereign)

- `app/rule_parser.py` hears FIRST on every utterance. Confident parse = zero
  network, zero model.
- After every HAAN, one **gold pair** (raw utterance → confirmed sauda) lands
  in sqlite. `python -m scripts.export_gold` writes `data/gold/gold.jsonl`.
  These lines train **Bol-munim**, our extractor. Do not upload them to a vendor.
- Drivers (`EXTRACTOR_LLM`, `STT_DRIVER`): `none | local | openai | openrouter`
  and `browser | local | sarvam`. `local` means OUR weights (Bol-munim at
  `models/bol-munim.gguf`, Bol-kaan at `models/bol-kaan`) — see
  `models/README.md`. Missing weights = silently rules/browser. Rented APIs
  fill gaps only; they may see the utterance + catalog aliases, NEVER the
  khata, balances, or GSTIN lists.
- The pad shows an honesty line: `kaan: browser · munim: rules · gold: N pairs`.

## Money math

LLM plugs propose text only. Python computes taxable, CGST/SGST (Delhi 07,
intra-state) vs IGST, nearest-rupee round-off, grand total in **integer
paise** (`app/gst.py`). Khata sign: +ve = they owe us; purchases push it
negative (we owe). Invoice serials `{prefix}-{year}-{#####}` stay ≤16 chars,
consecutive per year, void-proof.

## Layout

| File | Role |
|---|---|
| `app/rule_parser.py` | the deterministic munim (v0, sovereign) |
| `app/matcher.py` | alias graph + learning (the moat) |
| `app/gst.py` | integer-paise money math |
| `app/extract.py` | hear → draft pipeline, edits, questions |
| `app/stamping.py` | THE STAMP: number, instrument, khata, stock, settlements, event, gold |
| `app/daybook.py` | दिब्बीया night close |
| `app/khata.py` | ledger + aging buckets |
| `app/kitab.py` | catalog growth |
| `app/shop.py` | shop identity row |
| `app/gstreg.py` | CA register + CSV |
| `app/pdf.py` | A4 faces: TAX INVOICE, CREDIT NOTE, PAVTI, KHAREED |
| `app/gold.py` | gold pairs export |
| `web/counter.html` | the whole counter — pad + rooms, Hindi-first |
| `RESEARCH.md` | sourced facts behind the tax fields and dialect |

## Claude Code in this folder only

```bash
source ~/.claude-env/bol.sh   # exports env from personalportfolio settings
claude
```

Do not open Attainly / AutoReach-AI for this work.

## Stock — godown ka sach (chaar trade, ek engine)

Dukaan ki kism **data** hai (दुकान room me trade chuno): kirana / electronics /
medical / plywood. Har SKU ka `track`:

| track | kiske liye | kya zaroori |
|---|---|---|
| `qty` | plywood sheets, loose maal | kuch nahi — ginti |
| `batch` | kirana (FSSAI), medical (D&C Rule 65) | batch/lot + expiry — bina poochhe nahi chalta |
| `serial` | electronics (S/N, IMEI) | har piece ka unique serial — duplicate DB me mana |

Papa ji bol ke stock bhar sakta hai:

```
"Haier ki LED 2 piece serial SN111 SN222 stock me daalo"
"Fortune tel 10 tin batch 2408 stock me"
"Century 18mm 8 by 4, 20 sheet stock me"     (size hi item hai)
"crocin 10 strip batch AB12 expiry 2027-06-30 stock me"
```

Ya **स्टॉक Stock** room me carton ki photo maaro (RapidOCR, offline, empty
.env me bhi) ya WhatsApp ka text paste karo — dono wahi draft banate hain.
HAAN ke baad lots/serials/moves likhte hain; NAHI void. Sale par serial/batch
ka naam poochha jaata hai — chupchap FIFO ya random serial kabhi nahi.
Negative stock kabhi silent nahi. `stock_moves` append-only hai — galti ka
jawab reversing move, HAAN ke baad. Paise wahi purana gst.py banata hai.
