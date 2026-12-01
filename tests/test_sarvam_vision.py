"""Stock photo fields stay empty unless Sarvam is confident. No ledger on the wire."""
from __future__ import annotations

import json

import httpx

from app.providers import sarvam_vision
from app.settings import settings


def _completed(result: dict, annotations: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={"status": "completed", "results": {"result": result, "annotations": annotations}},
        request=httpx.Request("GET", "https://api.sarvam.ai/doc-ai/v1/job/job-1/results"),
    )


def test_no_key_does_not_call_sarvam(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "")

    def boom(*_a, **_k):
        raise AssertionError("Sarvam was called without a key")

    monkeypatch.setattr(sarvam_vision.httpx, "post", boom)
    assert sarvam_vision.extract_stock_photo(b"jpeg") is None


def test_low_confidence_serial_is_not_kept(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    seen = {}

    def fake_post(url, headers=None, files=None, data=None, timeout=None):
        seen["schema"] = json.loads(data["schema"])
        seen["header"] = headers
        blob = json.dumps(data)
        assert "khata" not in blob.lower()
        return httpx.Response(
            200,
            json={"job_id": "job-1"},
            request=httpx.Request("POST", url),
        )

    def fake_get(url, headers=None, timeout=None):
        if url.endswith("/status"):
            return httpx.Response(
                200,
                json={"status": "completed"},
                request=httpx.Request("GET", url),
            )
        return _completed(
            {
                "product_name": "Switch 6A",
                "qty": 3,
                "rate": 40,
                "hsn": "8536",
                "serials": ["IMEI-NOT-SURE"],
            },
            {
                "product_name": {"confidence": 0.96},
                "qty": {"confidence": 0.9},
                "rate": {"confidence": 0.4},
                "hsn": {"confidence": 0.91},
                "serials": {"confidence": 0.4},
            },
        )

    monkeypatch.setattr(sarvam_vision.httpx, "post", fake_post)
    monkeypatch.setattr(sarvam_vision.httpx, "get", fake_get)
    monkeypatch.setattr(sarvam_vision.time, "sleep", lambda _s: None)
    out = sarvam_vision.extract_stock_photo(b"jpeg-bytes")
    assert out is not None
    assert out["fields"]["raw_name"] == "Switch 6A"
    assert out["fields"]["qty"] == 3
    assert out["fields"]["hsn"] == "8536"
    assert out["fields"]["rate"] is None
    assert out["fields"]["serials"] == []
    assert "rate" in out["uncertain"]
    assert "serials" in out["uncertain"]
    assert seen["header"]["api-subscription-key"] == "test-key"
    assert "product_name" in seen["schema"]["properties"]
    assert "lines" in seen["schema"]["properties"]


def test_bill_lines_are_only_the_rows_sarvam_returned(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    seen = {}

    def fake_post(url, headers=None, files=None, data=None, timeout=None):
        seen["mode"] = data["mode"]
        blob = json.dumps(data).lower()
        for banned in ("khata", "balance", "ledger", "credential", "gstin"):
            assert banned not in blob
        return httpx.Response(
            200,
            json={"job_id": "job-1"},
            request=httpx.Request("POST", url),
        )

    def fake_get(url, headers=None, timeout=None):
        if url.endswith("/status"):
            return httpx.Response(
                200,
                json={"status": "completed"},
                request=httpx.Request("GET", url),
            )
        return _completed(
            {
                "lines": [
                    {"product_name": "Anchor Switch", "qty": 4, "rate": 40, "hsn": "8536"},
                    {"product_name": "Fortune Tel", "qty": 2, "rate": 10.2},
                    {"qty": 9, "rate": 1},
                ],
            },
            {
                "lines": [
                    {
                        "product_name": {"confidence": 0.97},
                        "qty": {"confidence": 0.4},
                        "rate": {"confidence": 0.93},
                        "hsn": {"confidence": 0.91},
                    },
                    {
                        "product_name": {"confidence": 0.96},
                        "qty": {"confidence": 0.95},
                        "rate": {"confidence": 0.94},
                    },
                ],
            },
        )

    monkeypatch.setattr(sarvam_vision.httpx, "post", fake_post)
    monkeypatch.setattr(sarvam_vision.httpx, "get", fake_get)
    monkeypatch.setattr(sarvam_vision.time, "sleep", lambda _s: None)
    out = sarvam_vision.extract_stock_photo(b"jpeg-bytes")
    assert seen["mode"] == "basic"
    assert out is not None
    names = [row["raw_name"] for row in out["fields"]["lines"]]
    assert names == ["Anchor Switch", "Fortune Tel"]
    assert out["fields"]["lines"][0]["qty"] == 4
    assert "qty" in out["fields"]["lines"][0]["uncertain"]
    assert out["fields"]["lines"][0]["rate"] == 40
    assert out["fields"]["kind"] == "bill"
    assert "Ghost Item" not in names


def test_sarvam_http_error_returns_none(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    def fake_post(url, headers=None, files=None, data=None, timeout=None):
        return httpx.Response(500, json={"error": "down"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(sarvam_vision.httpx, "post", fake_post)
    assert sarvam_vision.extract_stock_photo(b"jpeg") is None
