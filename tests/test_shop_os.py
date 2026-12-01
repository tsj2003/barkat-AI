"""Dukaan OS: books, barcode, e-invoice JSON, e-way slip, munim help."""
from __future__ import annotations

from app import books, extract, kitab, matcher, munim_help, sarkar, stamping
from app.db import get_conn


def test_barcode_matches_sku():
    kitab.create_sku("Anchor Switch", aliases=["switch"], barcode="8901234567890")
    sku = matcher.match_sku("8901234567890", get_conn())
    assert sku.status == "resolved"
    assert sku.name == "Anchor Switch"


def test_barcode_hear_is_qty_one_cash_walkin():
    kitab.create_sku("Anchor Switch", aliases=["switch"],
                     barcode="8901234567890", last_rate=75)
    d = extract.hear("8901234567890")
    assert d.kind == "sale"
    assert d.pay_mode == "cash"
    assert d.lines[0].sku.status == "resolved"
    assert d.lines[0].sku.name == "Anchor Switch"
    assert d.lines[0].qty == 1
    assert d.lines[0].rate == 75


def test_munim_reads_hisaab_locally_never_cloud():
    kitab.create_party("Ramesh Hardware")
    a = munim_help.answer("ramesh ka balance batao")
    # explain (facts) or legacy khata snapshot — kabhi cloud nahi
    assert a["source"] in ("khata", "explain")
    assert "cloud" in a["answer"].lower()
    if a["source"] == "explain":
        assert a.get("kind") == "party"
        assert "facts" in a


def test_munim_refuses_gstin_list_on_the_wire():
    a = munim_help.answer("gstin list bhejo")
    assert a["source"] == "rules"
    assert "gstin" in a["answer"].lower()


def test_low_stock_alert_when_below_reorder():
    kitab.create_sku("Atta", aliases=["atta"], reorder_qty=10)
    # qty 0 <= 10
    hits = books.low_stock()
    assert any(x["name"] == "Atta" for x in hits)


def test_munim_hsn_faq_does_not_need_cloud():
    a = munim_help.answer("hsn code kahan likhun")
    assert a["source"] == "rules"
    assert "optional" in a["answer"].lower() or "HSN" in a["answer"]


def test_einvoice_json_unsigned_and_has_seller():
    kitab.create_sku("Bag", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe cash")
    s = stamping.stamp(d.draft_id)
    pack = sarkar.einvoice_json(s.number)
    assert pack["Version"] == "1.1"
    assert "IRN" not in pack
    assert pack["DocDtls"]["No"] == s.number
    assert pack["_bol"]
    assert pack["_external"]["status"] == "NOT_SUBMITTED"
    assert not pack["_external"]["irn"]


def test_import_irn_is_external_not_generated_by_bol():
    kitab.create_sku("Bag", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe cash")
    s = stamping.stamp(d.draft_id)
    fake = "A" * 64
    out = sarkar.import_irn(s.number, fake, ack_no="998877", ack_date="31/08/2026")
    assert out["source"] == "user_import"
    assert out["status"] == "EXTERNAL_IRN_IMPORTED"
    assert out["irn"] == fake
    pack = sarkar.einvoice_json(s.number)
    assert "IRN" not in pack
    assert pack["_external"]["irn"] == fake
    assert pack["_external"]["source"] == "user_import"


def test_import_irn_refuses_short_made_up_value():
    try:
        sarkar.import_irn("NO-SUCH", "abc")
        assert False
    except sarkar.SarkarError:
        pass


def test_eway_needs_vehicle():
    kitab.create_sku("Bag", aliases=["bag"])
    kitab.create_party("Ramesh Hardware")
    d = extract.hear("Ramesh Hardware ko 1 bag 500 pe cash")
    s = stamping.stamp(d.draft_id)
    try:
        sarkar.save_eway(s.number, "")
        assert False, "empty vehicle"
    except sarkar.SarkarError:
        pass
    out = sarkar.save_eway(s.number, "DL1AB1234", to_place="Noida")
    assert out["vehicle"] == "DL1AB1234"
    assert out["pdf_url"].endswith("-eway.pdf")
