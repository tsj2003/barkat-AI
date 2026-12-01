"""Qty-track: once maal ANDAR aaya, kam stock silent nahi. Phir bhi becho = HAAN."""
from __future__ import annotations

import pytest

from app import extract, kitab, stamping, stock
from app.db import get_conn
from app.extract import DraftError
from app.models import EditBody
from conftest import make_client


def _stock_bags(n: float = 10):
    d = extract.hear(f"{n:g} bag stock me daalo")
    assert d.questions == []
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "sku-bag") == n


def test_unwatched_kirana_sale_still_stamps_without_stock_in():
    """Bina godown-ginn ke 40 bag — pehle jaisa bill. Override mat maango."""
    d = extract.hear("Ramesh ko 40 bag 380 pe cash")
    assert not any("Phir bhi becho" in q for q in d.questions)
    s = stamping.stamp(d.draft_id)
    assert s.number


def test_after_stock_in_overdraw_asks_and_blocks_haan():
    _stock_bags(10)
    d = extract.hear("Ramesh ko 50 bag 380 pe cash")
    assert any("Phir bhi becho" in q for q in d.questions), d.questions
    with pytest.raises(DraftError, match="Phir bhi becho"):
        stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "sku-bag") == 10.0


def test_phir_bhi_becho_stamps_and_qty_goes_negative():
    _stock_bags(10)
    d = extract.hear("Ramesh ko 50 bag 380 pe cash")
    filled = extract.edit_draft(d.draft_id, EditBody(allow_overdraw=True))
    assert filled.allow_overdraw is True
    assert not any("Phir bhi becho" in q for q in filled.questions)
    stamping.stamp(filled.draft_id)
    assert stock.qty_of(get_conn(), "sku-bag") == -40.0


def test_enough_stock_no_question():
    _stock_bags(10)
    d = extract.hear("Ramesh ko 4 bag 380 pe cash")
    assert not any("Phir bhi becho" in q for q in d.questions)
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "sku-bag") == 6.0


def test_overdraw_http_pad_path():
    from app import accounts
    tok = accounts.signup(
        "9755500444", "2468", "Overdraw Dukaan",
        profile={"upi_id": "od@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 100})
    inn = c.post("/api/hear", json={"text": "10 bag stock me daalo"}).json()
    assert c.post(f"/api/drafts/{inn['draft_id']}/stamp").status_code == 200
    d = c.post("/api/hear", json={"text": "walkin ko 50 bag 100 pe cash"}).json()
    assert any("Phir bhi becho" in q for q in d["questions"])
    assert c.post(f"/api/drafts/{d['draft_id']}/stamp").status_code == 409
    ok = c.post(f"/api/drafts/{d['draft_id']}/edit",
                json={"allow_overdraw": True}).json()
    assert ok["allow_overdraw"] is True
    assert ok["questions"] == []
    stamped = c.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert stamped.status_code == 200, stamped.text
    qty = c.get("/api/stock").json()
    bag = next(s for s in qty if s["id"] == "bag" or "bag" in (s.get("name") or "").lower())
    assert bag["qty"] == -40.0
