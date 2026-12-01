"""Cash walk-in = naam bill par, khata nahi. Udhaar = ledger zaroori.

Research (Tally POS Not Applicable / Vyapar Cash Sale / GST Rule 46 B2C):
never silently create a party. HAAN on cash still chapta hai.
"""
from __future__ import annotations

import pytest

from app import extract, stamping
from app.db import get_conn
from app.extract import DraftError
from app.models import EditBody


def test_cash_walkin_stamps_without_ledger():
    before = get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    d = extract.hear("Zorawar ko 5 bag 100 pe cash")
    assert d.party.status == "unresolved"
    assert d.party.id is None
    assert not any("ye kaun" in q for q in d.questions)
    after = get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    assert after == before
    out = stamping.stamp(d.draft_id)
    assert out.number.startswith("A1-")
    assert out.khata is None
    row = get_conn().execute(
        "SELECT party_id FROM instruments WHERE number = ?", (out.number,)
    ).fetchone()
    assert row["party_id"] is None
    assert get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0] == before


def test_same_walkin_name_still_no_silent_ledger():
    extract.hear("Zorawar ko 5 bag 100 pe cash")
    d = extract.hear("Zorawar ko 2 bag 100 pe cash")
    assert d.party.status == "unresolved"
    assert d.party.id is None
    stamping.stamp(d.draft_id)
    n = get_conn().execute(
        "SELECT COUNT(*) FROM parties WHERE name LIKE 'Zorawar%'").fetchone()[0]
    assert n == 0


def test_udhaar_unknown_still_asks_and_blocks_haan():
    before = get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0]
    d = extract.hear("Zorawar ko 5 bag 100 pe udhaar")
    assert d.party.status == "unresolved"
    assert any("Zorawar" in q and "kaun" in q.lower() for q in d.questions)
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)
    assert get_conn().execute("SELECT COUNT(*) FROM parties").fetchone()[0] == before


def test_known_party_cash_uses_ledger_no_khata():
    d = extract.hear("Ramesh ko 5 bag 100 pe cash")
    assert d.party.status == "resolved"
    assert d.party.id == "ramesh-hardware"
    out = stamping.stamp(d.draft_id)
    assert out.khata is None
    row = get_conn().execute(
        "SELECT party_id FROM instruments WHERE number = ?", (out.number,)
    ).fetchone()
    assert row["party_id"] == "ramesh-hardware"


def test_ledger_only_when_owner_says_so():
    d = extract.hear("Zorawar ko 5 bag 100 pe cash")
    still = extract.edit_draft(d.draft_id, EditBody(party_raw="Zorawar Kumar"))
    assert still.party.status == "unresolved"

    fixed = extract.edit_draft(
        d.draft_id, EditBody(party_raw="Zorawar Kumar", create_party=True))
    assert fixed.party.status == "resolved"
    assert fixed.party.id == "zorawar-kumar"
    out = stamping.stamp(fixed.draft_id)
    assert out.number.startswith("A1-")


def test_finger_edit_saves_unlisted_item_to_kitab():
    """Qty/rate touch = item Kitab me — bina alag '+ naya banao' ke."""
    from app.models import LineEdit

    before = get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0]
    d = extract.hear("raj ko 2 jhalar 100 pe cash")
    assert d.lines[0].sku.status == "unlisted"
    assert get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0] == before

    e = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=0, qty=2, rate=100)]))
    assert e.lines[0].sku.status == "resolved"
    assert get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0] == before + 1
    assert not any("list me nahi" in q for q in e.questions)
