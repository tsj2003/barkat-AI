"""Every test gets a fresh shop: tmp sqlite, tmp invoices, plugs off."""
from __future__ import annotations

import pytest

from app import db, pdf
from app.migrations import run as migrate
from app.settings import settings


@pytest.fixture(autouse=True)
def shop(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "bol-test.db"))
    monkeypatch.setattr(settings, "extractor_llm", "none")
    monkeypatch.setattr(pdf, "INVOICE_DIR", tmp_path / "invoices")
    db.reset()
    migrate(db.get_conn())
    yield
    db.reset()
