"""Batch policy — RESEARCH ka faisla: silent FIFO NAHI. Vyapar jaisa ASK
(kaunsa batch?), Rule 65 jaisa record. Jo batch bola, wahi kate."""
from __future__ import annotations

import pytest

from app import extract, stamping, stock
from app.db import get_conn
from app.extract import DraftError
from app.models import EditBody


def _atta():
    from app import kitab
    return kitab.create_sku("Atta 10kg", unit="bag", track="batch",
                            brand="Fortune", aliases=["atta"])


def _stock_batch(batch: str, qty: float, expiry: str = ""):
    _atta()
    d = extract.hear(f"atta {qty:g} bag batch {batch} stock me daalo"
                     + (f" expiry {expiry}" if expiry else ""))
    return stamping.stamp(d.draft_id)


def test_stock_in_creates_lot_with_expiry():
    _stock_batch("2408", 50, expiry="2027-03-31")
    lots = stock.lots_of(get_conn(), "atta-10kg")
    assert len(lots) == 1
    assert lots[0]["batch_code"] == "2408"      # leading zeros sacred
    assert lots[0]["qty"] == 50
    assert lots[0]["expiry"] == "2027-03-31"


def test_same_batch_adds_up_never_duplicates():
    _stock_batch("2408", 50)
    _stock_batch("2408", 20)
    conn = get_conn()
    n = conn.execute("SELECT COUNT(*) FROM stock_lots").fetchone()[0]
    assert n == 1
    assert stock.lot_qty(conn, "atta-10kg", "2408") == 70


def test_sale_without_batch_asks_never_silent_fifo():
    _stock_batch("2408", 50)
    _stock_batch("2501", 30)
    d = extract.hear("gupta ji 10 atta 400 pe udhaar")
    assert any("kaunsa batch" in q.lower() for q in d.questions), d.questions
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)               # chupchap FIFO mana hai


def test_named_batch_consumes_that_lot_only():
    _stock_batch("2408", 50)
    _stock_batch("2501", 30)
    d = extract.hear("gupta ji 10 atta 400 pe udhaar")
    extract.edit_draft(d.draft_id, EditBody(batch_code="2501"))
    stamping.stamp(d.draft_id)
    conn = get_conn()
    assert stock.lot_qty(conn, "atta-10kg", "2501") == 20
    assert stock.lot_qty(conn, "atta-10kg", "2408") == 50   # purana kha nahi


def test_overdraw_from_batch_refused():
    _stock_batch("2408", 10)
    from app import kitab
    kitab.create_party("Gupta ji")
    d = extract.hear("gupta ji 50 atta 400 pe cash")
    extract.edit_draft(d.draft_id, EditBody(batch_code="2408"))
    with pytest.raises(DraftError, match="sirf 10"):
        stamping.stamp(d.draft_id)


def test_expiry_passed_on_stock_in_asks():
    _atta()
    d = extract.hear("atta 5 bag batch OLD1 expiry 2020-01-01 stock me daalo")
    assert any("expiry beet gayi" in q for q in d.questions)
