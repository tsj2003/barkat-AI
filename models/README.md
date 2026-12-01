# models/ — Bol-kaan aur Bol-munim ke liye ghar

**Status line (2026-08-24): student is GYM-TRAINED; the TEACHER still
stamps.** `app/rule_parser.py` (constitution) hi bills stamp karta hai.
Neeche jo checkpoints hain wo self-learn LOOP ke proofs hain — production
weights NAHI. Jab tak asli HAAN gold nahi aata (4–5 mahine), Bol-munim
"production" shabd ka istemaal mana hai.

## Aaj kya chala (naapa hua, chaha hua nahi)

| Command | Natija |
|---|---|
| `scripts/build_training_mix.py` | 52,348 rows (MASSIVE 12,626 / Hinglish-TOP 10,896 / COMI 24,826 / synth 4,000), license-tagged, verify PASS |
| `scripts/silver_from_teacher.py --limit 400` | 201 silver, 199 disagreements (plug forced OFF) |
| `scripts/mix_replay.py` | 20,000 rows; silver quota-starved — mixer khud bolta hai |
| `scripts/train_munim.py --base unit` | 2-layer, 200×300 epochs, loss 0.1431; checkpoint `checkpoints/bol-munim-unit/` (local_llm REFUSE karta hai) |
| `scripts/self_learn.py` | student: 93.1% valid JSON, **37.9% full agreement** vs teacher; cycle-consistency **100%** — `data/train/self_learn_report.json` |
| `scripts/train_kaan.py --smoke` | tone fixtures par 100% held-out — audio→loss→checkpoint loop proof (ASR NAHI) |

## What lands here later

### Bol-kaan (the ear) — `models/bol-kaan`
Fine-tune an Indic ASR checkpoint on hold-to-speak WAVs plus the transcripts
the owner accepted at the counter. CPU-first target: Hindi/Hinglish shop
noise. Free, khule checkpoints jo license-clean hain (Aug 2026 research):

- `ai4bharat/indic-conformer-600m-multilingual` — **MIT**, 600M, saare 22
  scheduled languages; pehli pasand.
- Whisper-small Hindi fine-tunes (fallback): `bohraanuj23/whisper-small-hindi`
  (**Apache-2.0**), `kingabzpro/whisper-small-hi-cv` (WER ~14% Common Voice).
- Distil-whisper nahi — English-only hai.

Driver: `app/extractors/local_stt.py` — set `STT_DRIVER=local` and drop the
checkpoint at `LOCAL_STT_PATH` (default `models/bol-kaan`). Missing path =
browser ear, silently.

### Bol-munim (the extractor) — `models/bol-munim.gguf`
A small local model (GGUF / LoRA) trained on `data/gold/gold.jsonl` — the
gold pairs written on every HAAN (aaj tak koi spoken-Hinglish billing
dataset publicly nahi hai; ye data sach me naya hai). License-clean base:

- **Qwen3 0.6B / 1.7B / 4B Instruct** — **Apache-2.0**, Hindi included.
- BACHKE raho: Qwen2.5-3B (non-commercial), Sarvam-1 (non-commercial),
  Gemma family (terms fine-tunes ko infect karte hain).

Output is sauda JSON only, same schema as the rule parser. It never
computes money and never sees the ledger. Driver:
`app/extractors/local_llm.py` — set `EXTRACTOR_LLM=local`; missing file =
rules-only, silently. HF free inference credits (~$0.10/month) sirf demo
ke liye — dependency kabhi nahi.

## How a shop with no GPU runs

Rules + browser speech. That's the product today and it stamps fine with
an empty `.env` and this folder empty.

## Shop-private adapters (slot ready, khaali theek hai)

`models/adapters/<shop_slug>/` — jab HAAN gold aayega, har dukaan ka
apna LoRA adapter yahan baithega. Gupta ke parties Sharma ki kitab me
kabhi nahi milte. `models/adapters/README.md` me niyam likhe hain.

## House rules

- No weight binaries in git (`*.gguf`, checkpoints are ignored).
- Do not commit a random GGUF "to have something here".
- Gold stays local. Never send `gold.jsonl` to any HTTP API.
