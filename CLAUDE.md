# Bol · one Indian shop book

You are building Bol: a spoken sauda becomes a stamped bill. First seed is Junia Trading Corporation, Delhi. The product is any Indian dukaan.

## Non-negotiables

- This repo is not Attainly / AutoReach. Do not import that codebase. Do not add campaigns, Gmail warmup, or Cal.com.
- One Bol, one sqlite, one dukaan. Shop identity is data. Junia is the default seed, not the product limit.
- Junia does not use Tally. We are a simplified Indian shop book, not a Tally clone and not a Tally add-on. No Tally button on the pad.
- Every bill is a draft until a human says Haan. Silent auto-post is a bug.
- The ear and the munim are sovereign: our rules, then our own models (Bol-kaan, Bol-munim). OpenRouter / OpenAI / Sarvam are rented scaffolding, default off. Never put a key in frontend code.
- A cloud model may see an utterance and catalog aliases only. Never khata, never balances, never GSTIN lists, never the ledger.
- Hinglish, Hindi, and English are first-class. Fancy English-only prompts are wrong.
- Prefer small diffs. Match existing style.

## Product loop

1. Owner speaks or types the sale.
2. Extract party, items, qty, rate, cash/udhaar/bank, GST.
3. Fuzzy-match catalog aliases ("bag" → stock item).
4. Show a draft the shop can read in 3 seconds.
5. On confirm: invoice number, PDF, party ledger line, event log.

## What "world class" means here

Matching + confirmation + GST that a CA will not scream at. Not more screens.

## The ear is ours (sovereign)

- Rules run first (`app/rule_parser.py`) on every utterance. Confident rules mean zero network and zero model.
- After HAAN, the pair (raw utterance → confirmed sauda) is gold. That is how Bol-munim gets trained. Drafts that were voided are not gold.
- Extractor drivers: `none` | `local` | `openai` | `openrouter`. Default `none`. `local` loads our weights from `LOCAL_LLM_PATH`. Missing file = behave as none. Never crash the pad.
- Voice drivers: `browser` | `local` | `sarvam`. Default `browser` (Web Speech hi-IN/en-IN). `local` is Bol-kaan from `LOCAL_STT_PATH`.
- Rented plugs fill gaps only, through our matcher. They never compute money and never see the ledger.
- The counter and pytest must pass with an empty .env and no model files. If they do not, the build is broken.

## The warning

If you feel the urge to make this "a platform" — multi-shop, billing plans, integrations, dashboards, campaigns — put the urge down and keep typing Hinglish test cases instead. One shop counter until it beats one shop's chaos for real. We own the model later because we own the stamps today.

## Built so far

Layer 0 (sauda schema) + Layer 1 (the stamp) live here. Layers 2–5 (books of record, money, sarkar, API-for-everyone) are deliberately absent. First Layer 2 organ, after ~50 real stamps: night-cash reconciliation.

