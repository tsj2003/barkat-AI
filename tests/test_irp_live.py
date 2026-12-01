"""Live IRP adapter: official crypto + HTTP fixture. No invented production IRN."""
from __future__ import annotations

import base64
import json
import os

import pytest

from cryptography.hazmat.primitives.asymmetric import padding

from app.compliance import irp_crypto, jobs, nic, onboarding, vault
from app.settings import settings
from tests.irp_fake import FakeIrp, make_keypair


def test_irp_crypto_rsa_and_aes_roundtrip():
    key, pem = make_keypair()
    app = irp_crypto.new_app_key()
    data = irp_crypto.encrypt_auth_data(pem, "u1", "p1", app)
    raw = key.decrypt(base64.b64decode(data), padding.PKCS1v15())
    creds = json.loads(base64.b64decode(raw))
    assert creds["UserName"] == "u1"
    sek = os.urandom(32)
    wrapped = base64.b64encode(irp_crypto.aes_ecb_encrypt(app, sek)).decode()
    assert irp_crypto.decrypt_sek(app, wrapped) == sek
    payload = irp_crypto.encrypt_payload(sek, {"Irn": "abc"})
    assert irp_crypto.decrypt_payload(sek, payload)["Irn"] == "abc"


def _live_env(monkeypatch, pem: str):
    monkeypatch.setattr(settings, "compliance_key", "irp-test-key")
    monkeypatch.setattr(settings, "irp_sandbox_url", "https://irp.test")
    monkeypatch.setattr(settings, "irp_public_key", pem)
    monkeypatch.setattr(settings, "irp_client_id", "cid")
    vault.put("irp_client_secret", "csecret")
    vault.put("irp_username", "ewbuser")
    vault.put("irp_password", "ewbpass")
    onboarding.submit_gstin("07AABCU9603R1ZM")


@pytest.fixture()
def live_creds(monkeypatch):
    key, pem = make_keypair()
    _live_env(monkeypatch, pem)
    yield key, pem
    nic.set_transport(None)
    nic._mem_session.clear()


def test_fake_irp_generate_persists_official_irn(live_creds):
    from app import extract, kitab, sarkar, stamping
    key, _pem = live_creds
    irn = "D" * 64
    nic.set_transport(FakeIrp(key, irn=irn))
    kitab.create_sku("Bag", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe cash")
    s = stamping.stamp(d.draft_id)
    job = jobs.enqueue("EINVOICE_GENERATE", s.number)
    assert job["status"] == "SUCCESS"
    ext = sarkar.of_number(s.number)
    assert ext["irn"] == irn
    assert ext["source"] == "irp_provider"
    pack = sarkar.einvoice_json(s.number)
    assert "IRN" not in pack
    assert pack["_external"]["irn"] == irn


def test_timeout_is_unknown_not_success(live_creds):
    from app import extract, kitab, sarkar, stamping
    key, _pem = live_creds
    nic.set_transport(FakeIrp(key, timeout_generate=True))
    kitab.create_sku("Bag", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe cash")
    s = stamping.stamp(d.draft_id)
    job = jobs.enqueue("EINVOICE_GENERATE", s.number)
    assert job["status"] == "UNKNOWN"
    assert "TIMEOUT" in job["error_message"]
    assert not sarkar.of_number(s.number)["irn"]


def test_reconcile_after_unknown_persists_lookup_irn(live_creds):
    from app import extract, kitab, sarkar, stamping
    key, _pem = live_creds
    found = "E" * 64
    nic.set_transport(FakeIrp(key, timeout_generate=True, lookup_irn=found))
    kitab.create_sku("Bag", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe cash")
    s = stamping.stamp(d.draft_id)
    job = jobs.enqueue("EINVOICE_GENERATE", s.number)
    assert job["status"] == "UNKNOWN"
    rec = jobs.reconcile(int(job["id"]))
    assert rec["status"] == "SUCCESS"
    assert sarkar.of_number(s.number)["irn"] == found
