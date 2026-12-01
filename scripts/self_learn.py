"""SELF-LEARN LOOP — duniya ne ye nahi dekha: ek dukaan ka munim jo khud
ko constitution ke against grade karta hai.

Ek command, poora sach:
  1. synth sauda (gym) lo, train/held-out me baanto
  2. TEACHER (frozen rule_parser) held-out par verdict de
  3. STUDENT (tiny transformer) train split par seekhe
  4. student propose kare, teacher se AGREEMENT filter ho:
     kind + pay_mode + qty-bag + raw_name-bag match = silver-eligible
  5. cycle-consistency: text halka scramble (nakad/cash, udhar/udhaar,
     vapas/vapas) -> teacher phir wahi sauda de? (constitution robustness)
  6. numbers PRINT — haath se likhe hue nahi, naap ke aate hain

Student kabhi stamp nahi karta. HAAN hi gate hai.

Use:
  .venv/bin/python scripts/self_learn.py                # poora loop
  .venv/bin/python scripts/self_learn.py --rows 60 --epochs 80   # jaldi
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.build_training_mix import gen_sauda          # noqa: E402
from scripts.silver_from_teacher import make_book, sauda_of  # noqa: E402
from scripts.train_munim import (canonical_sauda, generate_unit,  # noqa: E402
                                 train_unit)

TRAIN_DIR = ROOT / "data" / "train"
SYNTH_PATH = TRAIN_DIR / "sauda_synth.jsonl"

# halka scramble — wahi bolne ka doosra tareeka, matlab same
SCRAMBLE = [
    ("cash", "nakad"), ("nakad", "cash"),
    ("udhaar", "udhar"), ("udhar", "udhaar"),
    ("vapas", "vapas"), ("vapas", "wapas"), ("wapas", "vapas"),
    ("diye", "diya"),
]


def scramble(text: str) -> str:
    padded = f" {text} "                    # dono kaam padded par — warna
    for a, b in SCRAMBLE:                   # line ke aakhir ka shabd chhoot
        if f" {a} " in padded:              # jaata hai (aaj ka bug)
            padded = padded.replace(f" {a} ", f" {b} ", 1)
            break
    return padded.strip()


def _bags(sauda: dict) -> dict:
    lines = sauda.get("lines") or []
    return {
        "kind": sauda.get("kind"),
        "pay_mode": sauda.get("pay_mode"),
        "qty": sorted(ln.get("qty", 0) for ln in lines),
        "items": sorted(str(ln.get("raw_name", "")).lower() for ln in lines),
    }


def agree(student_json: str, teacher: dict) -> tuple[bool, dict]:
    """Agreement filter — sirf charaagar silver banta hai."""
    try:
        s = json.loads(student_json)
    except (json.JSONDecodeError, TypeError):
        return False, {"reason": "student JSON nahi"}
    a, b = _bags(s), _bags(teacher)
    fields = {
        "kind": a["kind"] == b["kind"],
        "pay_mode": a["pay_mode"] == b["pay_mode"],
        "qty": a["qty"] == b["qty"],
        "items": a["items"] == b["items"],
    }
    return all(fields.values()), fields


def run(rows_n: int, epochs: int, seed: int) -> dict:
    """Poora loop -> metrics dict. Test bhi yehi use karta hai."""
    import tempfile

    if SYNTH_PATH.exists():
        pool = [json.loads(l) for l in SYNTH_PATH.read_text(encoding="utf-8")
                .splitlines()][:rows_n]
    else:
        pool = gen_sauda(rows_n, seed=seed)
    split = max(1, int(len(pool) * 0.75))
    train_rows, held_rows = pool[:split], pool[split:]

    book = Path(tempfile.mkdtemp(prefix="bol-selflearn-")) / "book.db"
    make_book(book)
    try:
        # TEACHER: constitution ka verdict held-out par
        teacher = {}
        for r in held_rows:
            sauda, _q = sauda_of(r["text"])
            if sauda is not None:
                teacher[r["text"]] = sauda
    finally:
        pass                                    # scratch book yahin marega

    # STUDENT: sirf train split dekha
    model, vocab, loss = train_unit(train_rows, epochs=epochs, seed=seed)

    n_json = n_full = 0
    fields_acc = {"kind": 0, "pay_mode": 0, "qty": 0, "items": 0}
    n_cmp = 0
    for r in held_rows:
        t = r["text"]
        if t not in teacher:
            continue                            # teacher khud atka — skip
        n_cmp += 1
        out = generate_unit(model, vocab, t)
        try:
            json.loads(out)
            n_json += 1
        except (json.JSONDecodeError, TypeError):
            pass
        ok, fields = agree(out, teacher[t])
        n_full += ok
        if "reason" in fields:
            continue                        # student ka JSON hi toota
        for k, v in fields.items():
            fields_acc[k] += int(v)

    # CYCLE-CONSISTENCY: scramble -> teacher phir wahi sauda?
    n_cyc = n_cyc_ok = 0
    for r in held_rows:
        if r["text"] not in teacher:
            continue
        s_txt = scramble(r["text"])
        if s_txt == r["text"]:
            continue
        n_cyc += 1
        sauda2, _q = sauda_of(s_txt)
        if sauda2 is not None and _bags(sauda2) == _bags(teacher[r["text"]]):
            n_cyc_ok += 1

    pct = lambda a, b: round(a / b * 100, 1) if b else 0.0   # noqa: E731
    metrics = {
        "rows_train": len(train_rows), "rows_held": len(held_rows),
        "teacher_confident": n_cmp, "student_final_loss": round(loss, 4),
        "json_valid_pct": pct(n_json, n_cmp),
        "full_agreement_pct": pct(n_full, n_cmp),
        "kind_acc_pct": pct(fields_acc["kind"], n_cmp),
        "pay_mode_acc_pct": pct(fields_acc["pay_mode"], n_cmp),
        "qty_acc_pct": pct(fields_acc["qty"], n_cmp),
        "items_acc_pct": pct(fields_acc["items"], n_cmp),
        "cycle_consistency_pct": pct(n_cyc_ok, n_cyc), "cycle_n": n_cyc,
        "epochs": epochs, "seed": seed,
    }
    return metrics


def print_report(m: dict) -> None:
    print("=" * 58)
    print("BOL SELF-LEARN — student vs constitution (naapa hua sach)")
    print("=" * 58)
    print(f"  train/held-out      : {m['rows_train']}/{m['rows_held']} rows"
          f"  (epochs={m['epochs']}, seed={m['seed']})")
    print(f"  teacher confident   : {m['teacher_confident']} held-out par")
    print(f"  student final loss  : {m['student_final_loss']}")
    print(f"  student JSON sahi   : {m['json_valid_pct']}%")
    print(f"  KIND pehchana       : {m['kind_acc_pct']}%")
    print(f"  PAY_MODE pehchana   : {m['pay_mode_acc_pct']}%")
    print(f"  QTY bag match       : {m['qty_acc_pct']}%")
    print(f"  ITEM bag match      : {m['items_acc_pct']}%")
    print(f"  FULL agreement      : {m['full_agreement_pct']}%  "
          "<- itne hi silver-eligible")
    print(f"  cycle-consistency   : {m['cycle_consistency_pct']}% "
          f"(scrambled {m['cycle_n']} lines par teacher sthir)")
    print("-" * 58)
    print("  Student gym-trained hai; TEACHER hi stamp karta hai. HAAN")
    print("  aane tak ye numbers sirf itna kehte hain: loop zinda hai.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rows", type=int, default=240)
    ap.add_argument("--epochs", type=int, default=300)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    m = run(args.rows, args.epochs, args.seed)
    print_report(m)
    (TRAIN_DIR / "self_learn_report.json").write_text(
        json.dumps(m, indent=2), encoding="utf-8")
    print(f"  report -> {TRAIN_DIR / 'self_learn_report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
