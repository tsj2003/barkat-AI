"""Photo and bill stock intake. Sarvam is mocked. Stock moves only after confirm."""
from __future__ import annotations

from app import db, kitab, ocr, stock
from app.settings import settings
from conftest import make_client


def test_present_photo_keeps_read_lines_as_paise():
    draft = ocr.present_photo(
        {
            "reader": "sarvam",
            "kind": "bill",
            "lines": [
                {
                    "raw_name": "Anchor Switch",
                    "qty": 4,
                    "rate": 40,
                    "hsn": "8536",
                    "uncertain": ["rate"],
                },
                {"raw_name": "", "qty": 1, "rate": 99},
                {"raw_name": "Fortune Tel", "qty": 2, "rate": 10.2},
            ],
        },
        "Anchor Switch\nFortune Tel",
        [],
    )
    assert draft["reader"] == "sarvam"
    assert draft["kind"] == "bill"
    assert [row["name"] for row in draft["lines"]] == ["Anchor Switch", "Fortune Tel"]
    assert draft["lines"][0]["qty"] == "4"
    assert draft["lines"][0]["rate_paise"] == 4000
    assert isinstance(draft["lines"][0]["rate_paise"], int)
    assert "rate" in draft["lines"][0]["uncertain"]
    assert draft["lines"][1]["rate_paise"] == 1020
    assert "Ghost Item" not in [row["name"] for row in draft["lines"]]


def test_read_photo_uses_local_ocr_when_sarvam_is_off(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "")

    def boom(*_a, **_k):
        raise AssertionError("Sarvam was called without a key")

    monkeypatch.setattr("app.providers.sarvam_vision.httpx.post", boom)
    monkeypatch.setattr(
        ocr,
        "ocr_extract",
        lambda _b: (
            {
                "raw_text": "TAX INVOICE\nAnchor Switch 4",
                "raw_name": "Anchor Switch",
                "qty": 4,
                "hsn": "8536",
                "rate": 40,
                "ean": "",
                "serials": [],
                "lines": [{
                    "raw_name": "Anchor Switch",
                    "qty": 4,
                    "hsn": "8536",
                    "rate": 40,
                }],
            },
            "TAX INVOICE\nAnchor Switch 4",
        ),
    )
    fields, raw, _uncertain = ocr.read_photo(b"img")
    assert fields["reader"] == "local"
    draft = ocr.present_photo(fields, raw, [])
    assert draft["reader"] == "local"
    assert draft["lines"][0]["name"] == "Anchor Switch"
    assert draft["lines"][0]["rate_paise"] == 4000


def test_read_photo_does_not_fall_through_when_sarvam_read_a_name(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    def vision(_image, filename="stock.jpg"):
        return {
            "fields": {
                "raw_name": "Soap",
                "qty": 2,
                "rate": 15,
                "hsn": "",
                "ean": "",
                "barcode": "",
                "serials": [],
                "kind": "product",
            },
            "raw": "Soap",
            "uncertain": [],
            "source": "sarvam",
        }

    monkeypatch.setattr("app.providers.sarvam_vision.extract_stock_photo", vision)

    def local(_b):
        raise AssertionError("local OCR ran after Sarvam read the photo")

    monkeypatch.setattr(ocr, "ocr_extract", local)
    fields, _raw, _uncertain = ocr.read_photo(b"img")
    assert fields["reader"] == "sarvam"
    assert fields["raw_name"] == "Soap"


def test_confirm_adds_quantity_instead_of_replacing_it():
    kitab.create_sku("Anchor Switch")
    with db.tx() as c:
        added = stock.confirm_photo(
            c,
            [{"name": "Anchor Switch", "qty": "4", "rate_paise": 4000, "hsn": "8536"}],
            kind="bill",
        )
    sku_id = added[0]["sku_id"]
    assert added[0]["created"] is False
    assert stock.qty_of(db.get_conn(), sku_id) == 4
    with db.tx() as c:
        stock.confirm_photo(
            c,
            [{"name": "Anchor Switch", "qty": "1", "rate_paise": 4000}],
            kind="bill",
        )
    assert stock.qty_of(db.get_conn(), sku_id) == 5
    moves = db.get_conn().execute(
        "SELECT reason, note FROM stock_moves WHERE sku_id = ? AND reason = 'ocr'",
        (sku_id,),
    ).fetchall()
    assert len(moves) == 2
    assert "rate_paise=4000" in moves[0]["note"]
    row = db.get_conn().execute(
        "SELECT last_rate FROM skus WHERE id = ?", (sku_id,)
    ).fetchone()
    assert row["last_rate"] is None


def test_confirm_creates_a_new_sku_then_receives_it():
    with db.tx() as c:
        added = stock.confirm_photo(
            c,
            [{"name": "Neem Soap", "qty": "2", "rate_paise": 2500}],
            kind="product",
        )
    assert added[0]["created"] is True
    row = db.get_conn().execute(
        "SELECT qty, last_rate FROM skus WHERE id = ?", (added[0]["sku_id"],)
    ).fetchone()
    assert float(row["qty"]) == 2
    assert float(row["last_rate"]) == 25


def test_barcode_match_adds_to_that_sku():
    kitab.create_sku("Old Soap", barcode="8901234567890")
    with db.tx() as c:
        added = stock.confirm_photo(
            c,
            [{
                "name": "Totally Different",
                "qty": "3",
                "barcode": "8901234567890",
            }],
            kind="product",
        )
    assert added[0]["created"] is False
    assert stock.qty_of(db.get_conn(), added[0]["sku_id"]) == 3
    names = [r["name"] for r in db.get_conn().execute("SELECT name FROM skus")]
    assert not any("Different" in name for name in names)


def test_close_name_does_not_land_on_another_sku():
    kitab.create_sku("Anchor Switch")
    with db.tx() as c:
        added = stock.confirm_photo(
            c,
            [{"name": "Switch Board", "qty": "2"}],
            kind="product",
        )
    assert added[0]["created"] is True
    anchor = db.get_conn().execute(
        "SELECT qty FROM skus WHERE name = 'Anchor Switch'"
    ).fetchone()
    assert float(anchor["qty"]) == 0


def test_bad_qty_does_not_move_stock():
    try:
        with db.tx() as c:
            stock.confirm_photo(c, [{"name": "Nope Item", "qty": "no"}])
        raise AssertionError("bad qty was accepted")
    except stock.StockError:
        pass
    row = db.get_conn().execute(
        "SELECT id FROM skus WHERE name LIKE '%Nope%'"
    ).fetchone()
    assert row is None


def test_photo_route_adds_through_the_ledger():
    from app import accounts

    tok = accounts.signup(
        "9755500091", "2468", "Photo Shop", profile={"upi_id": "photo@upi"},
    )["token"]
    c = make_client(tok)
    first = c.post("/api/stock/photo", json={
        "kind": "bill",
        "lines": [{
            "name": "Anchor Switch",
            "qty": "4",
            "rate_paise": 4000,
            "hsn": "8536",
        }],
    })
    assert first.status_code == 200, first.text
    sku_id = first.json()["added"][0]["sku_id"]
    second = c.post("/api/stock/photo", json={
        "kind": "bill",
        "lines": [{"name": "Anchor Switch", "qty": "1", "rate_paise": 4000}],
    })
    assert second.status_code == 200, second.text
    detail = c.get(f"/api/stock/{sku_id}").json()
    assert detail["qty"] == 5
    assert any(
        m["reason"] == "ocr" and "rate_paise=4000" in (m["note"] or "")
        for m in detail["moves"]
    )
    bad = c.post("/api/stock/photo", json={
        "kind": "bill",
        "lines": [{"name": "Anchor Switch", "qty": "0"}],
    })
    assert bad.status_code == 422
    assert c.get(f"/api/stock/{sku_id}").json()["qty"] == 5


def test_ocr_read_says_when_the_local_reader_ran(monkeypatch):
    from app import accounts

    monkeypatch.setattr(
        ocr,
        "read_photo",
        lambda _b: (
            {
                "reader": "local",
                "kind": "bill",
                "raw_name": "Anchor Switch",
                "qty": 4,
                "hsn": "8536",
                "rate": 40,
                "ean": "",
                "serials": [],
                "lines": [{
                    "raw_name": "Anchor Switch",
                    "qty": 4,
                    "hsn": "8536",
                    "rate": 40,
                }],
            },
            "TAX INVOICE\nAnchor Switch 4",
            [],
        ),
    )
    tok = accounts.signup(
        "9755500092", "2468", "OCR Shop", profile={"upi_id": "ocr2@upi"},
    )["token"]
    res = make_client(tok).post(
        "/api/ocr/read", content=b"tiny-image", headers={"Content-Type": "image/jpeg"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["reader"] == "local"
    assert body["lines"][0]["rate_paise"] == 4000
    assert "rate" not in body
    assert [row["name"] for row in body["lines"]] == ["Anchor Switch"]
