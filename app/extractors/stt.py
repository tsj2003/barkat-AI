"""Voice plug. One interface: audio bytes in, utterance text out.

Default ear is the browser's own Web Speech API (hi-IN / en-IN) running in
web/counter.html — zero keys, zero network, works when the shop PC is shy.
Drivers: browser | local (Bol-kaan, OUR weights) | sarvam (rented).
Missing Bol-kaan weights behave as browser. Nothing above this file will
notice which ear listened.
"""
from __future__ import annotations

import httpx

from app.extractors import local_stt
from app.settings import settings


def mode() -> str:
    """'browser' | 'local' | 'sarvam' — the counter asks GET /api/stt-mode."""
    if settings.stt_driver == "local":
        return local_stt.mode()          # missing weights -> 'browser'
    if settings.stt_driver == "sarvam" and settings.sarvam_api_key:
        return "sarvam"
    return "browser"


def transcribe(audio: bytes, filename: str = "speech.wav") -> str:
    driver = mode()
    if driver == "local":
        return local_stt.transcribe(audio, filename)
    if driver != "sarvam":
        raise RuntimeError("stt plug off — counter should use browser speech")
    resp = httpx.post(
        f"{settings.sarvam_base_url.rstrip('/')}/speech-to-text",
        headers={"api-subscription-key": settings.sarvam_api_key},
        files={"file": (filename, audio, "audio/wav")},
        data={"model": settings.sarvam_stt_model},
        timeout=30.0,
    )
    resp.raise_for_status()
    return str(resp.json().get("transcript", "")).strip()
