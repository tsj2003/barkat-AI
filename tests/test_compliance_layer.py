"""Compliance plane: HAAN independent of IRP. No invented IRN."""
from __future__ import annotations

import json

import pytest

from app import extract, kitab, sarkar, stamping
from app.compliance import crypto, jobs, onboarding, provider, vault
from app.db import get_conn
from app.settings import settings
from conftest import make_client


def _stamp_bag():
    kitab.create_sku("Bag", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe cash")
    return stamping.stamp(d.draft_id)


def test_haan_works_with_empty_irp():
    s = _stamp_bag()
    assert s.number
    pack = sarkar.einvoice_json(s.number)
    assert "IRN" not in pack
    assert not pack["_external"]["irn"]
    assert all(j["status"] != "SUCCESS" for j in jobs.recent())
    assert sarkar.of_number(s.number)["status"] == "NOT_SUBMITTED"


def test_generate_irn_never_invents_irn(monkeypatch):
    with pytest.raises(provider.ProviderError) as ei:
        provider.generate_irn({"DocDtls": {"No": "X"}})
    assert ei.value.code == "IRP_UNAVAILABLE"

    monkeypatch.setattr(settings, "irp_sandbox_url", "https://example.invalid/irp")
    monkeypatch.setattr(settings, "irp_client_secret", "not-a-real-secret")
    assert provider.configured()
    with pytest.raises(provider.ProviderError) as e2:
        out = provider.generate_irn({"DocDtls": {"No": "X"}})
        assert "Irn" not in (out or {})
        assert "irn" not in (out or {})
    assert e2.value.code == "IRP_UNAVAILABLE"


def test_gstin_invalid_goes_failed():
    st = onboarding.submit_gstin("nope")
    assert st["state"] == "FAILED"
    assert st["last_error"] == "GSTIN_INVALID"
    assert not st["ready"]


def test_gstin_format_ok_is_submitted_not_irp_verified():
    st = onboarding.submit_gstin("07AABCU9603R1ZM")
    assert st["state"] == "GSTIN_SUBMITTED"
    assert st["gstin"] == "07AABCU9603R1ZM"
    assert "IRP" in st["last_error"]


def test_vault_encrypt_decrypt(monkeypatch):
    monkeypatch.setattr(settings, "compliance_key", "test-compliance-key")
    vault.put("irp_client_secret", "super-secret-xyz")
    assert vault.get("irp_client_secret") == "super-secret-xyz"
    blob = json.dumps(onboarding.status())
    assert "super-secret-xyz" not in blob
    row = get_conn().execute(
        "SELECT ct_b64 FROM provider_secrets WHERE kind = ?",
        ("irp_client_secret",),
    ).fetchone()
    assert row and "super-secret-xyz" not in row["ct_b64"]


def test_vault_closed_without_key():
    with pytest.raises(crypto.CryptoError):
        crypto.encrypt("x")
    with pytest.raises(vault.VaultError):
        vault.put("irp_client_secret", "x")


def test_job_fails_honestly_bill_still_stamped():
    s = _stamp_bag()
    job = jobs.enqueue("EINVOICE_GENERATE", s.number)
    assert job["status"] == "FAILED"
    assert "IRP_UNAVAILABLE" in job["error_message"]
    assert sarkar.of_number(s.number)["status"] == "NOT_SUBMITTED"
    pack = sarkar.einvoice_json(s.number)
    assert "IRN" not in pack
    row = get_conn().execute(
        "SELECT id FROM instruments WHERE number = ?", (s.number,)
    ).fetchone()
    assert row is not None


def test_einvoice_json_no_top_level_irn_even_after_official_persist():
    s = _stamp_bag()
    fake = "B" * 64
    sarkar.persist_official(s.number, fake, "1", "31/08/2026")
    pack = sarkar.einvoice_json(s.number)
    assert "IRN" not in pack
    assert pack["_external"]["irn"] == fake
    assert pack["_external"]["source"] == "irp_provider"


def test_persist_official_rejects_empty():
    s = _stamp_bag()
    with pytest.raises(sarkar.SarkarError):
        sarkar.persist_official(s.number, "")
    assert not sarkar.of_number(s.number)["irn"]


def test_otp_never_written_to_sqlite():
    onboarding.submit_gstin("07AABCU9603R1ZM")
    onboarding.verify_otp("998877")
    row = get_conn().execute(
        "SELECT * FROM compliance_onboarding WHERE id = 1"
    ).fetchone()
    blob = " ".join(str(row[k]) for k in row.keys())
    assert "998877" not in blob
    secrets = get_conn().execute("SELECT kind FROM provider_secrets").fetchall()
    assert all("otp" not in r["kind"].lower() for r in secrets)


def test_status_and_secret_http_never_echo_value(monkeypatch):
    from app import accounts

    monkeypatch.setattr(settings, "compliance_key", "http-test-key")
    tok = accounts.signup(
        "9755500088", "2468", "GSP Dukaan",
        profile={"upi_id": "gsp@upi"},
    )["token"]
    c = make_client(tok)
    st = c.get("/api/compliance/status")
    assert st.status_code == 200
    body = st.json()
    assert body["ready"] is False
    assert "irp_client_secret" not in json.dumps(body) or body["secrets"] == {}

    secret = "never-echo-me-please"
    r = c.post("/api/compliance/secret",
               json={"kind": "irp_client_secret", "value": secret})
    assert r.status_code == 200
    dumped = json.dumps(r.json())
    assert secret not in dumped
    assert r.json()["secrets"]["irp_client_secret"]["set"] is True

    bad = c.post("/api/compliance/gstin", json={"gstin": "xx"})
    assert bad.status_code == 200
    assert bad.json()["state"] == "FAILED"
