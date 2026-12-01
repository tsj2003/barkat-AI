"""REHEARSAL BUFFER — the gym must survive the gold.

Jab 4-5 mahine baad asli HAAN gold aayega, ek naya fine-tune usse
overfit ho sakta hai (catastrophic forgetting). Isliye har training mix
me rehearsal: gold 70 / silver 20 / public-skill 10. Gold ke bina (aaj):
silver 70 / skill 30. Jo pool khaali hai uska wazan baaki me bant jaata
hai — koi chuppi nahi, composition print hota hai. Deterministic seed.

Use:
  .venv/bin/python scripts/mix_replay.py                 # -> replay.jsonl
  .venv/bin/python scripts/mix_replay.py --max-n 8000 --seed 7
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAIN_DIR = ROOT / "data" / "train"

GOLD = TRAIN_DIR / "sauda_gold.jsonl"          # HAAN pairs — abhi khaali
SILVER = TRAIN_DIR / "sauda_silver.jsonl"      # teacher (rule_parser)
SKILL = [TRAIN_DIR / "sauda_synth.jsonl",      # generator (tagged synth)
         TRAIN_DIR / "massive_hi.jsonl",       # public skill: slotfill
         TRAIN_DIR / "hinglish_top.jsonl",     # public skill: parse
         TRAIN_DIR / "comi_ner.jsonl"]         # public skill: ner

WITH_GOLD = {"gold": 0.70, "silver": 0.20, "skill": 0.10}
WITHOUT_GOLD = {"gold": 0.00, "silver": 0.70, "skill": 0.30}


def _pool(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8")
            .splitlines() if l.strip()]


def mix(pools: dict[str, list[dict]], weights: dict[str, float],
        max_n: int, seed: int) -> tuple[list[dict], dict[str, int], set[str]]:
    """Deterministic mix. Jo pool apna wazan jhel nahi pata (kam rows) uska
    bacha hua wazan baaki pools me unke nisbat bant jaata hai — aur
    starved pools report hote hain: mixer chupchaap jhooth nahi bolta.
    Sab khaali -> SystemExit (khaami mix kabhi nahi likhte)."""
    rng = random.Random(seed)
    live = {k: list(v) for k, v in pools.items() if v}   # caller ki list
    if not live:                                         # kabhi mutate nahi
        raise SystemExit("❌ sab pools khaali — pehle build/silver chalao")
    avail = {k: len(v) for k, v in live.items()}
    total = min(max_n, sum(avail.values()))
    w = {k: weights[k] for k in live}
    wsum = sum(w.values())
    want = {k: w[k] / wsum * total for k in live}
    starved: set[str] = set()
    for _ in range(len(live) + 1):
        over = {k: want[k] - avail[k] for k in live if want[k] > avail[k]}
        if not over:
            break
        spare = {k: avail[k] - want[k] for k in live if want[k] < avail[k]}
        if not spare or sum(spare.values()) <= 0:
            break
        excess = sum(over.values())
        for k in over:
            want[k] = avail[k]
            starved.add(k)
        spare_total = sum(spare.values())
        for k, s in spare.items():
            want[k] += excess * s / spare_total
    want = {k: round(v) for k, v in want.items()}
    drift = total - sum(want.values())
    if drift:
        biggest = max(live, key=lambda k: avail[k] - want[k])
        want[biggest] += drift
    picked: list[dict] = []
    for k in live:
        rng.shuffle(live[k])
        picked.extend(live[k][:want[k]])
    rng.shuffle(picked)
    return picked, {k: want.get(k, 0) for k in pools}, starved


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--max-n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(TRAIN_DIR / "replay.jsonl"))
    args = ap.parse_args()

    pools = {"gold": _pool(GOLD), "silver": _pool(SILVER),
             "skill": [r for p in SKILL for r in _pool(p)]}
    weights = WITH_GOLD if pools["gold"] else WITHOUT_GOLD
    rows, got, starved = mix(pools, weights, args.max_n, args.seed)

    with open(args.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"replay.jsonl: {len(rows)} rows (seed={args.seed})")
    for k, n in got.items():
        pct = n / len(rows) * 100 if rows else 0
        src = f"{weights[k]:.0%} maanga" if pools[k] else "khaali"
        if k in starved:
            src += " — QUOTA ADHURA, pool chhota hai"
        print(f"  {k:7s}: {n:6d}  ({pct:4.1f}%)  [{src}]")
    if not pools["gold"]:
        print("  (gold abhi nahi — HAAN ke aane par ye mixer khud 70/20/10 "
              "ho jayega)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
