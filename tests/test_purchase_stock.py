"""खरीद — maal aaya, dena bana, stock badha. Vapas gaya to ulta."""
from __future__ import annotations

import pytest

from app import extract, kitab, stamping
from app.db import get_conn
from app.extract import DraftError


def _stamp(text: str, **edits):
    d = extract.hear(text)
    if edits:
        from app.models import EditBody, PartyCreateBody  # noqa: F401
        d = extract.edit_draft(d.draft_id, EditBody(**edits))
    return stamping.stamp(d.draft_id), d


def test_purchase_creates_dena_and_stock_not_sale_rate():
    s, d = _stamp("mill se 100 bag 350 pe udhaar",
                  party_raw="Mill Co", create_party=True)
    assert s.kind == "purchase"
    assert "-K-" in s.number                                   # khareed series
    assert s.pdf_url.endswith(".pdf")                          # our record
    assert d.totals.cgst_paise > 0 or d.totals.igst_paise > 0  # GST still ours

    c = get_conn()
    qty = c.execute("SELECT qty FROM skus WHERE id='sku-bag'").fetchone()[0]
    assert qty == 100.0
    last = c.execute("SELECT last_rate FROM skus WHERE id='sku-bag'").fetchone()[0]
    assert last == 380.0                           # seed sale bhav; kharid nahi

    bal = c.execute(
        "SELECT khata_balance FROM parties WHERE id='mill-co'").fetchone()[0]
    assert bal == -s.grand_total_paise                         # we owe them


def test_purchase_return_sends_stock_and_dena_back():
    p, _ = _stamp("mill se 100 bag 350 pe udhaar",
                  party_raw="Mill Co", create_party=True)
    pr, _ = _stamp("mill ko 10 bag vapas")
    assert pr.kind == "purchase_return"
    c = get_conn()
    qty = c.execute("SELECT qty FROM skus WHERE id='sku-bag'").fetchone()[0]
    assert qty == 90.0
    bal = c.execute(
        "SELECT khata_balance FROM parties WHERE id='mill-co'").fetchone()[0]
    assert bal == -(p.grand_total_paise - pr.grand_total_paise)  # dena shrinks


def test_purchase_does_not_poison_next_sale_rate():
    _stamp("mill se 100 bag 350 pe udhaar",
           party_raw="Mill Co", create_party=True)
    d = extract.hear("Ramesh ko 2 bag udhaar")
    assert d.lines[0].rate == 380.0


def test_sale_drains_stock_the_same_way():
    before = get_conn().execute(
        "SELECT qty FROM skus WHERE id='sku-box'").fetchone()[0]
    sale, _ = _stamp("Gupta ji 4 box 200 pe cash")
    after = get_conn().execute(
        "SELECT qty FROM skus WHERE id='sku-box'").fetchone()[0]
    assert after == before - 4.0
    ret, _ = _stamp("return 1 box Gupta ji 200 pe cash")
    final = get_conn().execute(
        "SELECT qty FROM skus WHERE id='sku-box'").fetchone()[0]
    assert final == after + 1.0


def test_purchase_without_items_or_supplier_asks_first():
    d = extract.hear("khareeda liya udhaar pe")
    with pytest.raises(DraftError):
        stamping.stamp(d.draft_id)
