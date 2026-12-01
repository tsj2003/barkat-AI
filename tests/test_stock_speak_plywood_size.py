"""Plywood: SIZE hi item hai — 18mm 8x4 aur 12mm 8x4 alag SKU, kabhi ek
qty me nahi ghisate."""
from __future__ import annotations

from app import extract, stamping, stock
from app.db import get_conn


def _ply(brand: str, mm: int, l: int, w: int):
    from app import kitab
    return kitab.create_sku(
        f"{brand} {mm}mm {l}x{w}", unit="sheet", track="qty", brand=brand,
        thickness_mm=mm, length_ft=l, width_ft=w,
        aliases=[f"{brand.lower()} {mm}mm {l}x{w}"])


def test_18mm_and_12mm_are_different_skus():
    _ply("Century", 18, 8, 4)
    _ply("Century", 12, 8, 4)

    d18 = extract.hear("Century 18mm 8 by 4, 20 sheet stock me daalo")
    assert d18.lines[0].raw_name == "century 18mm 8x4"
    assert d18.lines[0].qty == 20          # 8 by 4 qty nahi kha gaya
    stamping.stamp(d18.draft_id)

    d12 = extract.hear("Century 12mm 8 by 4, 5 sheet stock me daalo")
    assert d12.lines[0].raw_name == "century 12mm 8x4"
    stamping.stamp(d12.draft_id)

    conn = get_conn()
    rows = {r["id"]: r["qty"] for r in conn.execute(
        "SELECT id, qty FROM skus WHERE brand='Century'")}
    assert rows["century-18mm-8x4"] == 20
    assert rows["century-12mm-8x4"] == 5


def test_sheets_move_on_sale():
    _ply("Century", 18, 8, 4)
    d = extract.hear("Century 18mm 8 by 4, 20 sheet stock me daalo")
    stamping.stamp(d.draft_id)
    from app import kitab
    kitab.create_party("Contractor")
    s = extract.hear("contractor ko 4 century 18mm 8x4 1200 pe cash")
    assert s.questions == []
    stamping.stamp(s.draft_id)
    conn = get_conn()
    assert stock.qty_of(conn, "century-18mm-8x4") == 16


def test_sale_hears_8_by_4_as_size_not_qty():
    _ply("Century", 18, 8, 4)
    d = extract.hear("Century 18mm 8 by 4, 20 sheet stock me daalo")
    stamping.stamp(d.draft_id)
    from app import kitab
    kitab.create_party("Contractor")
    s = extract.hear("contractor ko 4 century 18mm 8 by 4 1200 pe cash")
    assert s.questions == []
    assert s.lines[0].qty == 4
    assert s.lines[0].sku.id == "century-18mm-8x4"
    stamping.stamp(s.draft_id)
    conn = get_conn()
    assert stock.qty_of(conn, "century-18mm-8x4") == 16
