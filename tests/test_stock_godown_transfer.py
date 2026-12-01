"""Godown + transfer on the ONE stock ledger. No second engine.

Warehouse analog is godowns; Bin analog is stock_bins (cache).
stock_moves stays append-only truth. Silent FIFO still mana.
"""
from __future__ import annotations

import pytest

from app import db, extract, kitab, stamping, stock
from app.db import get_conn
from app.models import EditBody
from conftest import make_client


def _stamp(text: str):
    d = extract.hear(text)
    return stamping.stamp(d.draft_id), d


def test_default_godown_seeded_and_inward_lands_on_main():
    _stamp("10 bag stock me daalo")
    conn = get_conn()
    rooms = stock.list_godowns(conn)
    assert any(g["id"] == "main" and g["is_default"] for g in rooms)
    assert stock.qty_of(conn, "sku-bag") == 10.0
    assert stock.qty_at(conn, "sku-bag", "main") == 10.0
    row = conn.execute(
        "SELECT godown_id, reason FROM stock_moves"
        " WHERE sku_id='sku-bag' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert row["godown_id"] == "main"
    assert row["reason"] == "speak"


def test_transfer_requires_reason_and_keeps_shop_qty():
    _stamp("10 bag stock me daalo")
    conn = get_conn()
    with db.tx() as c:
        room = stock.create_godown(c, "Store room")
        with pytest.raises(stock.StockError, match="reason"):
            stock.transfer(c, "sku-bag", 4, from_godown_id="main",
                           to_godown_id=room["id"], note="  ")
        stock.transfer(c, "sku-bag", 4, from_godown_id="main",
                       to_godown_id=room["id"], note="van se godown")
    conn = get_conn()
    assert stock.qty_of(conn, "sku-bag") == 10.0
    assert stock.qty_at(conn, "sku-bag", "main") == 6.0
    assert stock.qty_at(conn, "sku-bag", room["id"]) == 4.0
    reasons = {r["reason"] for r in conn.execute(
        "SELECT reason FROM stock_moves WHERE sku_id='sku-bag'"
        " AND reason LIKE 'transfer%'"
    )}
    assert reasons == {"transfer_in", "transfer_out"}


def test_transfer_same_room_and_overdraw_refused():
    _stamp("10 bag stock me daalo")
    with db.tx() as c:
        room = stock.create_godown(c, "Back")
        with pytest.raises(stock.StockError, match="usi godown"):
            stock.transfer(c, "sku-bag", 1, from_godown_id="main",
                           to_godown_id="main", note="nope")
        with pytest.raises(stock.StockError, match="sirf"):
            stock.transfer(c, "sku-bag", 99, from_godown_id="main",
                           to_godown_id=room["id"], note="zyada")


def test_count_to_one_godown_leaves_the_other():
    _stamp("10 bag stock me daalo")
    with db.tx() as c:
        room = stock.create_godown(c, "Store")
        stock.transfer(c, "sku-bag", 4, from_godown_id="main",
                       to_godown_id=room["id"], note="shift")
        stock.count_to(c, "sku-bag", 5, note="main ginnti", godown_id="main")
    conn = get_conn()
    assert stock.qty_at(conn, "sku-bag", "main") == 5.0
    assert stock.qty_at(conn, "sku-bag", room["id"]) == 4.0
    assert stock.qty_of(conn, "sku-bag") == 9.0


def test_batch_transfer_moves_named_lot_only():
    kitab.create_sku("Atta 10kg", unit="bag", track="batch",
                     brand="Fortune", aliases=["atta"])
    d = extract.hear("atta 50 bag batch 2408 stock me daalo")
    stamping.stamp(d.draft_id)
    with db.tx() as c:
        room = stock.create_godown(c, "Cold")
        stock.transfer(c, "atta-10kg", 20, from_godown_id="main",
                       to_godown_id=room["id"], note="fridge",
                       batch_code="2408")
    conn = get_conn()
    assert stock.lot_qty(conn, "atta-10kg", "2408", "main") == 30
    assert stock.lot_qty(conn, "atta-10kg", "2408", room["id"]) == 20
    assert stock.lot_qty(conn, "atta-10kg", "2408") == 50
    assert stock.qty_of(conn, "atta-10kg") == 50.0


def test_serial_transfer_updates_room_not_status():
    kitab.create_sku("Haier LED", unit="pcs", track="serial",
                     brand="Haier", aliases=["led"])
    d = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    stamping.stamp(d.draft_id)
    d2 = extract.hear("Haier ki LED 1 piece serial SN222 stock me daalo")
    stamping.stamp(d2.draft_id)
    with db.tx() as c:
        room = stock.create_godown(c, "Showroom")
        stock.transfer(c, "haier-led", 1, from_godown_id="main",
                       to_godown_id=room["id"], note="display",
                       serials=["SN111"])
    conn = get_conn()
    a = stock.serial_in(conn, "haier-led", "SN111")
    b = stock.serial_in(conn, "haier-led", "SN222")
    assert a["status"] == "in" and a["godown_id"] == room["id"]
    assert b["status"] == "in" and b["godown_id"] == "main"
    assert stock.qty_of(conn, "haier-led") == 2.0
    assert stock.qty_at(conn, "haier-led", room["id"]) == 1.0


def test_sale_consumes_default_godown_after_transfer():
    _stamp("10 bag stock me daalo")
    with db.tx() as c:
        room = stock.create_godown(c, "Store")
        stock.transfer(c, "sku-bag", 10, from_godown_id="main",
                       to_godown_id=room["id"], note="saara maal")
    d = extract.hear("Ramesh ko 5 bag 380 pe cash")
    assert any("Phir bhi becho" in q for q in d.questions), d.questions
    with db.tx() as c:
        stock.transfer(c, "sku-bag", 5, from_godown_id=room["id"],
                       to_godown_id="main", note="counter ke liye")
    d2 = extract.hear("Ramesh ko 3 bag 380 pe cash")
    assert not any("Phir bhi becho" in q for q in d2.questions)
    s = stamping.stamp(d2.draft_id)
    assert s.stock_moved
    conn = get_conn()
    assert stock.qty_at(conn, "sku-bag", "main") == 2.0
    assert stock.qty_of(conn, "sku-bag") == 7.0


def test_valuation_ignores_transfer_moves():
    d = extract.hear("mill se 100 bag 350 pe udhaar")
    d = extract.edit_draft(d.draft_id, EditBody(party_raw="Mill Co",
                                                create_party=True))
    stamping.stamp(d.draft_id)
    before = stock.valuation_of(get_conn(), "sku-bag")
    with db.tx() as c:
        room = stock.create_godown(c, "Store")
        stock.transfer(c, "sku-bag", 40, from_godown_id="main",
                       to_godown_id=room["id"], note="shift")
    after = stock.valuation_of(get_conn(), "sku-bag")
    assert after["sourced"] is True
    assert after["value_paise"] == before["value_paise"]
    assert after["unit_cost_paise"] == before["unit_cost_paise"]


def test_http_godown_transfer_lookup_and_viewer_forbidden():
    from app import accounts
    tok = accounts.signup(
        "9755512001", "2468", "Godown Shop",
        profile={"upi_id": "gd@upi"},
    )["token"]
    c = make_client(tok)
    sku = c.post("/api/skus", json={
        "name": "Bag", "aliases": ["bag"], "barcode": "8901234567890",
    }).json()
    inn = c.post("/api/hear", json={"text": "10 bag stock me daalo"}).json()
    assert c.post(f"/api/drafts/{inn['draft_id']}/stamp").status_code == 200
    rooms = c.get("/api/godowns").json()
    assert any(g["id"] == "main" for g in rooms)
    made = c.post("/api/godowns", json={"name": "Store room"})
    assert made.status_code == 200, made.text
    store_id = made.json()["id"]
    bad = c.post("/api/stock/transfer", json={
        "sku_id": sku["id"], "qty": 3,
        "from_godown_id": "main", "to_godown_id": store_id, "note": "",
    })
    assert bad.status_code in (409, 422)
    ok = c.post("/api/stock/transfer", json={
        "sku_id": sku["id"], "qty": 3,
        "from_godown_id": "main", "to_godown_id": store_id,
        "note": "van",
    })
    assert ok.status_code == 200, ok.text
    body = ok.json()
    bins = {b["id"]: b["qty"] for b in body["bins"]}
    assert bins["main"] == 7
    assert bins[store_id] == 3
    found = c.get("/api/stock/lookup", params={"code": "8901234567890"})
    assert found.status_code == 200
    assert found.json()["id"] == sku["id"]
    miss = c.get("/api/stock/lookup", params={"code": "00000000"})
    assert miss.status_code == 404

    owner = accounts.signup(
        "9755512002", "2468", "Other Shop",
        profile={"upi_id": "ot@upi"},
    )
    co = make_client(owner["token"])
    other_rooms = co.get("/api/godowns").json()
    assert not any(g["name"] == "Store room" for g in other_rooms)
    listed = co.get("/api/stock").json()
    assert all(r["id"] != sku["id"] for r in listed)

    owner2 = accounts.signup(
        "9755512003", "2468", "RBAC Godown",
        profile={"upi_id": "rbg@upi"},
    )
    slug = owner2["shop"]["slug"]
    accounts.invite(owner2["phone"], slug, "9755512004", "1357", "VIEWER")
    cv = make_client(accounts.login("9755512004", "1357")["token"])
    denied = cv.post("/api/godowns", json={"name": "Hack"})
    assert denied.status_code == 403
    denied_t = cv.post("/api/stock/transfer", json={
        "sku_id": "x", "qty": 1, "from_godown_id": "main",
        "to_godown_id": "main", "note": "no",
    })
    assert denied_t.status_code == 403
