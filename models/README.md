# models/ — Bol-kaan aur Bol-munim ke liye ghar

**Honesty first: there are no trained weights on disk today.** Bol runs
fully on `app/rule_parser.py` (Bol-munim v0, deterministic, offline) and
the browser's Web Speech ear (v0). Nothing here is required to stamp bills.

## What lands here later

### Bol-kaan (the ear) — `models/bol-kaan`
Fine-tune an Indic ASR checkpoint (ai4bharat IndicConformer class; see
RESEARCH.md §8) on hold-to-speak WAVs plus the transcripts the owner
accepted at the counter. CPU-first target: Hindi/Hinglish shop noise.
Driver: `app/extractors/local_stt.py` — set `STT_DRIVER=local` and drop the
checkpoint at `LOCAL_STT_PATH` (default `models/bol-kaan`). Missing path =
browser ear, silently.

### Bol-munim (the extractor) — `models/bol-munim.gguf`
A small local model (GGUF / LoRA on a Hindi-capable 3B–8B) trained on
`data/gold/gold.jsonl` — the gold pairs written on every HAAN. Output is
sauda JSON only, same schema as the rule parser. It never computes money
and never sees the ledger. Driver: `app/extractors/local_llm.py` — set
`EXTRACTOR_LLM=local`; missing file = rules-only, silently.

## How a shop with no GPU runs

Rules + browser speech. That's the product today and it stamps fine with
an empty `.env` and this folder empty.

## House rules

- No weight binaries in git (`*.gguf`, checkpoints are ignored).
- Do not commit a random GGUF "to have something here".
- Gold stays local. Never send `gold.jsonl` to any HTTP API.
