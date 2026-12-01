"""Stock room: counted adjust (reason zaroori), ledger valuation, expiry.

ERPNext-style ideas on BOL's ONE stock engine — no second qty column.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from app import db, extract, kitab, stamping, stock
from app.db import get_conn
from app.models import EditBody
from conftest import make_client


def _stamp(text: str, **edits):
    d = extract.hear(text)
    if edits:
        d = extract.edit_draft(d.draft_id, EditBody(**edits))
    return stamping.stamp(d.draft_id), d


def test_count_to_requires_reason_and_writes_adjust_move():
    _stamp("10 bag stock me daalo")
    conn = get_conn()
    assert stock.qty_of(conn, "sku-bag") == 10.0
    with pytest.raises(stock.StockError, match="reason"):
        stock.count_to(conn, "sku-bag", 7, note="  ")
    with db.tx() as c:
        stock.count_to(c, "sku-bag", 7, note="toota / cycle count")
    assert stock.qty_of(get_conn(), "sku-bag") == 7.0
    row = get_conn().execute(
        "SELECT qty, reason, note FROM stock_moves"
        " WHERE sku_id = 'sku-bag' AND reason = 'adjust'"
        " ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert row["qty"] == -3.0
    assert row["note"] == "toota / cycle count"
    # qty is rebuild from moves — never a silent UPDATE without a move
    rebuilt = stock.rebuild_qty(get_conn(), "sku-bag")
    assert rebuilt == 7.0


def test_count_to_same_qty_is_refused():
    _stamp("10 bag stock me daalo")
    with pytest.raises(stock.StockError, match="jaisa hi"):
        with db.tx() as c:
            stock.count_to(c, "sku-bag", 10, note="no-op")


def test_count_to_can_increase_qty_with_reason():
    _stamp("10 bag stock me daalo")
    with db.tx() as c:
        stock.count_to(c, "sku-bag", 12, note="ginnti zyada mili")
    assert stock.qty_of(get_conn(), "sku-bag") == 12.0
    row = get_conn().execute(
        "SELECT qty, note FROM stock_moves WHERE reason='adjust'"
        " ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert row["qty"] == 2.0
    assert row["note"] == "ginnti zyada mili"


def test_count_to_batch_consumes_named_lot():
    kitab.create_sku("Atta 10kg", unit="bag", track="batch",
                     brand="Fortune", aliases=["atta"])
    _stamp("atta 50 bag batch 2408 stock me daalo")
    _stamp("atta 30 bag batch 2501 stock me daalo")
    with db.tx() as c:
        stock.count_to(c, "atta-10kg", 70, note="2501 me se 10 kam",
                       batch_code="2501")
    conn = get_conn()
    assert stock.lot_qty(conn, "atta-10kg", "2501") == 20
    assert stock.lot_qty(conn, "atta-10kg", "2408") == 50
    assert stock.qty_of(conn, "atta-10kg") == 70.0


def test_count_to_serial_increase_refuses_duplicate():
    kitab.create_sku("Haier LED", unit="pcs", track="serial",
                     brand="Haier", aliases=["led"])
    d = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    stamping.stamp(d.draft_id)
    d2 = extract.hear("Haier ki LED 1 piece serial SN222 stock me daalo")
    stamping.stamp(d2.draft_id)
    with pytest.raises(stock.StockError, match="pehle se"):
        with db.tx() as c:
            stock.count_to(c, "haier-led", 3, note="extra unit",
                           serials=["SN111"])


def test_valuation_from_purchase_not_sale_last_rate():
    s, _ = _stamp("mill se 100 bag 350 pe udhaar",
                  party_raw="Mill Co", create_party=True)
    conn = get_conn()
    last = conn.execute(
        "SELECT last_rate FROM skus WHERE id='sku-bag'").fetchone()[0]
    assert last == 380.0
    val = stock.valuation_of(conn, "sku-bag")
    assert val["sourced"] is True
    assert val["method"] == "moving_avg"
    lines = json.loads(conn.execute(
        "SELECT lines_json FROM instruments WHERE id = ?",
        (s.instrument_id,),
    ).fetchone()["lines_json"])
    ln = next(x for x in lines if (x.get("sku") or {}).get("id") == "sku-bag")
    unit = int(round(int(ln["taxable_paise"]) / float(ln["qty"])))
    assert val["unit_cost_paise"] == unit
    assert val["value_paise"] == int(round(stock.qty_of(conn, "sku-bag") * unit))
    assert val["value_paise"] != 380 * 100 * 100


def test_speak_inward_does_not_invent_sale_rate_as_value():
    _stamp("10 bag stock me daalo")
    val = stock.valuation_of(get_conn(), "sku-bag")
    assert val["sourced"] is False
    assert val["value_paise"] == 0


def test_expiry_soon_and_expiring_lots():
    kitab.create_sku("Atta 10kg", unit="bag", track="batch", aliases=["atta"])
    soon = (date.today() + timedelta(days=10)).isoformat()
    _stamp(f"atta 5 bag batch 2408 expiry {soon} stock me daalo")
    flags = stock.expiring_lots(get_conn(), days=60)
    assert any(r["batch_code"] == "2408" and r["expiry_soon"] for r in flags)
    card = stock.sku_stock(get_conn(), "atta-10kg")
    assert card["lots"][0]["expiry_soon"] is True
    assert card["lots"][0]["expired"] is False


def test_http_adjust_and_stock_list_value():
    from app import accounts
    tok = accounts.signup(
        "9755511001", "2468", "Stock Room",
        profile={"upi_id": "st@upi"},
    )["token"]
    c = make_client(tok)
    sku = c.post("/api/skus", json={"name": "Bag", "aliases": ["bag"],
                                    "last_rate": 380}).json()
    inn = c.post("/api/hear", json={"text": "10 bag stock me daalo"}).json()
    assert c.post(f"/api/drafts/{inn['draft_id']}/stamp").status_code == 200
    bad = c.post("/api/stock/adjust", json={
        "sku_id": sku["id"], "counted_qty": 8, "note": "",
    })
    assert bad.status_code in (409, 422)
    ok = c.post("/api/stock/adjust", json={
        "sku_id": sku["id"], "counted_qty": 8, "note": "toota",
    })
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["qty"] == 8
    assert any(m["reason"] == "adjust" and m["note"] == "toota"
               for m in body["moves"])
    listed = c.get("/api/stock").json()
    row = next(r for r in listed if r["id"] == sku["id"])
    assert row["qty"] == 8
    detail = c.get(f"/api/stock/{sku['id']}").json()
    assert detail["qty"] == 8
    exp = c.get("/api/stock/expiring").json()
    assert "lots" in exp


def test_viewer_cannot_http_adjust():
    from app import accounts
    owner = accounts.signup(
        "9755511002", "2468", "RBAC Stock",
        profile={"upi_id": "rbst@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755511003", "1357", "VIEWER")
    co = make_client(owner["token"])
    sku = co.post("/api/skus", json={"name": "Bag", "aliases": ["bag"]}).json()
    inn = co.post("/api/hear", json={"text": "10 bag stock me daalo"}).json()
    co.post(f"/api/drafts/{inn['draft_id']}/stamp")
    viewer = accounts.login("9755511003", "1357")
    cv = make_client(viewer["token"])
    r = cv.post("/api/stock/adjust", json={
        "sku_id": sku["id"], "counted_qty": 8, "note": "toota",
    })
    assert r.status_code == 403
    listed = cv.get("/api/stock").json()
    assert any(x["id"] == sku["id"] for x in listed)
