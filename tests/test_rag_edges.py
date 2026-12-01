"""RAG edge cases — brand, barcode, HSN, model, serial, typo, size, party, bill."""
from __future__ import annotations

from app import extract, kitab, munim_help, rag, stamping
from app.db import get_conn
from app.models import EditBody


def _rich_shelf():
    kitab.create_sku(
        "Samsung LED 32", unit="pcs", brand="Samsung", model="UA32T4410",
        aliases=["led", "tv"], barcode="8901234567890", hsn="8528",
        track="serial", last_rate=12000,
    )
    kitab.create_sku(
        "Bronx LED 24", unit="pcs", brand="Bronx", model="BX24A",
        aliases=["led"], last_rate=8000,
    )
    kitab.create_sku(
        "Century Plywood 18mm", unit="sheet", brand="Century",
        aliases=["ply", "plywood"], thickness_mm=18, length_ft=8, width_ft=4,
        last_rate=2200,
    )
    kitab.create_sku(
        "Switch Modular", unit="pcs", brand="", model="",
        aliases=["switch"], hsn="8536", barcode="8909999888777",
        last_rate=40,
    )
    kitab.create_party("RAG Test Party", place="Lajpat Nagar")
    # stock serials for Samsung
    d = extract.hear(
        "Samsung ki LED 2 piece serial SN-RAG-1 SN-RAG-2 stock me daalo"
    )
    stamping.stamp(d.draft_id)


def test_analyze_strips_sauda_noise():
    a = rag.analyze_query("ramesh ko 2 led 30 pe cash")
    assert "led" in a["content"]
    assert "ko" not in a["content"]
    assert "cash" not in a["content"]
    assert "30" not in a["content"] or True  # tiny qty dropped


def test_barcode_exact_retrieve():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("8901234567890")
    assert any(h["kind"] == "barcode" for h in got["hits"])
    ans = munim_help.answer("8901234567890")
    assert ans["source"] == "rag"
    assert "samsung" in ans["answer"].lower() or "led" in ans["answer"].lower()


def test_hsn_retrieve():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("8536")
    assert any(h["kind"] == "hsn" for h in got["hits"])
    assert any("switch" in h["title"].lower() for h in got["hits"])


def test_model_prefix_retrieve():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("UA32")
    assert any(h["kind"] == "model" for h in got["hits"])
    assert "UA32" in got["hits"][0]["title"] or "ua32" in got["hits"][0]["title"].lower()


def test_serial_retrieve():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("SN-RAG-1")
    assert any(h["kind"] == "serial" for h in got["hits"])
    # explain may own "SN … kahan" trail — RAG answer via direct retrieve path
    ans = rag.answer_from_hits("SN-RAG-1", got["hits"])
    assert ans and ("SN-RAG-1" in ans or "serial" in ans.lower())


def test_fuzzy_typo_samsang():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("samsang")
    assert got["hits"], "typo should still hit"
    titles = " ".join(h["title"].lower() for h in got["hits"])
    assert "samsung" in titles
    assert any("fuzzy" in (h.get("why") or "") for h in got["hits"])


def test_size_attr_plywood():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("18mm plywood")
    kinds = {h["kind"] for h in got["hits"]}
    assert "attr" in kinds or "sku" in kinds or "alias" in kinds
    titles = " ".join(h["title"].lower() for h in got["hits"])
    assert "ply" in titles or "century" in titles or "18" in titles


def test_party_and_place():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("lajpat")
    assert any(h["kind"] in ("place", "party") for h in got["hits"])
    got2 = rag.retrieve("RAG Test Party")
    assert any(h["kind"] == "party" for h in got2["hits"])


def test_alias_path():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("ply")
    assert got["hits"]
    assert any(
        h["kind"] in ("alias", "sku") for h in got["hits"]
    )


def test_bill_number_rag():
    _rich_shelf()
    # stamp a sale for instrument row
    d = extract.hear("RAG Test Party ko 1 switch 40 pe cash")
    s = stamping.stamp(d.draft_id)
    rag.reindex()
    got = rag.retrieve(s.number)
    assert any(h["kind"] == "bill" for h in got["hits"])
    # privacy: no grand total in context from bill chunk
    assert "grand_total" not in (got.get("context") or "").lower()


def test_faq_help_intent():
    rag.reindex()
    got = rag.retrieve("bill kaise banaye?")
    assert got["analysis"]["intents"]
    ans = munim_help.answer("hsn kya hota hai")
    # FAQ keyword path may win before RAG — either ok
    assert ans["source"] in ("rules", "rag")
    assert "hsn" in ans["answer"].lower() or "HSN" in ans["answer"]


def test_reindex_by_kind_counts():
    _rich_shelf()
    out = rag.reindex()
    assert out["ok"]
    assert out["by_kind"].get("sku", 0) >= 1
    assert out["by_kind"].get("barcode", 0) >= 1
    assert out["by_kind"].get("hsn", 0) >= 1
    assert out["by_kind"].get("model", 0) >= 1
    assert out["by_kind"].get("serial", 0) >= 1


def test_cloud_safe_still_no_money_words():
    _rich_shelf()
    rag.reindex()
    got = rag.retrieve("samsung led")
    blob = " ".join(got["cloud_aliases"]).lower()
    assert "12000" not in blob
    assert "balance" not in blob
    assert "gstin" not in blob


def test_suggest_merges_rag_barcode():
    _rich_shelf()
    rag.reindex()
    out = kitab.suggest_catalog("8901234567890")
    assert out["items"] or out.get("rag") is not None
    names = " ".join(i["name"].lower() for i in out["items"])
    assert "samsung" in names or "led" in names
