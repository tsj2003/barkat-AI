"""The moat: every owner correction teaches the graph."""
from __future__ import annotations

from app import extract
from app.db import get_conn
from app.models import EditBody


def _add_second_ramesh():
    c = get_conn()
    c.execute(
        "INSERT INTO parties (id, name) VALUES ('ramesh-traders', 'Ramesh Traders')")
    c.execute(
        "INSERT OR IGNORE INTO aliases (alias_norm, kind, entity_id, source)"
        " VALUES ('ramesh', 'party', 'ramesh-traders', 'seed')")
    c.commit()


def test_two_rameshes_ask_and_the_pick_compounds():
    _add_second_ramesh()
    d = extract.hear("Ramesh ko 10 bag 300 pe udhaar")
    assert d.party.status == "ambiguous"
    assert {c.id for c in d.party.candidates} == {"ramesh-hardware",
                                                  "ramesh-traders"}
    assert any("Kaunsa" in q for q in d.questions)

    fixed = extract.edit_draft(d.draft_id, EditBody(party_pick_id="ramesh-traders"))
    assert fixed.party.status == "resolved"
    assert fixed.party.id == "ramesh-traders"

    again = extract.hear("Ramesh ko 10 bag 300 pe udhaar")
    assert again.party.status == "resolved"           # learned pick beats seed
    assert again.party.id == "ramesh-traders"


def test_owner_taught_name_resolves_next_time():
    d = extract.hear("Mahesh ko 20 box 90 pe cash")
    assert d.party.status == "unresolved"
    # cash walk-in: naam bill par, khata nahi — sawaal nahi
    assert not any("ye kaun" in q for q in d.questions)

    fixed = extract.edit_draft(d.draft_id,
                               EditBody(party_raw="Mahesh Store", create_party=True))
    assert fixed.party.id == "mahesh-store"

    again = extract.hear("Mahesh store ko 20 box 90 pe cash")
    assert again.party.status == "resolved"
    assert again.party.id == "mahesh-store"


def test_kitab_grows_without_json_and_seed_never_overwrites():
    from app import kitab
    from app.db import get_conn
    from app.migrations import seed

    out = kitab.create_sku("Tarpaulin", unit="pcs", aliases=["tirpal"])
    assert out["created"] and out["id"] == "tarpaulin"

    d = extract.hear("Gupta ji 3 tirpal 400 pe cash")
    assert d.lines[0].sku.id == "tarpaulin"           # learned alias resolves

    seed(get_conn())                                  # re-seed touches nothing
    get_conn().commit()
    row = get_conn().execute(
        "SELECT source FROM aliases WHERE kind='sku' AND entity_id='tarpaulin'"
    ).fetchall()
    assert all(r["source"] == "learned" for r in row)

    dup = kitab.create_sku("tirpal")                  # same exact naam, no dupe
    assert not dup["created"] and dup["id"] == "tarpaulin"


def test_unknown_item_becomes_new_sku_only_on_owner_say_so():
    from app import stamping
    from app.db import get_conn
    from app.models import EditBody, LineEdit

    before = get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0]
    d = extract.hear("Gupta ji 2 chattai 50 pe cash")
    assert d.lines[0].sku.status == "unlisted"
    assert any("+ naya banao" in q for q in d.questions)
    assert get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0] == before

    fixed = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=0, make_item=True)]))
    assert fixed.lines[0].sku.status == "resolved"
    assert fixed.questions == []
    assert get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0] == before + 1

    s = stamping.stamp(fixed.draft_id)
    assert s.number.startswith("A1-")

    again = extract.hear("Gupta ji 1 chattai 50 pe cash")
    assert again.lines[0].sku.status == "resolved"    # the mouth is taught
