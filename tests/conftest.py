"""Every test gets a fresh shop: tmp sqlite, tmp invoices, plugs off.

The doorkeeper lives on tmp disk too (its own accounts db + empty shops
dir), so signups in one test never leak into another.
"""
from __future__ import annotations

import pytest

from app import accounts, db, pdf
from app import settings as settings_mod
from app.migrations import run as migrate


@pytest.fixture(autouse=True)
def shop(tmp_path, monkeypatch):
    s = settings_mod.settings
    monkeypatch.setattr(s, "database_path", str(tmp_path / "bol-test.db"))
    monkeypatch.setattr(s, "extractor_llm", "none")
    monkeypatch.setattr(s, "openai_api_key", "")
    monkeypatch.setattr(s, "openrouter_api_key", "")
    monkeypatch.setattr(s, "sarvam_api_key", "")
    monkeypatch.setattr(s, "stt_driver", "browser")
    monkeypatch.setattr(s, "accounts_db_path",
                        str(tmp_path / "bol-test-accounts.db"))
    monkeypatch.setattr(s, "shops_dir", str(tmp_path / "shops"))
    monkeypatch.setattr(s, "database_url", "")
    monkeypatch.setattr(s, "bol_db", "sqlite")
    monkeypatch.setattr(pdf, "INVOICE_DIR", tmp_path / "invoices")
    db.reset()
    accounts.reset()
    migrate(db.get_conn())
    # har test-dukkaan ko poora registration — UPI ke bina QR nahi chapta
    db.get_conn().execute(
        "UPDATE shop SET upi_id = 'test@upi', gstin = '07AABCU9603R1ZM',"
        " pan = 'AABCU9603R', address1 = '12 Sadar Bazar', city = 'Delhi',"
        " pincode = '110006', email = 'junia@test.in', phone = '9811199999',"
        " tax_inclusive = 1 WHERE id = 1")
    db.get_conn().commit()
    yield
    db.reset()
    accounts.reset()


def make_client(token: str | None = None):
    """TestClient against the real app; bearer token when given."""
    from fastapi.testclient import TestClient

    from app.main import app
    c = TestClient(app)
    if token:
        c.headers.update({"Authorization": f"Bearer {token}"})
    return c
