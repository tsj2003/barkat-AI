"""Unknown names become a question — never a silent new ledger."""
from __future__ import annotations

import pytest

from app import extract, stamping
from app.db import get_conn
from app.extract import DraftError
from app.models import EditBody


def test_unknown_party_asks_and_creates_nothing():
    before = get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    d = extract.hear("Zorawar ko 5 bag 100 pe cash")
    assert d.party.status == "unresolved"
    assert any("Zorawar" in q for q in d.questions)   # asks about HIM, by name
    after = get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    assert after == before                            # no silent ledger row
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)


def test_new_ledger_only_when_owner_says_so():
    d = extract.hear("Zorawar ko 5 bag 100 pe cash")
    still = extract.edit_draft(d.draft_id, EditBody(party_raw="Zorawar Kumar"))
    assert still.party.status == "unresolved"         # rename alone creates nothing

    fixed = extract.edit_draft(
        d.draft_id, EditBody(party_raw="Zorawar Kumar", create_party=True))
    assert fixed.party.status == "resolved"
    assert fixed.party.id == "zorawar-kumar"
    assert fixed.questions == []

    learned = get_conn().execute(
        "SELECT 1 FROM aliases WHERE alias_norm = 'zorawar kumar'"
        " AND kind = 'party' AND source = 'learned'").fetchone()
    assert learned is not None

    out = stamping.stamp(fixed.draft_id)              # and now it can stamp
    assert out.number.endswith("-00001")
