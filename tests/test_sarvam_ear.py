"""Sarvam Saaras is the rented dukaan ear. Key never in frontend. Money never here."""
from __future__ import annotations

import httpx
import pytest

from app.extractors import stt
from app.settings import settings


def test_empty_key_never_reports_sarvam():
    assert not (settings.sarvam_api_key or "").strip()
    assert stt.mode() != "sarvam"


def test_key_wins_over_local_weights_unless_driver_pinned(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "sk-test-not-real")
    monkeypatch.setattr(settings, "stt_driver", "browser")
    assert stt.mode() == "sarvam"
    monkeypatch.setattr(settings, "stt_driver", "local")
    assert stt.mode() in ("local", "browser")  # weights may or may not sit here


def test_saaras_posts_translit_and_returns_transcript(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "sk-test-not-real")
    monkeypatch.setattr(settings, "stt_driver", "sarvam")
    seen = {}

    def fake_post(url, headers=None, files=None, data=None, timeout=None):
        seen["url"] = url
        seen["header_names"] = sorted((headers or {}).keys())
        seen["data"] = dict(data or {})
        seen["filename"] = files["file"][0]
        assert headers["api-subscription-key"] == "sk-test-not-real"
        return httpx.Response(
            200, json={"transcript": "rajko ko ek jhalar 150 pe cash"})

    monkeypatch.setattr(stt.httpx, "post", fake_post)
    text = stt.transcribe(b"RIFF....fake", "boliye.wav")
    assert text == "rajko ko ek jhalar 150 pe cash"
    assert seen["url"].endswith("/speech-to-text")
    assert seen["data"]["model"] == "saaras:v3"
    assert seen["data"]["mode"] == "translit"
    assert seen["data"]["language_code"] == "unknown"
    assert "api-subscription-key" in seen["header_names"]


def test_saaras_401_is_honest_hindi_not_json_dump(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "sk-bad")
    monkeypatch.setattr(settings, "stt_driver", "sarvam")

    def fake_post(*a, **k):
        return httpx.Response(401, json={"error": "unauthorized"})

    monkeypatch.setattr(stt.httpx, "post", fake_post)
    with pytest.raises(RuntimeError) as ei:
        stt.transcribe(b"xxxx", "boliye.wav")
    msg = str(ei.value).lower()
    assert "sarvam" in msg and "key" in msg
    assert "unauthorized" not in msg
    assert "sk-bad" not in msg


def test_saaras_empty_transcript_refuses_to_invent(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "sk-test-not-real")
    monkeypatch.setattr(settings, "stt_driver", "sarvam")
    monkeypatch.setattr(
        stt.httpx, "post",
        lambda *a, **k: httpx.Response(200, json={"transcript": "  "}))
    with pytest.raises(RuntimeError, match="suna nahi"):
        stt.transcribe(b"xxxx", "boliye.wav")


def test_saaras_null_transcript_is_not_the_word_none(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "sk-test-not-real")
    monkeypatch.setattr(settings, "stt_driver", "sarvam")
    monkeypatch.setattr(
        stt.httpx, "post",
        lambda *a, **k: httpx.Response(200, json={"transcript": None}))
    with pytest.raises(RuntimeError, match="suna nahi"):
        stt.transcribe(b"xxxx", "boliye.wav")
    monkeypatch.setattr(settings, "sarvam_api_key", "sk-test-not-real")
    monkeypatch.setattr(settings, "stt_driver", "sarvam")
    monkeypatch.setattr(
        stt.httpx, "post",
        lambda *a, **k: httpx.Response(200, json={"transcript": "  "}))
    with pytest.raises(RuntimeError, match="suna nahi"):
        stt.transcribe(b"xxxx", "boliye.wav")
