"""Empty-shop stock add and duplicate godown.

The live SKU 500 was PgCursor missing rowcount inside learn_alias.
The live godown 409 is the duplicate-name StockError, and it must stay 409.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import HTTPException

from app.db_engine import PgCursor
from app.main import on_blast
from conftest import make_client


class _Result:
    def __init__(self, rowcount):
        self.rowcount = rowcount
        self.description = None


def test_pg_cursor_rowcount_is_zero_not_missing():
    assert PgCursor(_Result(1), None).rowcount == 1
    assert PgCursor(_Result(0), None).rowcount == 0
    assert PgCursor(None, None).rowcount == -1


def test_duplicate_godown_409_is_not_an_internal_error():
    resp = asyncio.run(on_blast(None, HTTPException(409, "ye godown pehle se hai")))
    body = json.loads(resp.body)
    assert resp.status_code == 409
    assert body["detail"] == "ye godown pehle se hai"
    assert "andar galti" not in body["detail"]

    blown = asyncio.run(on_blast(None, RuntimeError("disk full")))
    fault = json.loads(blown.body)
    assert blown.status_code == 500
    assert "disk full" in fault["detail"]
    assert "Traceback" not in fault["detail"]


def _shop():
    from app import accounts

    tok = accounts.signup(
        "9811199910", "2468", "Juneja Trading",
        profile={"upi_id": "juneja@upi"},
    )["token"]
    return make_client(tok)


def test_short_name_with_qty_lands_on_the_ledger():
    c = _shop()
    made = c.post("/api/skus", json={"name": "tsj", "qty": 10})
    assert made.status_code == 200, made.text
    body = made.json()
    assert body["created"] is True
    assert "andar galti" not in made.text

    cards = c.get("/api/stock")
    assert cards.status_code == 200, cards.text
    hit = next(row for row in cards.json() if row["name"].casefold() == "tsj")
    assert hit["qty"] == 10

    detail = c.get(f"/api/stock/{body['id']}")
    assert detail.status_code == 200, detail.text
    card = detail.json()
    assert card["qty"] == 10
    assert card["last_rate"] is None
    assert isinstance(card["value_paise"], int)
    assert card["moves"][0]["reason"] == "opening"
    assert card["moves"][0]["qty"] == 10
    assert card["moves"][0]["instrument_id"] is None
    assert c.get("/api/bills/history").json()["total"] == 0


def test_duplicate_godown_and_delete_rules():
    c = _shop()
    first = c.post("/api/godowns", json={"name": "ghar"})
    assert first.status_code == 200, first.text
    again = c.post("/api/godowns", json={"name": "Ghar"})
    assert again.status_code == 409
    assert again.json()["detail"] == "ye godown pehle se hai"
    assert "andar galti" not in again.text
    assert "Traceback" not in again.text

    rooms = c.get("/api/godowns").json()
    main = next(g for g in rooms if g["is_default"])
    refused = c.delete(f"/api/godowns/{main['id']}")
    assert refused.status_code == 409
    assert "mukhya" in refused.json()["detail"]
    assert "andar galti" not in refused.text

    extra = first.json()
    sku = c.post("/api/skus", json={"name": "dabba", "qty": 2})
    assert sku.status_code == 200, sku.text
    moved = c.post("/api/stock/transfer", json={
        "sku_id": sku.json()["id"],
        "qty": 2,
        "from_godown_id": main["id"],
        "to_godown_id": extra["id"],
        "note": "ghar me rakha",
    })
    assert moved.status_code == 200, moved.text
    held = c.delete(f"/api/godowns/{extra['id']}")
    assert held.status_code == 409
    assert "maal" in held.json()["detail"]
    assert "andar galti" not in held.text

    empty = c.post("/api/godowns", json={"name": "chhat"})
    assert empty.status_code == 200, empty.text
    gone = c.delete(f"/api/godowns/{empty.json()['id']}")
    assert gone.status_code == 200, gone.text
    left = {g["id"] for g in c.get("/api/godowns").json()}
    assert empty.json()["id"] not in left
    assert main["id"] in left


def test_opening_cost_is_stock_value_and_sale_rate_is_not_copied():
    c = _shop()
    made = c.post("/api/skus", json={
        "name": "wire", "qty": 10, "last_rate": 80, "cost_rate": 25.5,
    })
    assert made.status_code == 200, made.text
    sku_id = made.json()["id"]
    hit = next(r for r in c.get("/api/stock").json() if r["id"] == sku_id)
    assert hit["qty"] == 10
    assert hit["last_rate"] == 80
    assert hit["value_sourced"] is True
    assert hit["value_paise"] == 10 * 2550
    detail = c.get(f"/api/stock/{sku_id}").json()
    assert detail["moves"][0]["reason"] == "opening"
    assert detail["moves"][0]["instrument_id"] is None
    assert detail["moves"][0]["unit_cost_paise"] == 2550
    assert c.get("/api/bills/history").json()["total"] == 0


def test_opening_without_cost_is_zero_even_when_sale_rate_is_set():
    c = _shop()
    made = c.post("/api/skus", json={"name": "nail", "qty": 4, "last_rate": 12})
    assert made.status_code == 200, made.text
    hit = next(r for r in c.get("/api/stock").json() if r["id"] == made.json()["id"])
    assert hit["qty"] == 4
    assert hit["last_rate"] == 12
    assert hit["value_paise"] == 0
    assert hit["value_sourced"] is False


def test_rename_godown_keeps_stock_and_duplicate_stays_409():
    c = _shop()
    sku = c.post("/api/skus", json={"name": "dabba", "qty": 3, "cost_rate": 10})
    assert sku.status_code == 200, sku.text
    rooms = c.get("/api/godowns").json()
    main = next(g for g in rooms if g["is_default"])
    renamed = c.patch(f"/api/godowns/{main['id']}", json={"name": "Counter"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Counter"
    assert renamed.json()["is_default"] is True
    card = c.get(f"/api/stock/{sku.json()['id']}").json()
    assert card["qty"] == 3
    assert card["value_paise"] == 3000
    extra = c.post("/api/godowns", json={"name": "ghar"})
    assert extra.status_code == 200, extra.text
    clash = c.patch(f"/api/godowns/{extra.json()['id']}", json={"name": "counter"})
    assert clash.status_code == 409
    assert clash.json()["detail"] == "ye godown pehle se hai"
    assert "andar galti" not in clash.text
    blank = c.patch(f"/api/godowns/{main['id']}", json={"name": " "})
    assert blank.status_code == 409
    assert "naam" in blank.json()["detail"]
    listed = c.get("/api/godowns").json()
    assert any(g["id"] == main["id"] and g["name"] == "Counter" for g in listed)
    assert card["moves"][0]["reason"] == "opening"


def test_photo_confirm_writes_ledger_and_not_a_bill():
    c = _shop()
    out = c.post("/api/stock/photo", json={
        "kind": "product",
        "lines": [{"name": "school tie", "qty": "2"}],
    })
    assert out.status_code == 200, out.text
    added = out.json()["added"][0]
    detail = c.get(f"/api/stock/{added['sku_id']}").json()
    assert detail["qty"] == 2
    assert any(m["reason"] == "ocr" and m["qty"] == 2 for m in detail["moves"])
    assert c.get("/api/bills/history").json()["total"] == 0


def test_second_speak_appends_to_the_same_bill():
    c = _shop()
    first = c.post("/api/hear", json={
        "text": "Prabhgun ko ek toffee teen rupaye ki di",
    })
    assert first.status_code == 200, first.text
    draft = first.json()
    second = c.post(
        f"/api/drafts/{draft['draft_id']}/append",
        json={"text": "do biscuit paanch rupaye"},
    )
    assert second.status_code == 200, second.text
    again = second.json()
    assert again["draft_id"] == draft["draft_id"]
    names = [(ln.get("raw_name") or "").casefold() for ln in again["lines"]]
    assert any("toffee" in n for n in names)
    assert any("biscuit" in n for n in names)
    assert again["party"]["name"] == "Prabhgun"
    assert again["pay_mode"] == draft["pay_mode"] == "cash"
    assert again["lines"][0]["qty"] == 1
    assert again["lines"][0]["rate"] == 3
    assert again["lines"][1]["qty"] == 2
    assert again["lines"][1]["rate"] == 5
    assert c.get("/api/bills/history").json()["total"] == 0


def test_school_tie_admit_does_not_need_a_serial():
    c = _shop()
    heard = c.post("/api/hear", json={"text": "2 school tie"})
    assert heard.status_code == 200, heard.text
    draft_id = heard.json()["draft_id"]
    out = c.post(f"/api/drafts/{draft_id}/admit-item", json={
        "name": "school tie",
        "qty": 2,
        "line_index": 0,
    })
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["bill_pending"] is True
    assert body["stock_qty"] == 2
    assert body["draft"]["draft_id"] == draft_id
    detail = c.get(f"/api/stock/{body['sku_id']}").json()
    assert detail["track"] == "qty"
    assert detail["qty"] == 2
    assert any(m["reason"] == "speak" and m["qty"] == 2 for m in detail["moves"])
    assert c.get("/api/bills/history").json()["total"] == 0
