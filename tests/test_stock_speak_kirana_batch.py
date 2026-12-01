"""Kirana: 'Fortune tel 10 tin batch 2408 stock me' — lot banta hai."""
from __future__ import annotations

from app import extract, stamping, stock
from app.db import get_conn


def test_kirana_batch_lot():
    from app import kitab
    kitab.create_sku("Fortune Tel", unit="tin", track="batch", brand="Fortune",
                     aliases=["tel"])
    d = extract.hear("Fortune tel 10 tin batch 2408 stock me daalo")
    assert d.questions == []
    assert d.batch_code == "2408"
    stamping.stamp(d.draft_id)
    conn = get_conn()
    lots = stock.lots_of(conn, "fortune-tel")
    assert lots and lots[0]["batch_code"] == "2408" and lots[0]["qty"] == 10
    assert stock.qty_of(conn, "fortune-tel") == 10.0


def test_kirana_without_batch_asks():
    from app import kitab
    kitab.create_sku("Fortune Tel", unit="tin", track="batch", aliases=["tel"])
    d = extract.hear("Fortune tel 10 tin stock me daalo")
    assert any("batch/lot" in q for q in d.questions)
    import pytest
    from app.extract import DraftError
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)


def test_purchase_can_carry_batch_too():
    """Ek hi stock system — purchase bill par bhi batch judta hai."""
    from app import kitab
    kitab.create_sku("Fortune Tel", unit="tin", track="batch", aliases=["tel"])
    from app.models import EditBody
    d = extract.hear("mill se 20 tel 150 pe udhaar")
    extract.edit_draft(d.draft_id, EditBody(
        party_raw="mill", create_party=True, batch_code="2601"))
    stamping.stamp(d.draft_id)
    conn = get_conn()
    lots = stock.lots_of(conn, "fortune-tel")
    assert lots and lots[0]["batch_code"] == "2601" and lots[0]["qty"] == 20
