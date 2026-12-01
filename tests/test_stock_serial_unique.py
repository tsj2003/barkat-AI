"""Serial ki izzat: ek shop me ek S/N kabhi do baar nahi."""
from __future__ import annotations

import pytest

from app import extract, stamping, stock
from app.db import get_conn
from app.extract import DraftError


def _led(sku_id: str = "haier-led"):
    from app import kitab
    return kitab.create_sku("Haier LED", unit="pcs", track="serial",
                            brand="Haier", aliases=["led"])


def test_serial_case_is_the_same_unit():
    _led()
    d = extract.hear("Haier ki LED 1 piece serial sn111 stock me daalo")
    stamping.stamp(d.draft_id)
    d2 = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    with pytest.raises(DraftError, match="pehle se stock me"):
        stamping.stamp(d2.draft_id)


def test_same_serial_twice_refused():
    _led()
    d = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    stamping.stamp(d.draft_id)
    d2 = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    with pytest.raises(DraftError, match="pehle se stock me"):
        stamping.stamp(d2.draft_id)


def test_serial_count_must_match_qty(tmp_path):
    _led()
    d = extract.hear("Haier ki LED 2 piece serial SN111 stock me daalo")
    with pytest.raises(DraftError, match="serial number do"):
        stamping.stamp(d.draft_id)


def test_rebuild_qty_never_drifts(tmp_path):
    _led()
    for sn in ("SN-A", "SN-B", "SN-C"):
        d = extract.hear(f"Haier ki LED 1 piece serial {sn} stock me daalo")
        stamping.stamp(d.draft_id)
    conn = get_conn()
    assert stock.qty_of(conn, "haier-led") == 3.0
    assert stock.rebuild_qty(conn, "haier-led") == 3.0
    assert stock.serials_in_count(conn, "haier-led") == 3


def test_sold_serial_cannot_return_as_new(tmp_path):
    _led()
    from app import kitab
    kitab.create_party("Ramesh")
    d = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    stamping.stamp(d.draft_id)
    # owner apne ungle se serial batata hai — edit path par guard nahi
    d2 = extract.hear("ramesh ko 1 led 5000 pe cash")
    from app.models import EditBody
    extract.edit_draft(d2.draft_id, EditBody(serials=["SN111"]))
    stamping.stamp(d2.draft_id)
    conn = get_conn()
    row = conn.execute("SELECT status FROM stock_serials WHERE serial_code='SN111'"
                       ).fetchone()
    assert row["status"] == "sold"
    assert stock.qty_of(conn, "haier-led") == 0.0
