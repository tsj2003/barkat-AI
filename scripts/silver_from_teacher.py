"""SILVER — the constitution teaches. No GPT, no cloud, no rented plug.

The frozen rule_parser (app/rule_parser.py) is Bol's TEACHER until real
HAAN gold exists (4-5 months of counter stamps). Every line it parses
with ZERO questions and a fully-resolved sauda becomes a SILVER pair:
text -> plug-contract sauda JSON. Lines it cannot resolve go to
disagreements.jsonl for HUMANS to look at — never into training.

Runs fully in-process against a SCRATCH book seeded from
data/train/vocab_sauda.json. No uvicorn, no shop book touched, no network.

Use:
  .venv/bin/python scripts/silver_from_teacher.py                 # synth se
  .venv/bin/python scripts/silver_from_teacher.py --in mere_lines.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, kitab, settings                    # noqa: E402
from app.extract import hear                            # noqa: E402
from app.models import MONEY_KINDS                      # noqa: E402
from scripts.build_training_mix import PlugSauda, VOCAB_PATH  # noqa: E402

TRAIN_DIR = ROOT / "data" / "train"
SILVER_LICENSE = "derived (Bol rule_parser teacher, frozen constitution)"


def make_book(book_path: Path) -> None:
    """Scratch book + catalog exactly as the vocab speaks it. NO last_rate:
    the teacher must never invent a bhav — a line without a spoken rate
    stays a question, and questions are never silver."""
    settings.database_path = str(book_path)
    db.reset()
    from app.migrations import run as migrate
    migrate(db.get_conn(), seed_catalog=False)
    vocab = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
    for name in vocab["parties"]:
        kitab.create_party(name)
    for it in vocab["items"]:
        kitab.create_sku(it["name"], unit=it["unit"], aliases=[it["name"]])


def sauda_of(text: str) -> tuple[dict | None, list[str]]:
    """Teacher's verdict: plug-contract sauda or the questions that block."""
    d = hear(text)
    if d.questions:
        return None, d.questions
    walk_in = (
        d.kind in ("sale", "return")
        and d.pay_mode in ("cash", "bank")
        and d.party.status != "resolved"
        and bool((d.party.raw or d.party.name or "").strip())
        and d.party.status != "ambiguous"
    )
    if d.kind != "contra" and d.party.status != "resolved" and not walk_in:
        return None, ["party unresolved"]
    if d.kind in MONEY_KINDS:
        if d.amount_paise <= 0:
            return None, ["rakam zero"]
    else:
        if not d.lines:
            return None, ["lines khaali"]
        for ln in d.lines:
            if ln.qty <= 0:
                return None, [f"qty zero: {ln.raw_name}"]
            if ln.rate is None:
                return None, [f"bhav nahi: {ln.raw_name}"]
    sauda = PlugSauda(
        kind=d.kind,
        party_raw="" if d.kind == "contra"
        else (d.party.raw or d.party.name),
        lines=[{"raw_name": ln.raw_name, "qty": ln.qty, "rate": ln.rate}
               for ln in d.lines],
        pay_mode=d.pay_mode,
        promised_when=d.promised_when,
        notes=d.notes,
    )
    return sauda.model_dump(), []


def mine(texts: list[str]) -> tuple[list[dict], list[dict]]:
    """-> (silver rows, disagreement rows). Plug FORCED off: the teacher is
    the constitution, never a rented model."""
    settings.extractor_llm = "none"
    silver, disagree = [], []
    for text in texts:
        text = (text or "").strip()
        if not text:
            continue
        sauda, questions = sauda_of(text)
        if sauda is not None:
            silver.append({"task": "sauda", "source": "teacher_silver",
                           "license": SILVER_LICENSE,
                           "text": text, "sauda": sauda})
        else:
            disagree.append({"text": text, "questions": questions})
    return silver, disagree


def _texts_from(path: Path) -> list[str]:
    texts = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        texts.append(row["text"] if isinstance(row, dict) else str(row))
    return texts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--in", dest="inp", default=str(TRAIN_DIR / "sauda_synth.jsonl"))
    ap.add_argument("--out", default=str(TRAIN_DIR / "sauda_silver.jsonl"))
    ap.add_argument("--disagree", default=str(TRAIN_DIR / "disagreements.jsonl"))
    ap.add_argument("--limit", type=int, default=0, help="0 = sab")
    args = ap.parse_args()

    inp = Path(args.inp)
    if not inp.exists():
        print(f"❌ input nahi mila: {inp}", file=sys.stderr)
        return 2
    texts = _texts_from(inp)
    if args.limit:
        texts = texts[:args.limit]

    book = Path(tempfile.mkdtemp(prefix="bol-silver-")) / "book.db"
    make_book(book)
    try:
        silver, disagree = mine(texts)
    finally:
        db.reset()

    with open(args.out, "w", encoding="utf-8") as f:
        for r in silver:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(args.disagree, "w", encoding="utf-8") as f:
        for r in disagree:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    reasons: dict[str, int] = {}
    for d in disagree:
        for q in d["questions"]:
            key = q.split(":")[0][:40]
            reasons[key] = reasons.get(key, 0) + 1
    print(f"teacher: rule_parser (constitution, plug=none)")
    print(f"  ✅ silver      : {len(silver)}/{len(texts)}  -> {args.out}")
    print(f"  ⚠️  disagreements: {len(disagree)}          -> {args.disagree}")
    for key, n in sorted(reasons.items(), key=lambda kv: -kv[1])[:5]:
        print(f"     - {key}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
