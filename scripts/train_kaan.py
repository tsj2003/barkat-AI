"""Bol-kaan (ear) ka trainer. Do raaste:

  --smoke   FIXTURE wavs (sine-tone patterns, stdlib wave se bane) par ek
            chhota conv net — ye ASR NAHI hai. Sirf ye proof ki audio ->
            features -> loss -> checkpoint ka loop zinda hai, bina kisi
            download ke. Checkpoint honest-refuse hota hai.
  --with-kathbath      documented command print (CC0, 1684 hrs) — download
            aaj nahi, CI crush nahi.
  --with-indicvoices   documented command (CC BY 4.0, gated) — DEFAULT OFF.

Asli ear ka plan: IndicConformer-600M (MIT) + Kathbath (CC0) — RESEARCH.md
me dated citations. MMS/Whisper Hindi par haar gaye the (WER 38.9 vs 15.0).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURE_DIR = ROOT / "data" / "train" / "raw" / "kaan_fixture"
UNIT_DIR = ROOT / "models" / "checkpoints" / "bol-kaan-unit"
SR = 16000
CLASSES = {"neeche": 220.0, "beech": 440.0, "upar": 880.0}


def _write_wav(path: Path, cls: str, seed: int) -> None:
    """Ek 'bol': class ki base tone + chhota pattern + halka shor."""
    import struct
    rng = random.Random(seed)
    f0 = CLASSES[cls]
    n = int(SR * 0.8)
    frames = []
    for i in range(n):
        t = i / SR
        gate = 1.0 if 0.1 < t < 0.7 else 0.05        # bol ke beech chuppi
        wobble = 1.0 + 0.02 * math.sin(2 * math.pi * (3 + rng.random()) * t)
        v = 0.4 * gate * math.sin(2 * math.pi * f0 * wobble * t)
        v += 0.05 * (rng.random() * 2 - 1)           # shop-noise
        frames.append(int(max(-1, min(1, v)) * 32767))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", x) for x in frames))


def _read_wav(path: Path) -> list[float]:
    import wave
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    import struct
    return [x / 32768.0 for x in struct.unpack(f"<{len(raw)//2}h", raw)]


def _features(pcm: list[float], n_mels: int = 32):
    """Log-magnitude STFT bands, time-frames x n_mels — pure torch."""
    import torch
    x = torch.tensor(pcm)
    frame, hop = 400, 200
    n = (len(x) - frame) // hop
    win = torch.hann_window(frame)
    spec = torch.stack([torch.abs(torch.fft.rfft(x[i * hop:i * hop + frame] * win))
                        for i in range(n)])                    # n x freq
    freqs = torch.linspace(0, spec.shape[1] - 1, n_mels + 2).long()
    bands = torch.stack([spec[:, freqs[j]:max(freqs[j] + 1, freqs[j + 1])]
                         .mean(dim=1) for j in range(n_mels)], dim=1)
    f = torch.log1p(bands)
    return (f - f.mean()) / (f.std() + 1e-6)                   # normalize


def smoke(n_per_class: int = 40, epochs: int = 25, seed: int = 0) -> dict:
    import torch
    torch.manual_seed(seed)
    rng = random.Random(seed)
    names = sorted(CLASSES)
    data = []
    for ci, cls in enumerate(names):
        for k in range(n_per_class):
            wav = FIXTURE_DIR / f"{cls}_{k:02d}.wav"
            if not wav.exists():
                _write_wav(wav, cls, seed * 1000 + ci * 100 + k)
            data.append((_read_wav(wav), ci))
    rng.shuffle(data)
    cut = int(len(data) * 0.75)
    net = torch.nn.Sequential(
        torch.nn.Conv1d(32, 48, 5, padding=2), torch.nn.ReLU(),
        torch.nn.Conv1d(48, 48, 5, padding=2), torch.nn.ReLU(),
        torch.nn.AdaptiveAvgPool1d(1), torch.nn.Flatten(),
        torch.nn.Linear(48, len(names)))
    opt = torch.optim.Adam(net.parameters(), lr=3e-3)
    feats = [(_features(p).T, ci) for p, ci in data]           # n_mels x T
    loss_fn = torch.nn.CrossEntropyLoss()
    for _ in range(max(epochs, 80)):
        for f, ci in feats[:cut]:
            loss = loss_fn(net(f.unsqueeze(0)), torch.tensor([ci]))
            opt.zero_grad()
            loss.backward()
            opt.step()
    correct = sum(int(net(f.unsqueeze(0)).argmax() == ci)
                  for f, ci in feats[cut:])
    acc = correct / max(len(feats) - cut, 1)
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    torch.save({"state": net.state_dict()}, UNIT_DIR / "model.pt")
    (UNIT_DIR / "manifest.json").write_text(json.dumps({
        "format": "bol-kaan-unit",            # local_stt isko REFUSE karta hai
        "note": "ear-loop proof (tone fixtures) — ASR NAHI. Asli ear: "
                "IndicConformer + Kathbath, RESEARCH.md me dated plan.",
        "classes": names, "held_out_accuracy": round(acc, 3),
        "seed": seed}, indent=2), encoding="utf-8")
    print(f"✅ UNIT ear checkpoint -> {UNIT_DIR}")
    print(f"   held-out accuracy (tone fixtures): {acc:.0%}")
    print("   (ye ASR NAHI hai — sirf audio->loss->checkpoint loop ka proof;")
    print("    local_stt ise imaandaari se refuse karta hai, browser ear chalega)")
    return {"held_out_accuracy": acc, "n": len(data)}


def _doc(which: str) -> int:
    if which == "kathbath":
        print("""Kathbath (CC0, 1,684 hrs, 12 langs incl Hindi) — pehla asli corpus:
  # gated nahi; par 1600+ hrs — sirf Hindi hissa lo:
  # https://huggingface.co/datasets/ai4bharat/Kathbath
  # model: IndicConformer-600M (MIT) fine-tune — scripts ka real path
  # tab likha jayega jab corpus is machine par hoga. Aaj ka vaada:
  # fixture smoke (upar) loop-proof hai; Kathbath run ka dawa NAHI.
""")
    else:
        print("""IndicVoices (CC BY 4.0, 23.7K hrs, gated) — DOOSRA corpus, default OFF:
  # HF par accept + token chahiye; launch machines par download MAT karo.
  # --with-indicvoices flag sirf ye documentation dikhata hai; run nahi.
""")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--with-kathbath", action="store_true")
    ap.add_argument("--with-indicvoices", action="store_true",
                    help="sirf doc — download default OFF hai")
    args = ap.parse_args()
    if args.with_kathbath:
        return _doc("kathbath")
    if args.with_indicvoices:
        return _doc("indicvoices")
    return 0 if smoke() is not None else 0


if __name__ == "__main__":
    sys.exit(main())
