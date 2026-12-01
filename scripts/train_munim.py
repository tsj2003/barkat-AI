"""Bol-munim ka trainer. Do raaste:

  --base unit   (default) TINY 2-layer transformer, word-level, CPU/MPS.
                200 synth rows par loop PROOF hota hai — ye PRODUCTION
                MODEL NAHI hai. Checkpoint honest-refuse hota hai (neeche).
  --base qwen3-0.6b   ASLI student: Qwen3-0.6B-Instruct (Apache-2.0) par
                LoRA (r=16, alpha=32, fp32, MPS). transformers+peft chahiye
                aur ~1.2GB download. Na ho to clearly bolta hai — chupchaap
                nakli success kabhi nahi.

Student sirf TEXT JSON emit karta hai — plug contract (llm.py SYSTEM_PROMPT).
Paise gst.py banata hai, model kabhi nahi. Base weights frozen (LoRA only).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TRAIN_DIR = ROOT / "data" / "train"
UNIT_DIR = ROOT / "models" / "checkpoints" / "bol-munim-unit"
QWEN_DIR = ROOT / "models" / "adapters" / "bol-munim-qwen"
BASE_ID = "Qwen/Qwen3-0.6B"          # Apache-2.0 — RESEARCH.md me dated note

PAD, BOS, EOS, SEP, UNK = "<pad>", "<bos>", "<eos>", "<sep>", "<unk>"


def canonical_sauda(sauda: dict) -> str:
    """Ek hi tarika target likhne ka — training aur inference same format."""
    return json.dumps(sauda, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def build_vocab(rows: list[dict], min_freq: int = 1) -> dict[str, int]:
    from collections import Counter
    c = Counter()
    for r in rows:
        c.update((r["text"].lower() + " " + canonical_sauda(r["sauda"])).split())
    toks = [PAD, BOS, EOS, SEP, UNK] + [w for w, n in c.items()
                                        if n >= min_freq and w not in
                                        (PAD, BOS, EOS, SEP, UNK)]
    return {w: i for i, w in enumerate(toks)}


def encode(text: str, target: str, vocab: dict, max_len: int = 96) -> \
        tuple[list[int], list[int]]:
    """(prompt tokens, target tokens). Loss sirf target par."""
    p = [vocab[BOS]] + [vocab.get(w, vocab[UNK])
                        for w in text.lower().split()][:max_len // 2] \
        + [vocab[SEP]]
    t = [vocab.get(w, vocab[UNK]) for w in target.split()][:max_len // 2] \
        + [vocab[EOS]]
    return p, t


# ------------------------------------------------------------- unit model --

def _causal(n: int, device) -> object:
    import torch
    return torch.triu(torch.ones(n, n, device=device) * float("-inf"), 1)


class TinyMunim:
    """Decoder-only: emb -> pos -> 2 x TransformerEncoderLayer(causal)
    -> lm_head. ~80k params. Loop-proof ke liye, production ke liye nahi."""

    def __init__(self, vocab_size: int, d: int = 64, layers: int = 2):
        import torch
        self.torch = torch
        self.d = d
        self.vocab_size = vocab_size
        self.emb = torch.nn.Embedding(vocab_size, d)
        self.pos = torch.nn.Embedding(256, d)
        layer = torch.nn.TransformerEncoderLayer(
            d_model=d, nhead=2, dim_feedforward=128, batch_first=True,
            norm_first=True)
        self.blocks = torch.nn.TransformerEncoder(layer, num_layers=layers)
        self.head = torch.nn.Linear(d, vocab_size)
        self.params = [self.emb.weight, self.pos.weight,
                       *self.blocks.parameters(),
                       self.head.weight, self.head.bias]

    def logits(self, idx):
        t = self.torch
        x = self.emb(idx) + self.pos(t.arange(idx.shape[1], device=idx.device))
        x = self.blocks(x, mask=_causal(idx.shape[1], idx.device))
        return self.head(x)

    def save(self, out: Path, meta: dict) -> None:
        import torch
        out.mkdir(parents=True, exist_ok=True)
        state = {"emb.weight": self.emb.weight.detach(),
                 "pos.weight": self.pos.weight.detach(),
                 **{f"blocks.{k}": v.detach()
                    for k, v in self.blocks.state_dict().items()},
                 "head.weight": self.head.weight.detach(),
                 "head.bias": self.head.bias.detach()}
        torch.save({"state": state, "config": {
            "vocab_size": self.vocab_size, "d": self.d}}, out / "model.pt")
        (out / "manifest.json").write_text(json.dumps({
            "format": "bol-munim-unit",           # local_llm isko REFUSE karta hai
            "note": "loop-proof demo checkpoint — PRODUCTION MODEL NAHI",
            **meta}, ensure_ascii=False, indent=2), encoding="utf-8")


def train_unit(rows: list[dict], epochs: int, seed: int, d: int = 64):
    """rows: [{text, sauda}] -> (TinyMunim, vocab, final_loss). CPU, seconds."""
    import torch
    torch.manual_seed(seed)
    rng = random.Random(seed)
    vocab = build_vocab(rows)
    model = TinyMunim(len(vocab), d=d)
    opt = torch.optim.Adam(model.params, lr=3e-3)
    pairs = [encode(r["text"], canonical_sauda(r["sauda"]), vocab)
             for r in rows]
    loss_fn = torch.nn.CrossEntropyLoss(ignore_index=vocab[PAD])
    final = 0.0
    for _ in range(epochs):
        rng.shuffle(pairs)
        total, n = 0.0, 0
        for p, t in pairs:
            seq = torch.tensor([p + t])
            lg = model.logits(seq)[:, :-1]
            tgt = seq[:, 1:]
            # loss sirf target hisse par: prompt positions hata do
            plen = len(p) - 1
            lg_t, tgt_t = lg[:, plen:], tgt[:, plen:]
            loss = loss_fn(lg_t.reshape(-1, len(vocab)),
                           tgt_t.reshape(-1))
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += float(loss)
            n += 1
        final = total / max(n, 1)
    return model, vocab, final


def generate_unit(model: TinyMunim, vocab: dict, text: str,
                  max_new: int = 80) -> str:
    """Greedy decode. Inference wrapper — self_learn isko use karta hai."""
    import torch
    inv = {i: w for w, i in vocab.items()}
    p = [vocab[BOS]] + [vocab.get(w, vocab[UNK])
                        for w in text.lower().split()] + [vocab[SEP]]
    idx = torch.tensor([p])
    with torch.no_grad():
        for _ in range(max_new):
            lg = model.logits(idx)[:, -1]
            nxt = int(lg.argmax())
            if nxt == vocab[EOS]:
                break
            idx = torch.cat([idx, torch.tensor([[nxt]])], dim=1)
    return " ".join(inv[int(i)] for i in idx[0][len(p):])


# ------------------------------------------------------------- real base --

def train_qwen(rows: list[dict], epochs: int, seed: int) -> int:
    """ASLI LoRA path — Qwen3-0.6B (Apache-2.0), fp32, MPS/CPU, r=16.
    Libs/model na ho to imaandaari se bolta hai; nakli success nahi."""
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        import peft  # noqa: F401
    except ImportError as e:
        print(f"❌ real base ke liye missing: {e}", file=sys.stderr)
        print("   pip install transformers peft   # phir ~1.2GB model download")
        print("   (unit trainer wahi loop aaj proof kar deta hai)")
        return 2
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import LoraConfig, get_peft_model
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(BASE_ID)
    model = AutoModelForCausalLM.from_pretrained(BASE_ID, torch_dtype=torch.float32)
    lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj"])
    model = get_peft_model(model, lora)          # base FROZEN, adapters seekhte
    model.to(device).train()
    texts = [f"Bol: {r['text']}\nSauda: {canonical_sauda(r['sauda'])}"
             for r in rows]
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],
                            lr=1e-4)
    for ep in range(epochs):
        for t in texts:
            enc = tok(t, return_tensors="pt", truncation=True,
                      max_length=128).to(device)
            out = model(**enc, labels=enc["input_ids"])
            opt.zero_grad()
            out.loss.backward()
            opt.step()
        print(f"  epoch {ep + 1}/{epochs} loss {float(out.loss):.4f}")
    QWEN_DIR.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(QWEN_DIR)
    print(f"✅ LoRA adapters -> {QWEN_DIR} (GGUF export: llama.cpp "
          f"convert_lora_to_gguf.py — RESEARCH.md me dated note)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", choices=["unit", "qwen3-0.6b"], default="unit")
    ap.add_argument("--data", default=str(TRAIN_DIR / "replay.jsonl"))
    ap.add_argument("--rows", type=int, default=200)
    ap.add_argument("--epochs", type=int, default=300)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    data = Path(args.data)
    if not data.exists():
        print(f"❌ {data} nahi — pehle mix_replay chalao", file=sys.stderr)
        return 2
    rows = [json.loads(l) for l in data.read_text(encoding="utf-8").splitlines()
            if l.strip() and json.loads(l).get("task") == "sauda"]
    rows = rows[:args.rows]
    if len(rows) < 10:
        print(f"❌ sauda rows kam hain ({len(rows)}) — silver/synth banao",
              file=sys.stderr)
        return 2

    if args.base == "qwen3-0.6b":
        return train_qwen(rows, args.epochs, args.seed)

    model, vocab, loss = train_unit(rows, args.epochs, args.seed)
    model.save(UNIT_DIR, {"rows": len(rows), "epochs": args.epochs,
                          "seed": args.seed, "final_loss": round(loss, 4),
                          "vocab_size": len(vocab)})
    print(f"✅ UNIT checkpoint -> {UNIT_DIR}")
    print(f"   rows={len(rows)} epochs={args.epochs} final_loss={loss:.4f}")
    print("   (ye LOOP PROOF hai — production model nahi; local_llm ise "
          "imaandaari se refuse karta hai)")
    # ek namuna generation, haath se likha hua NAHI
    sample = rows[0]
    out = generate_unit(model, vocab, sample["text"])
    print(f"   namuna: {sample['text'][:40]!r} -> {out[:80]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
