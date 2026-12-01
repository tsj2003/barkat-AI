"""Do LED, ek alias — silent pick mana. Chip se seekho."""
from __future__ import annotations

from app import extract, kitab, matcher, stamping
from app.db import get_conn
from app.models import EditBody, LineEdit
from conftest import make_client


def _two_leds():
    a = kitab.create_sku("Haier LED 32", unit="pcs", track="qty",
                         aliases=["led"], last_rate=12000)
    b = kitab.create_sku("Haier LED 43", unit="pcs", track="qty",
                         aliases=["led"], last_rate=18000)
    return a["id"], b["id"]


def test_two_leds_ask_and_pick_teaches():
    id32, id43 = _two_leds()
    hit = matcher.match_sku("led", get_conn())
    assert hit.status == "ambiguous"
    assert {c.id for c in hit.candidates} == {id32, id43}

    d = extract.hear("Ramesh ko 1 led 12000 pe cash")
    assert d.lines[0].sku.status == "ambiguous"
    assert any("Kaunsa" in q for q in d.questions)
    assert d.lines[0].sku.id is None

    from app.extract import DraftError
    import pytest
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)

    fixed = extract.edit_draft(
        d.draft_id, EditBody(lines=[LineEdit(index=0, sku_pick_id=id43)]))
    assert fixed.lines[0].sku.status == "resolved"
    assert fixed.lines[0].sku.id == id43
    assert fixed.questions == []
    s = stamping.stamp(fixed.draft_id)
    assert s.number

    again = extract.hear("Ramesh ko 1 led 18000 pe cash")
    assert again.lines[0].sku.status == "resolved"
    assert again.lines[0].sku.id == id43


def test_make_item_on_ambiguous_refuses_silent_create():
    _two_leds()
    d = extract.hear("Ramesh ko 1 led 12000 pe cash")
    from app.extract import DraftError
    import pytest
    with pytest.raises(DraftError, match="pehle item chuno"):
        extract.edit_draft(
            d.draft_id, EditBody(lines=[LineEdit(index=0, make_item=True)]))


def test_sku_pick_http_pad():
    from app import accounts
    tok = accounts.signup(
        "9755500555", "2468", "Ambig Dukaan",
        profile={"upi_id": "amb@upi"},
    )["token"]
    c = make_client(tok)
    r1 = c.post("/api/skus", json={
        "name": "Haier LED 32", "aliases": ["led"], "last_rate": 12000})
    r2 = c.post("/api/skus", json={
        "name": "Haier LED 43", "aliases": ["led"], "last_rate": 18000})
    assert r1.status_code == 200 and r2.status_code == 200
    id43 = r2.json()["id"]
    d = c.post("/api/hear", json={"text": "1 led 12000 cash"}).json()
    assert d["lines"][0]["sku"]["status"] == "ambiguous"
    assert c.post(f"/api/drafts/{d['draft_id']}/stamp").status_code == 409
    ok = c.post(f"/api/drafts/{d['draft_id']}/edit", json={
        "lines": [{"index": 0, "sku_pick_id": id43}],
    }).json()
    assert ok["lines"][0]["sku"]["id"] == id43
    assert ok["questions"] == []
    stamped = c.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert stamped.status_code == 200, stamped.text
