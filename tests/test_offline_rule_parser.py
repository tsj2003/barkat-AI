"""Empty .env religion: no keys, no cloud — the counter still stamps."""
from __future__ import annotations

from app import extract, stamping
from app.db import get_conn
from app.extractors import llm, stt
from app.gst import to_paise
from app.settings import settings


def test_no_key_means_rules_only_and_full_flow():
    assert not llm.available()
    d = extract.hear("Gupta ji 2 box 1500 cash")
    assert d.extractor == "rules"
    assert d.questions == []
    assert d.party.id == "gupta-traders"
    assert d.totals.grand_total_paise == to_paise(3540)   # 2 x 1500 + 18%

    s = stamping.stamp(d.draft_id)
    assert s.khata is not None
    assert s.khata.text.startswith("Gupta Traders cash")

    t = stamping.today()
    assert t.count == 1
    assert t.cash_paise == to_paise(3540)
    assert t.udhaar_paise == 0


def test_confident_rules_never_touch_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network call on confident rules")
    monkeypatch.setattr(llm.httpx, "post", boom)
    monkeypatch.setattr(settings, "extractor_llm", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    d = extract.hear("Ramesh ko 40 bag 380 pe udhaar")
    assert d.extractor == "rules"
    assert d.questions == []


def test_plug_fills_only_the_gaps(monkeypatch):
    monkeypatch.setattr(settings, "extractor_llm", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")

    def fake_propose(text, brief):
        assert "khata" not in str(brief).lower()      # ledger never crosses the wire
        return ({"kind": "sale", "party_raw": "Gupta Traders",
                 "lines": [], "pay_mode": "cash"}, 11, 22)
    monkeypatch.setattr(llm, "propose_sauda", fake_propose)

    d = extract.hear("usko 2 box 1500 cash")          # rules: party unknown
    assert d.extractor == "llm"
    assert d.party.id == "gupta-traders"
    assert d.questions == []
    assert d.totals.grand_total_paise == to_paise(3540)

    r = get_conn().execute(
        "SELECT tokens_in, tokens_out FROM utterances ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert (r["tokens_in"], r["tokens_out"]) == (11, 22)


def test_plug_failure_falls_back_to_questions_not_cloud_errors(monkeypatch):
    monkeypatch.setattr(settings, "extractor_llm", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")

    def dead(text, brief):
        raise RuntimeError("upstream down")
    monkeypatch.setattr(llm, "propose_sauda", dead)

    d = extract.hear("usko 2 box 1500 cash")
    assert d.extractor == "rules"
    assert any("kaun" in q.lower() for q in d.questions)


def test_voice_plug_off_by_default():
    assert stt.mode() == "browser"
    import pytest
    with pytest.raises(RuntimeError):
        stt.transcribe(b"RIFF....")
