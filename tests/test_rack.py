"""Intelligent rack: shop brands, sam→Samsung, led→brand shelf."""
from __future__ import annotations

from app import kitab, matcher, rack
from app.db import get_conn


def _electronics_shelf():
    kitab.create_sku(
        "Samsung LED 32", unit="pcs", brand="Samsung", model="UA32T",
        aliases=["led", "tv"], last_rate=12000,
    )
    kitab.create_sku(
        "Bronx LED 24", unit="pcs", brand="Bronx", model="BX24",
        aliases=["led"], last_rate=8000,
    )
    kitab.create_sku(
        "Haier Fridge", unit="pcs", brand="Haier", model="HRF190",
        aliases=["fridge"], last_rate=15000,
    )
    kitab.create_sku(
        "Samsung Fridge", unit="pcs", brand="Samsung", model="RT28",
        aliases=["fridge"], last_rate=22000,
    )


def test_sam_recommends_samsung_brand():
    _electronics_shelf()
    out = kitab.suggest_catalog("sam")
    names = [b["name"].lower() for b in out["brands"]]
    assert any("samsung" in n for n in names), out["brands"]
    assert out["rack"] is not None
    assert out["rack"]["kind"] in ("brand", "category")
    # Samsung SKUs should surface in items
    brands = {x.get("brand", "").lower() for x in out["items"]}
    assert "samsung" in brands


def test_led_category_rack_lists_brands():
    _electronics_shelf()
    out = kitab.suggest_catalog("led")
    brand_names = {b["name"].lower() for b in out["brands"]}
    assert "samsung" in brand_names
    assert "bronx" in brand_names
    # fridge-only brand should not dominate LED rack
    assert out["rack"] and out["rack"]["kind"] == "category"
    assert out["rack"]["token"] == "led"


def test_brand_aliases_learned_on_create():
    kitab.create_sku("Syska Bulb", unit="pcs", brand="Syska", aliases=["bulb"])
    rows = get_conn().execute(
        "SELECT alias_norm FROM aliases WHERE kind='sku' AND entity_id LIKE 'syska%'"
    ).fetchall()
    aliases = {r["alias_norm"] for r in rows}
    assert "syska" in aliases
    # short stem
    assert any(a.startswith("sys") for a in aliases)


def test_match_sku_sam_led_filters_to_samsung():
    _electronics_shelf()
    ref = matcher.match_sku("samsung led")
    assert ref.status in ("resolved", "ambiguous")
    if ref.status == "resolved":
        assert "samsung" in (ref.brand or "").lower() or "samsung" in ref.name.lower()
    else:
        assert all(
            "samsung" in (c.brand or "").lower() or "samsung" in c.name.lower()
            for c in ref.candidates
        )


def test_ambiguous_candidates_carry_brand():
    _electronics_shelf()
    ref = matcher.match_sku("led")
    assert ref.status == "ambiguous"
    assert len(ref.candidates) >= 2
    assert any(c.brand for c in ref.candidates)


def test_shop_rack_api_empty_lists_brands():
    from app import accounts
    from conftest import make_client
    tok = accounts.signup(
        "9755511888", "2468", "Rack Dukaan",
        trade="electronics",
        profile={"upi_id": "rack@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={
        "name": "Samsung LED", "brand": "Samsung", "aliases": ["led"],
        "unit": "pcs", "last_rate": 9999,
    })
    c.post("/api/skus", json={
        "name": "Bronx LED", "brand": "Bronx", "aliases": ["led"],
        "unit": "pcs", "last_rate": 4999,
    })
    r = c.get("/api/catalog/rack")
    assert r.status_code == 200
    brands = {b["name"].lower() for b in r.json()["brands"]}
    assert "samsung" in brands and "bronx" in brands
    r2 = c.get("/api/catalog/suggest", params={"q": "sam"})
    assert r2.status_code == 200
    assert any("samsung" in b["name"].lower() for b in r2.json()["brands"])


def test_stem_expand_sam():
    assert "samsung" in rack.expand_needle("sam")
    assert "sam" in rack.stems_for_brand("Samsung")


def test_empty_suggest_shape():
    out = kitab.suggest_catalog("")
    assert out["items"] == []
    assert out["serials"] == []
    assert out["brands"] == []
    assert out["rack"] is None
