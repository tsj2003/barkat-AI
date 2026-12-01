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
    assert d.totals.grand_total_paise == to_paise(3000)   # INCLUSIVE: 2 x 1500 = KUL

    s = stamping.stamp(d.draft_id)
    assert s.khata is None              # cash sale: settled, no khata line

    t = stamping.today()
    assert t.count == 1
    assert t.cash_paise == to_paise(3000)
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
                 "lines": [{"raw_name": "box", "qty": 2, "rate": 1500}],
                 "pay_mode": "cash"}, 11, 22)
    monkeypatch.setattr(llm, "propose_sauda", fake_propose)

    d = extract.hear("usko 2 box cash")          # rules: rate missing — gap
    assert d.extractor == "llm"
    assert d.party.id == "gupta-traders"
    assert d.questions == []
    assert d.totals.grand_total_paise == to_paise(3000)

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
    # cash walk-in: party question nahi; plug fail = rules draft, HAAN chal sakta
    assert not any("ye kaun" in q.lower() for q in d.questions)


def test_empty_llm_content_does_not_crash_strip():
    import pytest
    with pytest.raises(ValueError):
        llm._parse_json(None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        llm._parse_json("")
    assert llm._parse_json('{"kind":"sale"}')["kind"] == "sale"


def test_llm_429_does_not_retry(monkeypatch):
    import httpx
    monkeypatch.setattr(settings, "extractor_llm", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    n = {"posts": 0}

    def fake_post(*a, **k):
        n["posts"] += 1
        return httpx.Response(429, json={"error": "rate"})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    import pytest
    with pytest.raises(RuntimeError, match="limit"):
        llm.propose_sauda("usko box", {"aliases": []})
    assert n["posts"] == 1


def test_voice_plug_off_by_default():
    monkeypatch.setattr(settings, "extractor_llm", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")

    def dead(text, brief):
        raise RuntimeError("upstream down")
    monkeypatch.setattr(llm, "propose_sauda", dead)

    d = extract.hear("usko 2 box 1500 cash")
    assert d.extractor == "rules"
    # cash walk-in: party question nahi; plug fail = rules draft, HAAN chal sakta
    assert not any("ye kaun" in q.lower() for q in d.questions)


def test_voice_plug_off_by_default():
    # ear hamara hai: browser (weights nahi) YA local bol-kaan (weights hain)
    # — rented sarvam sirf key ho tab. Koi Google call default me nahi.
    assert stt.mode() in ("browser", "local")
    if stt.mode() == "browser":
        import pytest
        with pytest.raises(RuntimeError):
            stt.transcribe(b"RIFF....")
