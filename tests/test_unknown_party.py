"""Unknown names: cash walk-in is not a ledger. Udhaar still asks.

A new khata row ONLY on explicit owner say-so (+ naya banao).
"""
from __future__ import annotations

import pytest

from app import extract, stamping
from app.db import get_conn
from app.extract import DraftError
from app.models import EditBody


def test_udhaar_unknown_asks_and_creates_nothing():
    before = get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    d = extract.hear("Zorawar ko 5 bag 100 pe udhaar")
    assert d.party.status == "unresolved"
    assert any("Zorawar" in q for q in d.questions)
    after = get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    assert after == before
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)


def test_new_ledger_only_when_owner_says_so():
    d = extract.hear("Zorawar ko 5 bag 100 pe cash")
    still = extract.edit_draft(d.draft_id, EditBody(party_raw="Zorawar Kumar"))
    assert still.party.status == "unresolved"

    fixed = extract.edit_draft(
        d.draft_id, EditBody(party_raw="Zorawar Kumar", create_party=True))
    assert fixed.party.status == "resolved"
    assert fixed.party.id == "zorawar-kumar"
    assert not any("ye kaun" in q for q in fixed.questions)

    learned = get_conn().execute(
        "SELECT 1 FROM aliases WHERE alias_norm = 'zorawar kumar'"
        " AND kind = 'party' AND source = 'learned'").fetchone()
    assert learned is not None

    out = stamping.stamp(fixed.draft_id)
    assert out.number.startswith("A1-")
