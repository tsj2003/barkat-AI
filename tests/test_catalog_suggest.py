"""Catalog typeahead: naam / model / serial prefix — Tally item lookup.

Serial sirf jo godown me 'in' hain. Sold unit dropdown me nahi aata.
"""
from __future__ import annotations

from app import extract, kitab, stamping
from app.models import EditBody


def _tv():
    kitab.create_sku(
        "Haier LED", unit="pcs", track="serial", brand="Haier",
        model="LE32K666", aliases=["led", "tv"],
    )
    d = extract.hear("Haier ki LED 2 piece serial SN111 SN222 stock me daalo")
    stamping.stamp(d.draft_id)


def test_suggest_by_model_prefix():
    _tv()
    out = kitab.suggest_catalog("LE32")
    names = [x["name"] for x in out["items"]]
    assert any("Haier" in n for n in names)
    assert out["items"][0]["model"] == "LE32K666"
    assert out["items"][0]["track"] == "serial"


def test_suggest_by_serial_prefix():
    _tv()
    out = kitab.suggest_catalog("SN11")
    codes = [s["code"].upper() for s in out["serials"]]
    assert "SN111" in codes
    assert "SN222" not in codes
    hit = next(s for s in out["serials"] if s["code"].upper() == "SN111")
    assert "Haier" in hit["sku_name"]


def test_sku_scoped_serial_dropdown():
    _tv()
    out = kitab.suggest_catalog("", sku_id="haier-led")
    codes = {s["code"].upper() for s in out["serials"]}
    assert codes == {"SN111", "SN222"}
    filtered = kitab.suggest_catalog("222", sku_id="haier-led")
    assert [s["code"].upper() for s in filtered["serials"]] == ["SN222"]


def test_sold_serial_drops_out_of_dropdown():
    _tv()
    kitab.create_party("Ramesh")
    d = extract.hear("ramesh ko 1 led 5000 pe udhaar")
    extract.edit_draft(d.draft_id, EditBody(serials=["SN111"]))
    stamping.stamp(d.draft_id)
    out = kitab.suggest_catalog("", sku_id="haier-led")
    codes = {s["code"].upper() for s in out["serials"]}
    assert "SN111" not in codes
    assert "SN222" in codes


def test_empty_query_is_empty_until_sku_scoped():
    _tv()
    assert kitab.suggest_catalog("") == {
        "items": [], "serials": [], "brands": [], "rack": None,
    }


def test_suggest_api_needs_login_and_returns_serials():
    from app import accounts
    from conftest import make_client
    tok = accounts.signup("9755500099", "2468", "Suggest Dukaan",
                          trade="electronics",
                          profile={"upi_id": "sug@upi"})["token"]
    c = make_client(tok)
    c.post("/api/skus", json={
        "name": "Haier LED", "unit": "pcs", "track": "serial",
        "brand": "Haier", "model": "LE32K666", "aliases": ["led"]})
    d = c.post("/api/hear", json={
        "text": "Haier ki LED 1 piece serial SN-API-1 stock me daalo"}).json()
    assert c.post(f"/api/drafts/{d['draft_id']}/stamp").status_code == 200
    r = c.get("/api/catalog/suggest", params={"q": "SN-API"})
    assert r.status_code == 200, r.text
    codes = [s["code"].upper() for s in r.json()["serials"]]
    assert "SN-API-1" in codes
    r2 = c.get("/api/catalog/suggest", params={"q": "LE32"})
    assert any("Haier" in x["name"] for x in r2.json()["items"])
