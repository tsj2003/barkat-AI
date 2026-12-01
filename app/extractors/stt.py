"""Voice plug. One interface: audio bytes in, utterance text out.

Default ear with no key: browser Web Speech, or Bol-kaan if weights sit
on disk. When SARVAM_API_KEY is set, Sarvam **Saaras** is the dukaan ear
(Indic + Hinglish). STT_DRIVER=local still forces Bol-kaan (offline /
gold). Empty .env still boots. The key never leaves this file.
"""
from __future__ import annotations

import httpx

from app.extractors import local_stt
from app.settings import settings


def mode() -> str:
    """'browser' | 'local' | 'sarvam' — the counter asks GET /api/stt-mode.

    Key present → Saaras, unless the owner pinned local (offline kaan).
    No key → Bol-kaan if weights exist, else browser. pytest empty .env
    never becomes sarvam.
    """
    if settings.stt_driver == "local":
        return local_stt.mode()
    if (settings.sarvam_api_key or "").strip():
        return "sarvam"
    return local_stt.mode()


def _sarvam_detail(resp: httpx.Response) -> str:
    """Hindi-first, no key, no stack. Munim does not dump JSON at Papa ji."""
    code = resp.status_code
    if code in (401, 403):
        return "Sarvam key nahi chali — bolbill/.env me SARVAM_API_KEY check karo"
    if code == 429:
        return "Sarvam limit lag gayi — thodi der baad bolo, ya type karo"
    if code == 413:
        return "awaaz lambi padh gayi — chhota bol ke phir dabao"
    return f"Sarvam sun nahi paya ({code}) — phir bolo ya type karo"


def transcribe(audio: bytes, filename: str = "speech.wav") -> str:
    driver = mode()
    if driver == "local":
        return local_stt.transcribe(audio, filename)
    if driver != "sarvam":
        raise RuntimeError("stt plug off — counter should use browser speech")
    key = (settings.sarvam_api_key or "").strip()
    if not key:
        raise RuntimeError("Sarvam key nahi — .env me SARVAM_API_KEY likho")
    mime = "audio/wav"
    if filename.lower().endswith(".webm"):
        mime = "audio/webm"
    elif filename.lower().endswith(".mp3"):
        mime = "audio/mpeg"
    elif filename.lower().endswith(".m4a"):
        mime = "audio/mp4"
    try:
        resp = httpx.post(
            f"{settings.sarvam_base_url.rstrip('/')}/speech-to-text",
            headers={"api-subscription-key": key},
            files={"file": (filename, audio, mime)},
            data={
                "model": settings.sarvam_stt_model,
                "mode": settings.sarvam_stt_mode,
                "language_code": settings.sarvam_language_code,
            },
            timeout=30.0,
        )
    except httpx.TimeoutException as e:
        raise RuntimeError(
            "Sarvam late ho gaya — net check karo, ya type karo"
        ) from e
    except httpx.RequestError as e:
        raise RuntimeError(
            "Sarvam se baat nahi hui — net check karo, ya type karo"
        ) from e
    if resp.status_code >= 400:
        raise RuntimeError(_sarvam_detail(resp))
    try:
        payload = resp.json()
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("Sarvam ka jawab padha nahi — phir bolo ya type karo") from e
    raw = payload.get("transcript")
    if raw is None:
        raw = payload.get("text") or ""
    text = str(raw).strip()
    if not text or text.lower() == "none":
        raise RuntimeError("Sarvam ne kuch suna nahi — phir se bolo")
    return text
