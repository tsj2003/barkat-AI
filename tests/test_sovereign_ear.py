"""Sovereign ear: rules are ours, gold is ours, rented APIs stay off."""
from __future__ import annotations

import json

from app import extract, gold, stamping
from app.db import get_conn
from app.extractors import llm, local_llm, local_stt, stt
from app.settings import settings


def test_empty_env_hears_with_rules_and_never_touches_network(monkeypatch):
    assert not llm.available()
    # ear: browser YA local bol-kaan (weights ho to zero-config local) —
    # dono hamare hain; rented sarvam sirf key ho tab.
    assert stt.mode() in ("browser", "local")

    import app.extractors.llm as llm_mod
    monkeypatch.setattr(llm_mod.httpx, "post",
                        lambda *a, **k: (_ for _ in ()).throw(
                            AssertionError("network call on rules")))
    d = extract.hear("Gupta ji 2 box 1500 cash")
    assert d.extractor == "rules"
    assert d.questions == []


def test_gold_pair_only_after_stamp_never_after_hear_or_void():
    base = gold.count()

    d1 = extract.hear("Gupta ji 2 box 1500 cash")
    assert gold.count() == base                    # hear alone is not gold

    stamping.stamp(d1.draft_id)
    assert gold.count() == base + 1                # HAAN writes gold

    d2 = extract.hear("Ramesh ko 1 bag 100 pe cash")
    stamping.void(d2.draft_id)                     # NAHI: no gold, ever
    assert gold.count() == base + 1


def test_gold_export_has_raw_text_and_sauda_never_khata(tmp_path):
    d = extract.hear("Gupta ji 3 box 400 pe cash")
    stamping.stamp(d.draft_id)
    path, rows = gold.export_jsonl(tmp_path / "gold.jsonl")
    assert rows >= 1 and path.exists()
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    first = json.loads(lines[0])
    assert first["raw_text"] and "sauda" in first
    flat = json.dumps(first)
    assert "khata" not in flat and "balance" not in flat


def test_local_extractor_with_missing_weights_behaves_as_none(monkeypatch):
    monkeypatch.setattr(settings, "extractor_llm", "local")
    monkeypatch.setattr(settings, "local_llm_path", "models/nahi-hai.gguf")
    assert not local_llm.available()
    assert not llm.available()
    assert llm.extractor_mode() == "none"

    d = extract.hear("usko 2 box, bhav kal wala")   # questions -> plug asked
    assert d.extractor == "rules"                   # rules stand, no crash


def test_local_stt_with_missing_path_reports_browser(monkeypatch):
    monkeypatch.setattr(settings, "stt_driver", "local")
    monkeypatch.setattr(settings, "local_stt_path", "models/nahi-hai")
    assert stt.mode() == "browser"
    import pytest
    with pytest.raises(RuntimeError):
        local_stt.transcribe(b"RIFF")


def test_ear_endpoint_truth():
    from app.main import ear
    facts = ear()
    assert facts["rules"] is True
    assert facts["stt"] in ("browser", "local", "sarvam")
    assert facts["extractor"] in ("none", "local", "openai", "openrouter")
    assert facts["gold_pairs"] == gold.count()
    gym = gold.gym_counts()
    assert facts["silver_pairs"] == gym["silver_pairs"] >= 0
    assert facts["synth_pairs"] == gym["synth_pairs"] >= 0
