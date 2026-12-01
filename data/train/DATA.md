# DATA.md — training khaad ka sach (2026-08-24)

Har source: license, URL, task-field, aur **kya NAHI hai**. Jo sauda nahi
hai wo kabhi sauda nahi likha jayega — nakli gold zeher hai.

| Source | License | URL | jsonl task | Sauda JSON allowed? | Kya NAHI hai |
|---|---|---|---|---|---|
| Amazon MASSIVE hi-IN | CC BY 4.0 | https://huggingface.co/datasets/AmazonScience/massive | `slotfill` | **NO** | ye billing nahi — voice-assistant (alarm/weather); sirf slot-discipline |
| Hinglish-TOP | Google research license (repo LICENSE.md) | https://github.com/google-research-datasets/Hinglish-TOP-Dataset | `parse` | **NO** | taxi/navigation domain; sirf code-mixed seq2seq skill |
| COMI-LINGUA NER | CC BY 4.0 | https://huggingface.co/datasets/LingoIITGN/COMI-LINGUA | `ner` | **NO** | news/ummi text; sirf party/jagah pehchanna |
| vocab_sauda generator | generated (Bol) | data/train/vocab_sauda.json | `sauda` (source=`bol_synth`) | YES, tag source=synth | asli counter nahi — templates; gold nahi |
| Teacher silver (rule_parser) | derived, local | scripts/silver_from_teacher.py | `sauda` (source=`teacher_silver`) | YES, source=teacher | HAAN nahi — teacher ki imaandat, insaan ne confirm nahi kiya |
| HAAN gold_pairs | Bol ki dukaan | app/gold.py | `sauda_gold` | YES — par **4–5 mahine khaali** | abhi kuch nahi; jab aaye to 70% mixer |
| Kathbath | CC0 (card text; HF tag cc-by-4.0 — ship se pehle pakka karo) | https://huggingface.co/datasets/ai4bharat/Kathbath | `asr` | ear ONLY | text-side sauda kabhi nahi; sirf kaan |
| IndicVoices | CC BY 4.0 (gated) | https://huggingface.co/datasets/ai4bharat/IndicVoices | `asr` | ear ONLY, Kathbath ke BAAD | default download OFF |
| Common Voice hi | CC0 | https://commonvoice.mozilla.org/en/terms | `asr` | ear smoke tests | chhota (26.7 hrs), sirf smoke |

## Niyam (jo toota to build kharab)

1. Har jsonl row par `task`, `source`, `license` — bina tag data training me nahi jaata.
2. Public skill data (slotfill/parse/ner) kabhi sauda JSON me convert nahi hota.
3. Download fail = exit non-zero + URL print + koi 0-byte "success" file nahi.
4. Gold/khata/GSTIN/shop-DB kabhi kisi HTTP API ko nahi jaate.
5. `gst.py` hi paisa banata hai; student sirf text JSON.

## Files

- `mix.jsonl` / `replay.jsonl` — bade dumps, gitignored (`data/` rule), har build par bante hain.
- `sauda_silver.jsonl`, `sauda_synth.jsonl`, `disagreements.jsonl` — bhi dumps (gitignored), `--verify` se jaanche jaati hai.
- `vocab_sauda.json` + ye DATA.md — **tracked in git** (`.gitignore` me `!` rules).
- `self_learn_report.json` — aakhri run ke naape hue numbers.
