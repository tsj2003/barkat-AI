"""Electronics: bol ke serial stock — 'Haier ki LED 2 piece serial…'."""
from __future__ import annotations

from app import extract, stamping, stock
from app.db import get_conn


def test_speak_two_serials_stamps_two_units():
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", brand="Haier",
                     aliases=["led"])

    d = extract.hear("Haier ki LED 2 piece serial SN111 SN222 stock me daalo")
    assert d.questions == []
    assert d.serials == ["sn111", "sn222"]
    s = stamping.stamp(d.draft_id)

    assert s.number.startswith("IN +2")
    conn = get_conn()
    assert stock.qty_of(conn, "haier-led") == 2.0
    codes = [r["serial_code"] for r in
             stock.serials_of(conn, "haier-led")]
    assert codes == ["sn111", "sn222"]
    moves = conn.execute(
        "SELECT qty, reason, serial_code FROM stock_moves"
        " WHERE sku_id='haier-led' ORDER BY id").fetchall()
    assert [(m["qty"], m["reason"], m["serial_code"]) for m in moves] == \
        [(1.0, "speak", "sn111"), (1.0, "speak", "sn222")]


def test_missing_serials_ask_before_haan():
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"])
    d = extract.hear("Haier ki LED 3 piece stock me daalo")
    assert any("3 serial number do" in q for q in d.questions)


def test_electronics_missing_item_needs_serial_before_any_write():
    """Shop trade serial: ask IMEI. A kirana-style line must not invent one."""
    import pytest

    from app.db import get_conn
    from app.extract import DraftError
    from app.models import AdmitItemBody

    conn = get_conn()
    conn.execute("UPDATE shop SET trade = 'electronics' WHERE id = 1")
    conn.commit()
    d = extract.hear("2 handsetphone 150 pe")
    assert d.lines[0].sku.status == "unlisted"
    before = conn.execute("SELECT COUNT(*) FROM skus").fetchone()[0]
    with pytest.raises(DraftError) as ei:
        extract.admit_missing_item(
            d.draft_id, AdmitItemBody(name="handsetphone", qty=2, rate=150))
    assert "serial" in str(ei.value).lower()
    assert get_conn().execute("SELECT COUNT(*) FROM skus").fetchone()[0] == before
    assert get_conn().execute("SELECT COUNT(*) FROM stock_moves").fetchone()[0] == 0

    out = extract.admit_missing_item(
        d.draft_id,
        AdmitItemBody(name="handsetphone", qty=2, rate=150,
                      serials=["SN111AAA", "SN222BBB"]),
    )
    row = get_conn().execute(
        "SELECT track FROM skus WHERE id = ?", (out.sku_id,)
    ).fetchone()
    assert row["track"] == "serial"
    assert stock.qty_of(get_conn(), out.sku_id) == 2.0
    assert out.bill_pending is True
    assert get_conn().execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 0
    stamping.stamp(d.draft_id)
    assert stock.qty_of(get_conn(), out.sku_id) == 0.0
    sold = get_conn().execute(
        "SELECT status FROM stock_serials WHERE sku_id = ? ORDER BY serial_code",
        (out.sku_id,),
    ).fetchall()
    assert [r["status"] for r in sold] == ["sold", "sold"]
