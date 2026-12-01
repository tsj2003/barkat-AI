"""Place of supply respects owner-set party state when no GSTIN."""
from __future__ import annotations

from app import gst


def test_supply_state_uses_party_state_without_gstin():
    assert gst.supply_state("", "27", "07") == "27"
    assert gst.supply_state("", "", "07") == "07"
    assert gst.supply_state("27AABCU9603R1ZM", "07", "07") == "27"


def test_hsn_not_parsed_as_serial():
    from app import ocr
    f = ocr.paste_extract("Crompton LED\nHSN: 8539\nQty: 2")
    assert f["hsn"] == "8539"
    assert "8539" not in f["serials"]
