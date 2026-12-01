"""Bol-kaan — OUR ear, ab asli. Local Whisper (faster-whisper), offline.

Chrome ka browser-mic Google ke server par bhejta hai aur localhost par
'network' error deta hai (Chromium bug). Ye ear uska jawab hai: browser
sirf WAV record karta hai, pehchaan HAMARE server par hoti hai — localhost
par bhi, LAN par bhi, internet ke bina bhi.

Weights: models/bol-kaan/ me faster-whisper model (model.bin + config).
Ek baar le lo —
    .venv/bin/python -m app.extractors.local_stt --download
uske baad STT_DRIVER=local — kaan chalu, koi key nahi.
Unit checkpoint (bol-kaan-unit) ko ye file kabhi weight nahi maanti.
"""
from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path

from app.settings import settings

_MODEL_BIN = "model.bin"
_model_obj = None                    # ek baar load, phir yaad


def model_dir() -> Path:
    return Path(settings.local_stt_path)


def weights_present() -> bool:
    """Sirf ASLI faster-whisper weights ginti hain (model.bin zaroori).
    Zero-config: weights disk par hain to kaan ON — na env var, na restart
    ka jhanjhat. Unit loop-proof checkpoint ya khaali folder = browser."""
    return bool(settings.local_stt_path) and \
        (model_dir() / _MODEL_BIN).is_file()


def mode() -> str:
    """'local' only when the driver is local AND real weights exist."""
    return "local" if weights_present() else "browser"


def _engine():
    """WhisperModel ek hi baar load — global ka naam function se alag rakha,
    warna def khud ko shadow kar leta hai (aaj ka bug)."""
    global _model_obj
    if _model_obj is None:
        from faster_whisper import WhisperModel
        t0 = time.time()
        _model_obj = WhisperModel(
            str(model_dir()), device="cpu", compute_type="int8",
            local_files_only=True)
        print(f"bol-kaan loaded in {time.time() - t0:.1f}s "
              f"({settings.local_stt_path})", flush=True)
    return _model_obj


def transcribe(audio: bytes, filename: str = "speech.wav") -> str:
    """WAV bytes (16k mono, browser se) → Hinglish text. Weights absent ho
    to RuntimeError — caller browser ear par wapas chala jaata hai."""
    if not weights_present():
        raise RuntimeError("bol-kaan weights absent — browser is the ear")
    import wave
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(audio)
        path = f.name
    try:
        segments, info = _engine().transcribe(
            path, language=None, beam_size=2, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments
                        if seg.text.strip())
        return text.strip()
    finally:
        Path(path).unlink(missing_ok=True)


def download(model_size: str = "small") -> str:
    """HF se model models/bol-kaan/ me le aao (ek hi baar internet)."""
    from huggingface_hub import snapshot_download
    p = snapshot_download(
        f"Systran/faster-whisper-{model_size}",
        local_dir=str(model_dir()),
        allow_patterns=["*.bin", "*.json", "*.txt", "config*",
                        "tokenizer*", "vocabulary*", "preprocessor*"])
    return str(p)


def main() -> None:
    ap = argparse.ArgumentParser(description="Bol-kaan weights manager")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--size", default="small",
                    help="tiny | base | small | medium (default small)")
    ap.add_argument("--test", action="store_true",
                    help="weights load karke 1-line health check")
    args = ap.parse_args()
    if args.download:
        print("download ho raha hai:", args.size)
        print("->", download(args.size))
    if args.test:
        if not weights_present():
            print("weights nahi — pehle --download chalao")
            raise SystemExit(1)
        _engine()
        print("bol-kaan taiyar hai ✓ (STT_DRIVER=local se chalu hoga)")


if __name__ == "__main__":
    main()
