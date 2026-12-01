"""Sarvam 105B fills gaps only. Sure rules never call it. No ledger on the wire."""
from __future__ import annotations

import json

import httpx

from app import extract
from app.extractors import llm
from app.settings import settings


def test_no_key_leaves_the_parser_on_rules():
    assert llm.available() is False
    assert llm.extractor_mode() == "none"


def test_key_turns_on_sarvam_105b_without_replacing_rules(monkeypatch):
    monkeypatch.setattr(settings, "extractor_llm", "none")
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    monkeypatch.setattr(settings, "sarvam_chat_model", "sarvam-105b")
    assert llm.available() is True
    assert llm.extractor_mode() == "sarvam"
    base, _key, model, auth = llm._driver()
    assert base.endswith("/v1")
    assert model == "sarvam-105b"
    assert auth == "sarvam"


def test_sarvam_skips_a_sure_line_so_the_price_stays_local(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    calls = {"n": 0}

    def fake_post(url, json=None, headers=None, timeout=None):  # noqa: A002
        calls["n"] += 1
        content = (
            '{"kind":"sale","party_raw":"Ramesh",'
            '"lines":[{"raw_name":"bag","qty":40,"rate":9999}],'
            '"pay_mode":"udhaar"}'
        )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}], "usage": {}},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    draft = extract.hear("Ramesh ko 40 bag 380 pe udhaar")
    assert calls["n"] == 0
    assert draft.extractor == "rules"
    assert draft.totals.grand_total_paise == 1520000
    assert draft.questions == []


def test_gap_uses_sarvam_and_hides_the_ledger(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None):  # noqa: A002
        seen["url"] = url
        seen["body"] = json
        seen["headers"] = headers
        content = (
            '{"kind":"sale","party_raw":"Gupta Traders",'
            '"lines":[{"raw_name":"box","qty":2,"rate":1500}],'
            '"pay_mode":"cash"}'
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 9, "completion_tokens": 4},
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    draft = extract.hear("usko 2 box cash")
    assert draft.extractor == "llm"
    assert draft.party.id == "gupta-traders"
    assert all(ln.rate != 1500 for ln in draft.lines)
    assert draft.totals.grand_total_paise != 300000
    assert seen["headers"] == {"api-subscription-key": "test-key"}
    assert seen["url"].endswith("/v1/chat/completions")
    user = json.loads(seen["body"]["messages"][1]["content"])
    blob = json.dumps(user)
    for banned in ("khata", "balance", "gstin", "profit", "bank"):
        assert banned not in blob.lower()
    assert "rag_context" not in user["catalog"]
    assert seen["body"]["model"] == "sarvam-105b"
