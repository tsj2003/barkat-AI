"""Bol-munim ka training khaad — public datasets ko Bol ke format me.

Kya karta hai (sab REAL downloads, koi nakli data nahi):
  massive      Amazon MASSIVE hi-IN  (CC BY 4.0)  -> task=slotfill
               Hindi utterance -> intent + slots. Voice-assistant domain hai,
               sauda NAHI — isliye kabhi fake-sauda nahi banate, jaisa hai
               waisa skill-data (slot discipline).
  hinglish_top Google Hinglish-TOP   (research)   -> task=parse
               Roman Hinglish query -> semantic parse. Code-mixed seq2seq.
  comi         IITGN COMI-LINGUA NER (CC BY 4.0)  -> task=ner
               Hinglish/Devanagari token-NER, 3-annotator majority vote.
  sauda        OUR generator (data/train/vocab_sauda.json se, seeded RNG)
               -> task=sauda. Hinglish billing lines -> EXACTLY wahi JSON
               jo app/extractors/llm.py ka SYSTEM_PROMPT maangta hai. Har
               record pydantic-se validated; yehi Bol-munim ka asli target.

Output: data/train/{massive_hi,hinglish_top,comi_ner,sauda_synth,mix}.jsonl
Raw cache: data/train/raw/ (gitignored). Dobara chalao to download skip.

Use:
  .venv/bin/python scripts/build_training_mix.py            # sab kuch
  .venv/bin/python scripts/build_training_mix.py --verify   # sirf jaanch
  .venv/bin/python scripts/build_training_mix.py --sauda-n 8000 --seed 7
"""
from __future__ import annotations

import argparse
import ast
import csv
import io
import json
import random
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pydantic import BaseModel, Field, field_validator          # noqa: E402

TRAIN_DIR = ROOT / "data" / "train"
RAW_DIR = TRAIN_DIR / "raw"
VOCAB_PATH = TRAIN_DIR / "vocab_sauda.json"

MASSIVE_URL = ("https://amazon-massive-nlu-dataset.s3.amazonaws.com/"
               "amazon-massive-dataset-1.0.tar.gz")
MASSIVE_INNER = "1.0/data/hi-IN.jsonl"
HINGLISH_URLS = {
    split: ("https://raw.githubusercontent.com/google-research-datasets/"
            "Hinglish-TOP-Dataset/main/Dataset/Human%20Annotated%20Data/"
            f"{split}.tsv")
    for split in ("train", "validation", "test")
}
COMI_URLS = {
    name: ("https://raw.githubusercontent.com/lingo-iitgn/COMI-LINGUA/main/"
           f"NER_{name}.csv")
    for name in ("train", "test")
}

# The plug's contract — app/extractors/llm.py SYSTEM_PROMPT, word for word.
# Training target MUST match the inference contract, field for field.
PLUG_KINDS = ("sale", "return", "purchase", "purchase_return",
              "receipt", "payment", "contra")
PLUG_PAY = ("cash", "udhaar", "bank")


class PlugSauda(BaseModel):
    """Wahi JSON jo Bol-munim inference par dena seekhta hai."""
    kind: str
    party_raw: str = ""
    lines: list[dict] = Field(default_factory=list)
    pay_mode: str = "cash"
    promised_when: str = ""
    notes: str = ""

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in PLUG_KINDS:
            raise ValueError(f"kind '{v}' plug contract me nahi")
        return v

    @field_validator("pay_mode")
    @classmethod
    def _pay(cls, v: str) -> str:
        if v not in PLUG_PAY:
            raise ValueError(f"pay_mode '{v}' plug contract me nahi")
        return v


# ------------------------------------------------------------- downloads --

def _fetch(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"  ⬇  {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
    except Exception as e:
        tmp.unlink(missing_ok=True)          # 0-byte "success" kabhi nahi
        print(f"  ❌ DOWNLOAD FAIL: {url} — {e}", file=sys.stderr)
        raise SystemExit(2) from e
    tmp.rename(dest)
    return dest


def _massive_raw() -> Path:
    """Tarball se sirf hi-IN.jsonl nikaalo (39MB download, chhota hi hai)."""
    out = RAW_DIR / MASSIVE_INNER
    if out.exists():
        return out
    tar_path = _fetch(MASSIVE_URL, RAW_DIR / "massive.tar.gz")
    with tarfile.open(tar_path, "r:gz") as tar:
        member = tar.extractfile(MASSIVE_INNER)
        if member is None:
            raise RuntimeError(f"{MASSIVE_INNER} tarball me nahi mila")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(member.read())
    return out


def _hinglish_raw() -> list[Path]:
    return [_fetch(url, RAW_DIR / f"hinglish_top_{split}.tsv")
            for split, url in HINGLISH_URLS.items()]


def _comi_raw() -> list[Path]:
    return [_fetch(url, RAW_DIR / f"comi_ner_{name}.csv")
            for name, url in COMI_URLS.items()]


# ------------------------------------------------------------- converters --

def convert_massive(path: Path) -> list[dict]:
    """hi-IN utterance -> {text, intent, slots}. Quality gate: judgments ka
    mean intent/slots score >= 0.75 — kaam-keerat ke saath imaandaari."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        js = row.get("judgments") or []
        if js:
            mi = sum(j.get("intent_score", 0) for j in js) / len(js)
            ms = sum(j.get("slots_score", 0) for j in js) / len(js)
            if mi < 0.75 or ms < 0.75:
                continue
        slots: dict[str, list[str]] = {}
        for m in re.finditer(r"\[([a-z_]+) : ([^\]]*)\]",
                             row.get("annot_utt", "")):
            slots.setdefault(m.group(1), []).append(m.group(2).strip())
        out.append({"task": "slotfill", "source": "massive_hi",
                    "license": "CC BY 4.0",
                    "text": row["utt"], "intent": row["intent"],
                    "slots": slots})
    return out


def convert_hinglish_top(paths: list[Path]) -> list[dict]:
    """cs_query -> cs_parse (Roman Hinglish seq2seq). Jo row ke paas parse
    nahi, wo chhod do — khali target zeher hai."""
    out = []
    for path in paths:
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                cs_q = (row.get("cs_query") or "").strip()
                cs_p = (row.get("cs_parse") or "").strip()
                if not cs_q or not cs_p:
                    continue
                out.append({"task": "parse", "source": "hinglish_top",
                            "license": "Google research license "
                                       "(Hinglish-TOP, repo LICENSE.md)",
                            "text": cs_q, "parse": cs_p,
                            "domain": (row.get("domain") or "").strip()})
    return out


def convert_comi_ner(paths: list[Path]) -> list[dict]:
    """3 annotators ka majority (>=2) per token; spans banakar entities.
    Jahan token-alignment tootta hai wahan row chhod dete hain (ginta hai)."""
    out = []
    for path in paths:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                sentence = (row.get("Sentences") or "").strip()
                anns = []
                for col in ("Annotated by: Annotator 1",
                            "Annotated by: Annotator 2",
                            "Annotated by: Annotator 3"):
                    raw = (row.get(col) or "").strip()
                    if not raw:
                        continue
                    try:
                        anns.append(ast.literal_eval(raw))
                    except (ValueError, SyntaxError):
                        continue
                if len(anns) < 2 or not sentence:
                    continue
                n = min(len(a) for a in anns)
                entities: list[dict] = []
                cur_type, cur_words = None, []
                for i in range(n):
                    votes = [a[i].get("entity", "X") for a in anns[:n]]
                    label = max(set(votes), key=votes.count)
                    if votes.count(label) < 2 or label in ("X", "O"):
                        if cur_type and cur_words:      # span khatam: PEHLE
                            entities.append(            # likho, phir mitao
                                {"text": " ".join(cur_words),
                                 "type": cur_type})
                        cur_type, cur_words = None, []
                        continue
                    word = anns[0][i].get("word", "")
                    if label == cur_type:
                        cur_words.append(word)
                    else:
                        if cur_type and cur_words:
                            entities.append({"text": " ".join(cur_words),
                                             "type": cur_type})
                        cur_type, cur_words = label, [word]
                if cur_type and cur_words:
                    entities.append({"text": " ".join(cur_words),
                                     "type": cur_type})
                if entities:
                    out.append({"task": "ner", "source": "comi_lingua",
                                "license": "CC BY 4.0",
                                "text": sentence, "entities": entities})
    return out


# ------------------------------------------------- synthetic sauda maker --

def _load_vocab() -> dict:
    if not VOCAB_PATH.exists():
        raise RuntimeError(
            f"{VOCAB_PATH} nahi mila — ye generator ka shabd-kosh hai, "
            "code me vocab NAHI likhte")
    return json.loads(VOCAB_PATH.read_text(encoding="utf-8"))


def _money_words(rng: random.Random, vocab: dict) -> tuple[str, int]:
    words = rng.choice(list(vocab["amount_words"].items()))
    return words[0], words[1]


def _qty(rng: random.Random, vocab: dict, word_prob: float = 0.4) -> \
        tuple[str, float]:
    """(jaisa bola, number) — kabhi shabd, kabhi digit. EK number banata
    hai, do baar randint nahi (warna text aur sauda alag ho jaate)."""
    if rng.random() < word_prob:
        w, n = rng.choice(list(vocab["qty_words"].items()))
        return w, float(n)
    n = rng.randint(1, 60)
    return str(n), float(n)


def _party(rng: random.Random, vocab: dict) -> str:
    p = rng.choice(vocab["parties"])
    if rng.random() < 0.25:
        p = p.lower()                       # munim jaisa bolta hai
    return p


def _line(rng: random.Random, vocab: dict, with_rate: bool) -> tuple[dict, str]:
    """Ek sauda line: (plug-JSON, utterance tukda). Rate kabhi bhi invent
    nahi — vocab ki range se, ya missing (null => owner se poochhega)."""
    it = rng.choice(vocab["items"])
    q_txt, q_num = _qty(rng, vocab)
    if with_rate:
        rate = round(rng.uniform(*it["rate"]), 0)
        piece = f"{q_txt} {it['name']} {rate:g}"
        plug = {"raw_name": it["name"], "qty": q_num, "rate": rate}
    else:
        piece = f"{q_txt} {it['name']}"
        plug = {"raw_name": it["name"], "qty": q_num, "rate": None}
    return plug, piece


def _pay_suffix(rng: random.Random, vocab: dict, mode: str) -> str:
    return rng.choice(vocab["pay_suffix"][mode])


def gen_sauda(n: int, seed: int) -> list[dict]:
    """Hinglish billing line -> plug-contract sauda. Dono taraf humari,
    isliye pair pakka sahi. Har record PlugSauda se validated."""
    vocab = _load_vocab()
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        kind = rng.choice(PLUG_KINDS)
        party = _party(rng, vocab)
        when = rng.choice(vocab["when_words"]) if rng.random() < 0.12 else ""
        notes = rng.choice(vocab["notes_pool"]) if rng.random() < 0.15 else ""
        rec: dict = {"kind": kind, "party_raw": party, "lines": [],
                     "pay_mode": "cash", "promised_when": when, "notes": notes}
        if kind in ("sale", "purchase"):
            mode = rng.choices(PLUG_PAY, weights=[5, 4, 1])[0]
            rec["pay_mode"] = mode
            plug_line, piece = _line(rng, vocab, with_rate=rng.random() < 0.85)
            rec["lines"] = [plug_line]
            if kind == "sale":
                pay = _pay_suffix(rng, vocab, mode)
                text = rng.choice([
                    f"{party} ko {piece} {pay}",
                    f"{party} ko {piece} ke {pay}",
                    f"{piece} {party} ke naam {pay}",
                ])
            else:                            # purchase
                text = rng.choice([
                    f"{party} se {piece} udhaar",
                    f"{party} se {piece} ke khareede",
                    f"{party} se {piece} udhaar par",
                ])
        elif kind in ("return", "purchase_return"):
            rec["pay_mode"] = rng.choice(PLUG_PAY)
            plug_line, piece = _line(rng, vocab, with_rate=rng.random() < 0.4)
            rec["lines"] = [plug_line]
            verb = rng.choice(["vapas", "wapas", "return"])
            text = rng.choice([
                f"{party} ka {piece} {verb}",
                f"{party} ne {piece} {verb} kiya",
            ])
            if kind == "purchase_return":
                text = rng.choice([
                    f"{party} ko {piece} {verb} kiya",
                    f"{party} ko {piece} {verb}",
                ])
        else:                                # receipt / payment / contra
            amt_w, amt_n = _money_words(rng, vocab)
            if kind == "receipt":
                text = rng.choice([
                    f"{party} ne {amt_w} diye",
                    f"{party} se {amt_w} mile",
                    f"{party} ne {amt_w} cash diya",
                ])
            elif kind == "payment":
                text = rng.choice([
                    f"{party} ko {amt_w} diye",
                    f"{party} ko {amt_w} ka kharcha",
                ])
            else:                            # contra — party nahi hota
                rec["party_raw"] = ""
                text = rng.choice([
                    f"{amt_w} bank mein dale",
                    f"{amt_w} bank se nikaale",
                    f"bank mein {amt_w} jama kiye",
                ])
        PlugSauda.model_validate(rec)        # fail -> build fails. Theek hai.
        out.append({"task": "sauda", "source": "bol_synth",
                    "license": "generated (Bol vocab generator)",
                    "text": text, "sauda": rec})
    return out


# ------------------------------------------------------------------ main --

def _write(path: Path, rows: list[dict]) -> int:
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(rows)


def build(sauda_n: int, seed: int) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    counts = {}
    print("1/5 MASSIVE hi-IN (CC BY 4.0) — slot discipline")
    counts["massive_hi.jsonl"] = _write(TRAIN_DIR / "massive_hi.jsonl",
                                        convert_massive(_massive_raw()))
    print("2/5 Hinglish-TOP (Google Research) — code-mixed seq2seq")
    counts["hinglish_top.jsonl"] = _write(
        TRAIN_DIR / "hinglish_top.jsonl",
        convert_hinglish_top(_hinglish_raw()))
    print("3/5 COMI-LINGUA NER (CC BY 4.0) — party/jagah pehchanna")
    counts["comi_ner.jsonl"] = _write(TRAIN_DIR / "comi_ner.jsonl",
                                      convert_comi_ner(_comi_raw()))
    print(f"4/5 sauda generator (seed={seed}, n={sauda_n}) — asli target")
    counts["sauda_synth.jsonl"] = _write(TRAIN_DIR / "sauda_synth.jsonl",
                                         gen_sauda(sauda_n, seed))
    print("5/5 mix.jsonl — sab jodkar")
    total = 0
    with open(TRAIN_DIR / "mix.jsonl", "w", encoding="utf-8") as mix:
        for name in counts:
            for line in (TRAIN_DIR / name).read_text(encoding="utf-8") \
                    .splitlines():
                mix.write(line + "\n")
                total += 1
    counts["mix.jsonl"] = total
    return counts


def verify() -> int:
    """Har line wapas parho, schema-tight jaanch. Ek bhi kharab = exit 1."""
    bad = 0
    for name, checker in (
        ("massive_hi.jsonl", lambda r: r["task"] == "slotfill"
            and bool(r["text"]) and isinstance(r["slots"], dict)),
        ("hinglish_top.jsonl", lambda r: r["task"] == "parse"
            and bool(r["text"]) and "[IN:" in r["parse"]),
        ("comi_ner.jsonl", lambda r: r["task"] == "ner"
            and bool(r["text"]) and len(r["entities"]) >= 1),
        ("sauda_synth.jsonl", lambda r: r["task"] == "sauda"
            and PlugSauda.model_validate(r["sauda"]) is not None),
    ):
        path = TRAIN_DIR / name
        if not path.exists():
            print(f"  ❌ {name}: file hi nahi — pehle build chalao")
            bad += 1
            continue
        n = ok = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            n += 1
            try:
                if checker(json.loads(line)):
                    ok += 1
                else:
                    bad += 1
            except Exception:                                    # noqa: BLE001
                bad += 1
        print(f"  {'✅' if ok == n else '❌'} {name}: {ok}/{n} theek")
    print("VERIFY: PASS" if bad == 0 else f"VERIFY: FAIL ({bad} kharab)")
    return 0 if bad == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sauda-n", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--verify", action="store_true",
                    help="sirf maujooda output jaacho, kuch banao mat")
    args = ap.parse_args()
    if args.verify:
        return verify()
    TRAIN_DIR.mkdir(parents=True, exist_ok=True)
    counts = build(args.sauda_n, args.seed)
    for name, n in counts.items():
        print(f"  ✅ {name}: {n} records")
    sample = json.loads((TRAIN_DIR / "sauda_synth.jsonl")
                        .read_text(encoding="utf-8").splitlines()[0])
    print("\nnamune (sauda):")
    print("  bola :", sample["text"])
    print("  sauda:", json.dumps(sample["sauda"], ensure_ascii=False))
    return verify()


if __name__ == "__main__":
    sys.exit(main())
