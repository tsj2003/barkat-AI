"""Long invoices spill to page 2+; ship-to is optional on the paper."""
from __future__ import annotations

from pypdf import PdfReader

from app import extract, kitab, pdf, shop, stamping
from app.models import EditBody, LineEdit


def _pdf_path(stamp) -> str:
    url = stamp.pdf_url  # /invoices/<slug>/<num>.pdf
    parts = url.strip("/").split("/")
    return str(pdf.INVOICE_DIR / parts[1] / parts[2])


def test_twenty_plus_items_make_multipage_pdf():
    shop.update("Long Bill Traders", city="Delhi", state_code="07",
                invoice_prefix="LBT", upi_id="lbt@upi")
    kitab.create_sku("switch", hsn="8536", last_rate=100)
    d = extract.hear("Ramesh ko 1 switch 100 pe cash")
    cur = extract.edit_draft(
        d.draft_id,
        EditBody(lines=[LineEdit(index=0, name="Item 1", qty=1, rate=10,
                                 gst_rate=18, hsn="8536", make_item=True)]),
    )
    while len(cur.lines) < 24:
        idx = len(cur.lines)
        cur = extract.edit_draft(
            d.draft_id,
            EditBody(lines=[LineEdit(
                index=idx, name=f"Item {idx + 1}", qty=1,
                rate=10 + idx, gst_rate=18, hsn="8536", make_item=True)]),
        )
    assert len(cur.lines) == 24
    s = stamping.stamp(d.draft_id)
    path = _pdf_path(s)
    n_pages = len(PdfReader(path).pages)
    assert n_pages >= 2, f"expected multipage, got {n_pages} @ {path}"


def test_ship_to_on_pdf_when_different():
    shop.update("Ship Co", city="Delhi", state_code="07",
                invoice_prefix="SHP", upi_id="ship@upi")
    kitab.create_sku("switch", hsn="8536", last_rate=100)
    d = extract.hear("Ramesh ko 1 switch 100 pe cash")
    extract.edit_draft(d.draft_id, EditBody(
        ship_same_as_bill=False,
        ship_name="Site Godown",
        ship_place="Okhla Phase 2",
        lines=[LineEdit(index=0, name="switch", qty=1, rate=100,
                        gst_rate=18, hsn="8536", make_item=True)],
    ))
    s = stamping.stamp(d.draft_id)
    text = "\n".join(
        p.extract_text() or "" for p in PdfReader(_pdf_path(s)).pages)
    assert "SHIP TO" in text
    assert "Site Godown" in text
    assert "Okhla Phase 2" in text


def test_ship_to_same_as_bill_is_full_address():
    shop.update("Ship Co", city="Delhi", state_code="07",
                invoice_prefix="SH2", upi_id="ship2@upi")
    kitab.create_party(
        "Dr Hospital",
        place="Sarvershwar Hospital Near Gangotri Restaurant, Damoh",
        gstin="",
    )
    kitab.create_sku("switch", hsn="8536", last_rate=100)
    d = extract.hear("Dr Hospital ko 1 switch 100 pe cash")
    extract.edit_draft(d.draft_id, EditBody(ship_same_as_bill=True))
    s = stamping.stamp(d.draft_id)
    text = "\n".join(
        p.extract_text() or "" for p in PdfReader(_pdf_path(s)).pages)
    assert "SHIP TO" in text
    assert "Sarvershwar Hospital" in text
    assert text.count("Gangotri") >= 2
