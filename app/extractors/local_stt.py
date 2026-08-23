"""Bol-kaan — OUR ear, when the weights exist.

Honest v0: no weights on disk. Missing LOCAL_STT_PATH means the ear falls
back to the browser's own Web Speech (hi-IN / en-IN) exactly as if this
plug never existed. When a fine-tuned IndicConformer-class checkpoint
lands here, the load goes in this file — trained on hold-to-speak WAVs and
the transcripts the owner accepted (gold), never on a rented API.
"""
from __future__ import annotations

import os

from app.settings import settings


def weights_present() -> bool:
    return (
        settings.stt_driver == "local"
        and bool(settings.local_stt_path)
        and os.path.exists(settings.local_stt_path)
    )


def mode() -> str:
    """'local' only when the driver is local AND the path exists; else the
    browser stays the ear — the counter treats missing weights as browser."""
    return "local" if weights_present() else "browser"


def transcribe(audio: bytes, filename: str = "speech.wav") -> str:
    """Same interface as stt.transcribe. No weights -> RuntimeError."""
    if not weights_present():
        raise RuntimeError("bol-kaan weights absent — browser is the ear")
    try:
        import nemo_asr  # noqa: F401  (optional runtime, never bundled)
    except ImportError as e:  # pragma: no cover - needs real weights+lib
        raise RuntimeError(
            "bol-kaan path present but no ASR runtime wired yet") from e
    raise RuntimeError("bol-kaan inference not implemented yet")  # pragma: no cover
