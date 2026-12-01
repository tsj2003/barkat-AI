"""Serialized sale: bina S/N ke chupchap bechna MANA hai — poochho."""
from __future__ import annotations

import pytest

from app import extract, stamping, stock
from app.db import get_conn
from app.extract import DraftError
from app.models import EditBody


def _stock_one(sn: str = "SN111"):
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"])
    d = extract.hear(f"Haier ki LED 1 piece serial {sn} stock me daalo")
    stamping.stamp(d.draft_id)


def test_sale_without_serial_asks():
    _stock_one()
    kitab_party()
    d = extract.hear("ramesh ko 1 led 5000 pe cash")
    assert any("kaunsa serial" in q.lower() for q in d.questions), d.questions
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)


def kitab_party():
    from app import kitab
    kitab.create_party("Ramesh")


def test_sale_with_serial_consumes_that_unit():
    _stock_one("SN111")
    kitab_party()
    d = extract.hear("ramesh ko 1 led 5000 pe udhaar")
    extract.edit_draft(d.draft_id, EditBody(serials=["SN111"]))
    s = stamping.stamp(d.draft_id)
    assert s.khata is not None                 # udhaar bill + khata bhi
    conn = get_conn()
    row = conn.execute("SELECT status FROM stock_serials"
                       " WHERE serial_code='SN111'").fetchone()
    assert row["status"] == "sold"
    assert stock.qty_of(conn, "haier-led") == 0.0


def test_sale_of_serial_not_in_stock_refused():
    _stock_one("SN111")
    kitab_party()
    d = extract.hear("ramesh ko 1 led 5000 pe cash")
    extract.edit_draft(d.draft_id, EditBody(serials=["SN-GHOST"]))
    with pytest.raises(DraftError, match="stock me nahi"):
        stamping.stamp(d.draft_id)


def test_qty_three_one_serial_asks_and_refuses_stamp():
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"])
    d_in = extract.hear(
        "Haier ki LED 3 piece serial SN111 SN222 SN333 stock me daalo")
    stamping.stamp(d_in.draft_id)
    kitab_party()
    d = extract.hear("ramesh ko 3 led 5000 pe cash")
    d2 = extract.edit_draft(d.draft_id, EditBody(serials=["SN111"]))
    assert any("3 piece ke 3 serial" in q for q in d2.questions), d2.questions
    with pytest.raises(DraftError):
        stamping.stamp(d2.draft_id)
    conn = get_conn()
    assert stock.qty_of(conn, "haier-led") == 3.0
    sold = conn.execute(
        "SELECT COUNT(*) FROM stock_serials WHERE status='sold'").fetchone()[0]
    assert sold == 0


def test_qty_three_three_serials_consumes_all():
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"])
    d_in = extract.hear(
        "Haier ki LED 3 piece serial SN111 SN222 SN333 stock me daalo")
    stamping.stamp(d_in.draft_id)
    kitab_party()
    d = extract.hear("ramesh ko 3 led 15000 pe cash")
    filled = extract.edit_draft(
        d.draft_id, EditBody(serials=["SN111", "SN222", "SN333"]))
    assert filled.questions == []
    stamping.stamp(filled.draft_id)
    conn = get_conn()
    assert stock.qty_of(conn, "haier-led") == 0.0
    n_sold = conn.execute(
        "SELECT COUNT(*) FROM stock_serials WHERE status='sold'").fetchone()[0]
    assert n_sold == 3


def test_spoken_serial_sale_resolves_sku_and_sn():
    _stock_one("SN111")
    kitab_party()
    d = extract.hear("SN111 ramesh ko 5000 pe cash")
    assert d.kind == "sale"
    assert [c.lower() for c in d.serials] == ["sn111"]
    assert d.lines[0].sku.id == "haier-led"
    assert d.lines[0].qty == 1
    assert d.questions == []
    s = stamping.stamp(d.draft_id)
    assert s.number
    conn = get_conn()
    row = conn.execute("SELECT status FROM stock_serials"
                       " WHERE serial_code='SN111'").fetchone()
    assert row["status"] == "sold"


def test_spoken_serial_bech_do_uses_last_sale_rate():
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"],
                     last_rate=5000)
    d_in = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    stamping.stamp(d_in.draft_id)
    kitab_party()
    d = extract.hear("SN111 Ramesh ko cash bech do")
    assert d.kind == "sale"
    assert d.pay_mode == "cash"
    assert [c.lower() for c in d.serials] == ["sn111"]
    assert d.lines[0].rate == 5000
    assert d.questions == []
    stamping.stamp(d.draft_id)


def test_serial_sale_return_restores_unit():
    _stock_one("SN111")
    kitab_party()
    d = extract.hear("ramesh ko 1 led 5000 pe cash")
    extract.edit_draft(d.draft_id, EditBody(serials=["SN111"]))
    stamping.stamp(d.draft_id)
    ret = extract.hear("return 1 led ramesh 5000 pe cash")
    extract.edit_draft(ret.draft_id, EditBody(serials=["SN111"]))
    stamping.stamp(ret.draft_id)
    conn = get_conn()
    row = conn.execute("SELECT status FROM stock_serials"
                       " WHERE serial_code='SN111'").fetchone()
    assert row["status"] == "in"
    assert stock.qty_of(conn, "haier-led") == 1.0


def test_repeat_haan_does_not_double_consume_serial():
    _stock_one("SN111")
    kitab_party()
    d = extract.hear("ramesh ko 1 led 5000 pe cash")
    extract.edit_draft(d.draft_id, EditBody(serials=["SN111"]))
    a = stamping.stamp(d.draft_id)
    b = stamping.stamp(d.draft_id)
    assert a.number == b.number
    assert b.already_stamped is True
    conn = get_conn()
    assert stock.qty_of(conn, "haier-led") == 0.0
    n_sold = conn.execute(
        "SELECT COUNT(*) FROM stock_serials WHERE status='sold'").fetchone()[0]
    assert n_sold == 1


def test_serial_qty_http_pad_refuses_partial_then_stamps_all():
    from app import accounts
    from conftest import make_client
    tok = accounts.signup(
        "9755500666", "2468", "Serial Dukaan",
        profile={"upi_id": "sn@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={
        "name": "Haier LED", "track": "serial", "aliases": ["led"],
        "last_rate": 5000})
    inn = c.post("/api/hear", json={
        "text": "Haier ki LED 3 piece serial SN111 SN222 SN333 stock me daalo",
    }).json()
    assert inn["questions"] == []
    assert c.post(f"/api/drafts/{inn['draft_id']}/stamp").status_code == 200
    d = c.post("/api/hear", json={"text": "3 led 5000 cash"}).json()
    one = c.post(f"/api/drafts/{d['draft_id']}/edit",
                 json={"serials": ["SN111"]}).json()
    assert any("3 piece ke 3 serial" in q for q in one["questions"])
    assert c.post(f"/api/drafts/{d['draft_id']}/stamp").status_code == 409
    all3 = c.post(f"/api/drafts/{d['draft_id']}/edit",
                  json={"serials": ["SN111", "SN222", "SN333"]}).json()
    assert all3["questions"] == []
    ok = c.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert ok.status_code == 200, ok.text
    stock_rows = c.get("/api/stock").json()
    led = next(s for s in stock_rows if s["track"] == "serial")
    assert led["qty"] == 0
    assert led["serials_in"] == 0
