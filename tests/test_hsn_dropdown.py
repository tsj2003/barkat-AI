"""HSN dropdown + GST Portal-style search + OCR serials."""
from __future__ import annotations

from pathlib import Path

import pytest

from app import hsn_gst, ocr
from app.hsn_gst import options
from conftest import make_client

GSTN_SAMPLE = Path(__file__).parent / "fixtures" / "gstn_hsn_sample.csv"


def test_hsn_options_cover_product_kinds():
    opts = options()
    assert len(opts) >= 40
    hsns = {o["hsn"] for o in opts}
    assert "8536" in hsns          # switch
    assert "8528" in hsns          # TV
    assert "1905" in hsns          # biscuits / kirana
    assert "4820" in hsns          # notebooks Nil
    assert "7113" in hsns          # jewellery 3%
    assert "3004" in hsns          # medicines
    for o in opts:
        assert o["hsn"] and o["label"]
        assert o["gst_rate"] in (0, 0.25, 1.5, 3, 5, 18, 40)


def test_ocr_paste_exposes_serial_for_read_api_shape():
    fields = ocr.paste_extract("Haier LED\nS/N: SN-HAIER-TEST-001\nHSN: 8528")
    assert "SN-HAIER-TEST-001" in [s.upper() for s in fields["serials"]]
    assert fields["hsn"] == "8528"


def test_hsn_api_lists_options():
    a = make_client().post("/api/signup", json={
        "phone": "9755511888", "pin": "1234", "shop_name": "HSN Shop",
        "upi_id": "hsn@upi", "trade": "general",
    }).json()
    r = make_client(a["token"]).get("/api/hsn")
    assert r.status_code == 200
    body = r.json()
    opts = body["options"]
    assert any(o["hsn"] == "8536" for o in opts)
    assert "GST Portal" in (body.get("source") or {}).get("primary", "")


def test_search_by_description_like_gst_portal():
    out = hsn_gst.search("LED TV")
    hsns = [o["hsn"] for o in out["options"]]
    assert "8528" in hsns
    assert "852872" in hsns
    assert "searchhsnsac" in out["source"]["search_url"]


def test_lookup_colour_led_tv_uses_852872():
    hsn, rate = hsn_gst.lookup("Haier LED TV")
    assert hsn == "852872"
    assert rate == 18.0
    heading, hrate = hsn_gst.lookup("Dell monitor")
    assert heading == "8528"
    assert hrate == 18.0


def test_search_by_code_and_keyword():
    by_code = hsn_gst.search("8536")
    assert by_code["options"][0]["hsn"].startswith("8536")
    by_word = hsn_gst.search("switch")
    assert any(o["hsn"] == "8536" for o in by_word["options"])


def test_lookup_stays_on_static_rate_table():
    hsn, rate = hsn_gst.lookup("switch")
    assert hsn == "8536"
    assert rate == 18.0


def test_import_gstn_csv_related_4_6_8(tmp_path, monkeypatch):
    dest = tmp_path / "hsn_directory.json"
    monkeypatch.setattr(hsn_gst, "DIR_PATH", dest)
    hsn_gst._dir_cached = None
    hsn_gst._dir_mtime = None
    result = hsn_gst.import_gstn_csv(GSTN_SAMPLE)
    assert result["rows"] >= 8
    hsn_gst._dir_cached = None
    out = hsn_gst.search("8528")
    tv = next(o for o in out["options"] if o["hsn"] == "8528")
    assert "852872" in tv["related"]
    colour = next(o for o in out["options"] if o["hsn"] == "852872")
    assert colour["digits"] == 6
    assert colour["gst_rate"] == 18.0
    sac = hsn_gst.search("9983")
    assert sac["options"][0]["kind"] == "services"


def test_import_rejects_excel_binary(tmp_path, monkeypatch):
    xlsx = tmp_path / "hsn.xlsx"
    xlsx.write_bytes(b"PK fake-xlsx")
    monkeypatch.setattr(hsn_gst, "DIR_PATH", tmp_path / "dir.json")
    with pytest.raises(hsn_gst.HsnImportError, match="CSV"):
        hsn_gst.import_gstn_csv(xlsx)


def test_hsn_api_search_query():
    a = make_client().post("/api/signup", json={
        "phone": "9755511999", "pin": "1234", "shop_name": "HSN Search",
        "upi_id": "hsn2@upi", "trade": "general",
    }).json()
    r = make_client(a["token"]).get("/api/hsn", params={"q": "switch", "limit": 8})
    assert r.status_code == 200
    opts = r.json()["options"]
    assert opts
    assert any(o["hsn"] == "8536" for o in opts)
    assert len(opts) <= 8
