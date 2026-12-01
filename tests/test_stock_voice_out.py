"""Bina-bill loose maal: '2 biscuit chala gaya' → stock OUT after HAAN.

Chhota kirana aksar bill nahi chapta; inventory phir bhi ginni chahiye.
Priced sale ('30 pe cash') ko silent stock-out nahi banana."""
from __future__ import annotations

from app import extract, kitab, stamping, stock
from app.db import get_conn
from app.extract import DraftError
from app.models import AdmitItemBody, EditBody


def _in(qty: float, name: str = "biscuit") -> None:
    d = extract.hear(f"{qty:g} {name} stock me daalo")
    assert d.kind == "stock_in"
    stamping.stamp(d.draft_id)


def test_chala_gaya_reduces_qty_after_haan():
    kitab.create_sku("Biscuit", aliases=["biscuit"])
    _in(10)
    assert stock.qty_of(get_conn(), "biscuit") == 10.0
    d = extract.hear("2 biscuit chala gaya")
    assert d.kind == "stock_adjust"
    assert d.lines[0].qty == -2
    assert d.questions == []
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "biscuit") == 8.0


def test_chala_gaya_without_qty_is_one_piece():
    kitab.create_sku("Biscuit", aliases=["biscuit"])
    _in(5)
    d = extract.hear("biscuit chala gaya")
    assert d.kind == "stock_adjust"
    assert d.lines[0].qty == -1
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "biscuit") == 4.0


def test_bag_chala_gaya_uses_seed_sku():
    """'2 bag chala gaya' — bag unit-word bhi naam hai (Junia seed)."""
    _in(10, "bag")
    d = extract.hear("2 bag chala gaya")
    assert d.kind == "stock_adjust"
    assert d.lines[0].raw_name == "bag"
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "sku-bag") == 8.0


def test_priced_sale_is_not_stolen_by_gaya():
    d = extract.hear("Ramesh ko 1 bag 30 pe cash")
    assert d.kind == "sale"
    assert d.gst_bill is True


def test_devanagari_chala_gaya():
    kitab.create_sku("Biscuit", aliases=["biscuit", "biskit"])
    _in(3)
    d = extract.hear("2 बिस्किट चला गया")
    assert d.kind == "stock_adjust"
    assert abs(d.lines[0].qty) == 2


def test_batch_chala_gaya_consumes_the_only_lot():
    kitab.create_sku("Fortune Tel", unit="tin", track="batch",
                     aliases=["tel"])
    inn = extract.hear("Fortune tel 10 tin batch 2408 stock me daalo")
    stamping.stamp(inn.draft_id)
    assert stock.qty_of(get_conn(), "fortune-tel") == 10.0
    d = extract.hear("2 tel chala gaya")
    assert d.kind == "stock_adjust"
    assert d.questions == []                 # ek hi lot — poochho mat
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), "fortune-tel") == 8.0
    lots = stock.lots_of(get_conn(), "fortune-tel")
    assert lots and lots[0]["qty"] == 8


def test_cannot_chala_gaya_more_than_stock():
    kitab.create_sku("Biscuit", aliases=["biscuit"])
    _in(1)
    d = extract.hear("5 biscuit chala gaya")
    assert any("sirf" in q for q in d.questions)
    import pytest
    from app.extract import DraftError
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)


def test_draft_does_not_move_stock_until_haan():
    kitab.create_sku("Biscuit", aliases=["biscuit"])
    _in(4)
    extract.hear("2 biscuit chala gaya")     # draft only
    assert stock.qty_of(get_conn(), "biscuit") == 4.0
    # owner NAHI — void
    open_id = get_conn().execute(
        "SELECT id FROM drafts WHERE status='open' ORDER BY id DESC LIMIT 1"
    ).fetchone()["id"]
    extract.edit_draft(open_id, EditBody())  # still open
    assert stock.qty_of(get_conn(), "biscuit") == 4.0


def test_spoken_missing_sale_adds_stock_then_haan_sells():
    """'2 switch 150 pe' is not an error. Add is its own confirm; HAAN stamps."""
    d = extract.hear("2 switch 150 pe")
    assert d.kind == "sale"
    assert d.lines[0].raw_name == "switch"
    assert d.lines[0].qty == 2
    assert d.lines[0].rate == 150
    assert d.lines[0].sku.status == "unlisted"
    assert any("list me nahi" in q for q in d.questions)
    before = get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0]
    assert get_conn().execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 0

    out = extract.admit_missing_item(
        d.draft_id, AdmitItemBody(name="switch", qty=2, rate=150))
    assert out.bill_pending is True
    assert out.draft.draft_id == d.draft_id
    assert out.draft.kind == "sale"
    assert out.draft.lines[0].sku.status == "resolved"
    assert not any("list me nahi" in q for q in out.draft.questions)
    assert get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0] == before + 1
    assert stock.qty_of(get_conn(), out.sku_id) == 2.0
    assert isinstance(out.draft.totals.grand_total_paise, int)
    assert out.draft.totals.grand_total_paise == 30000
    assert get_conn().execute(
        "SELECT status FROM drafts WHERE id = ?", (d.draft_id,)
    ).fetchone()["status"] == "open"
    assert get_conn().execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 0

    again = extract.admit_missing_item(
        d.draft_id, AdmitItemBody(name="switch", qty=2, rate=150))
    assert again.bill_pending is True
    assert stock.qty_of(get_conn(), out.sku_id) == 2.0

    stamped = stamping.stamp(d.draft_id)
    assert stamped.grand_total_paise == 30000
    assert isinstance(stamped.grand_total_paise, int)
    assert stock.qty_of(get_conn(), out.sku_id) == 0.0
    assert get_conn().execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 1


def test_kirana_missing_item_does_not_require_a_serial():
    d = extract.hear("1 kiranalamp 40 pe")
    out = extract.admit_missing_item(
        d.draft_id,
        AdmitItemBody(name="kiranalamp", qty=1, rate=40,
                      serials=["IMEI999888777666"]),
    )
    row = get_conn().execute(
        "SELECT track FROM skus WHERE id = ?", (out.sku_id,)
    ).fetchone()
    assert row["track"] == "qty"
    assert get_conn().execute("SELECT COUNT(*) FROM stock_serials").fetchone()[0] == 0
    assert stock.qty_of(get_conn(), out.sku_id) == 1.0
    assert out.bill_pending is True


def test_admit_searches_before_creating_another_sku():
    made = kitab.create_sku("Switch", aliases=["switch"], last_rate=10)
    d = extract.hear("2 zirakbulb 150 pe")
    assert d.lines[0].sku.status == "unlisted"
    before = get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0]
    out = extract.admit_missing_item(
        d.draft_id, AdmitItemBody(name="switch", qty=2, rate=150))
    assert get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0] == before
    assert out.sku_id == made["id"]
    assert stock.qty_of(get_conn(), out.sku_id) == 2.0


def test_known_spoken_item_is_not_a_missing_stock_question():
    kitab.create_sku("Switch", aliases=["switch"], last_rate=150)
    d = extract.hear("2 switch 150 pe")
    assert d.lines[0].sku.status == "resolved"
    assert not any("list me nahi" in q for q in d.questions)


def test_stock_in_of_unknown_item_is_stock_not_a_bill():
    d = extract.hear("3 lampglass stock me daalo")
    assert d.kind == "stock_in"
    out = extract.admit_missing_item(
        d.draft_id, AdmitItemBody(name="lampglass", qty=3))
    assert out.bill_pending is False
    assert stock.qty_of(get_conn(), out.sku_id) == 3.0
    assert get_conn().execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 0
    try:
        stamping.stamp(d.draft_id)
        raised = False
    except DraftError:
        raised = True
    assert raised
    assert stock.qty_of(get_conn(), out.sku_id) == 3.0
