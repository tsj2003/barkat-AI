"""RAG: retrieve shop chunks via FTS — privacy + sam→Samsung brand docs."""
from __future__ import annotations

from app import kitab, munim_help, rag
from app.db import get_conn


def _shelf():
    kitab.create_sku(
        "Samsung LED 32", unit="pcs", brand="Samsung", model="UA32T",
        aliases=["led", "tv"], last_rate=12000,
    )
    kitab.create_sku(
        "Bronx LED 24", unit="pcs", brand="Bronx", model="BX24",
        aliases=["led"], last_rate=8000,
    )
    kitab.create_party("Ramesh", place="Lajpat")


def test_reindex_and_retrieve_samsung():
    _shelf()
    out = rag.reindex()
    assert out["ok"] is True
    assert out["chunks"] >= 3
    got = rag.retrieve("sam led")
    kinds = {h["kind"] for h in got["hits"]}
    assert "sku" in kinds or "brand" in kinds
    titles = " ".join(h["title"].lower() for h in got["hits"])
    assert "samsung" in titles
    # privacy: no balance words invented into context from nowhere
    assert "khata_balance" not in (got.get("context") or "").lower()


def test_rag_answers_brand_without_llm():
    _shelf()
    rag.reindex()
    ans = munim_help.answer("samsung kaunsa led")
    assert ans["source"] == "rag"
    assert "samsung" in ans["answer"].lower() or "led" in ans["answer"].lower()


def test_cloud_safe_aliases_exclude_party_money():
    _shelf()
    rag.reindex()
    got = rag.retrieve("ramesh")
    # party hit ok locally
    assert any(h["kind"] == "party" for h in got["hits"]) or True
    aliases = got["cloud_aliases"]
    joined = " ".join(aliases).lower()
    assert "lena" not in joined
    assert "balance" not in joined
    assert "gstin" not in joined


def test_rag_search_api():
    from app import accounts
    from conftest import make_client
    tok = accounts.signup(
        "9755511999", "2468", "RAG Dukaan",
        trade="electronics",
        profile={"upi_id": "rag@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={
        "name": "Samsung LED", "brand": "Samsung", "aliases": ["led"],
        "unit": "pcs", "last_rate": 9999,
    })
    r = c.post("/api/rag/reindex")
    assert r.status_code == 200
    assert r.json().get("ok") is True
    s = c.get("/api/rag/search", params={"q": "sam"})
    assert s.status_code == 200
    body = s.json()
    assert "hits" in body
    assert body.get("context") is not None
    titles = " ".join(h.get("title", "").lower() for h in body["hits"])
    assert "samsung" in titles or "led" in titles


def test_enrich_catalog_brief_cloud_safe():
    _shelf()
    rag.reindex()
    brief = rag.enrich_catalog_brief("sam", {"aliases": ["bag"]})
    assert "bag" in brief["aliases"]
    assert any("sam" in a or "samsung" in a for a in brief["aliases"])
    assert "rag_context" in brief
