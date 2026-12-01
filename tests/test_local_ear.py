"""Bol-kaan (local Whisper ear) — weights hain to sach me sunta hai.

Model ~460MB ka hai: test sirf tab chalta hai jab weights is machine par
maujood hon (warna skip — CI/empty machine par suite phir bhi green).
"""
from __future__ import annotations

import io
import math
import wave
from pathlib import Path

import pytest

from app import extractors
from app.extractors import local_stt, stt
from app.settings import settings


def _model_on_disk() -> bool:
    return (Path(settings.local_stt_path) / "model.bin").is_file()


def test_missing_weights_mean_browser_ear(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "local_stt_path", str(tmp_path / "khaali"))
    assert local_stt.mode() == "browser"
    assert stt.mode() == "browser"
    with pytest.raises(RuntimeError):
        local_stt.transcribe(b"RIFF")


def test_unit_checkpoint_is_never_weights(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "stt_driver", "local")
    d = tmp_path / "bol-kaan-unit"
    d.mkdir()
    (d / "model.pt").write_bytes(b"jhol")
    (d / "manifest.json").write_text('{"format": "bol-kaan-unit"}')
    monkeypatch.setattr(settings, "local_stt_path", str(d))
    assert local_stt.mode() == "browser"        # loop-proof ≠ ear


@pytest.mark.skipif(not _model_on_disk(),
                    reason="bol-kaan weights nahi — "
                           "python -m app.extractors.local_stt --download")
def test_local_ear_transcribes_wav_without_network(monkeypatch):
    monkeypatch.setattr(settings, "stt_driver", "local")
    # 1.5s ka 440Hz tone — whisper kuch na kuch dega (shayad khaali), par
    # loop crash nahi hoga aur text STRING hoga. Offline, koi HTTP nahi.
    import struct
    sr = 16000
    pcm = b"".join(
        struct.pack("<h", int(0.3 * 32767 * math.sin(2 * math.pi * 440 * i / sr)))
        for i in range(sr * 3 // 2))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)
    monkeypatch.setattr(extractors.stt, "mode", lambda: "local")
    text = stt.transcribe(buf.getvalue())
    assert isinstance(text, str)
