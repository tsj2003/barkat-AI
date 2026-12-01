"""GSTR-1 paise, e-way threshold, no invented IRN/EWB, GSTR-2B match."""
from __future__ import annotations

import io
import json
import zipfile
from decimal import Decimal, ROUND_HALF_UP

import pytest
from fastapi import HTTPException

from app import db, extract, gst_returns, kitab, rbac, sarkar, stamping
from app.compliance import document, jobs
from app.compliance.errors import ProviderError
from app.db import get_conn


BUYER_GSTIN = "27AAPFU0939F1ZV"
SUPPLIER_GSTIN = "07AAACM1234R1Z1"
BANK = "998877665544"
IFSC = "HDFC0001999"
POISON = 123456789


def _paise(value) -> int:
    return int((Decimal(str(value)) * Decimal(100)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP))


def _rupees(paise: int) -> float:
    return float(f"{Decimal(int(paise)) / Decimal(100):.2f}")


def _month() -> str:
    import datetime
    return datetime.date.today().strftime("%Y-%m")


def _prepare(buyer_gstin: str = BUYER_GSTIN) -> None:
    kitab.create_party("Ramesh Hardware", gstin=buyer_gstin, place="Mumbai")
    kitab.create_sku("Bag", aliases=["bag"], hsn="4202", gst_rate=18)


def _stamp(text: str):
    _prepare()
    draft = extract.hear(text)
    return stamping.stamp(draft.draft_id)


def _bill(number: str):
    return get_conn().execute(
        "SELECT * FROM instruments WHERE number = ?", (number,)
    ).fetchone()


def _poison(number: str) -> None:
    row = _bill(number)
    lines = json.loads(row["lines_json"] or "[]")
    lines[0]["sku"]["stock_qty"] = 77
    lines[0]["khata_balance_paise"] = POISON
    lines[0]["profit_paise"] = 555
    with db.tx() as c:
        c.execute(
            "UPDATE instruments SET lines_json = ? WHERE number = ?",
            (json.dumps(lines), number),
        )
        c.execute(
            "UPDATE shop SET bank_account_no = ?, bank_ifsc = ? WHERE id = 1",
            (BANK, IFSC),
        )
    if row["party_id"]:
        kitab.set_opening(row["party_id"], 9999)


def _keys(obj, found: set[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            found.add(str(key).lower())
            _keys(value, found)
    elif isinstance(obj, list):
        for item in obj:
            _keys(item, found)


def _assert_books_stay_home(blob: str, parsed) -> None:
    keys: set[str] = set()
    _keys(parsed, keys)
    for banned in (
        "khata", "khata_balance", "khata_balance_paise", "stock_qty",
        "profit", "profit_paise", "bank_account", "bank_account_no",
        "bank_ifsc", "opening_paise", "balance_paise",
    ):
        assert banned not in keys
    assert str(POISON) not in blob
    assert BANK not in blob
    assert IFSC not in blob
    assert "999900" not in blob


def test_gstr1_totals_match_stamped_paise_and_skip_the_shop_book():
    stamped = _stamp("Ramesh Hardware ko 2 bag 500 pe cash")
    _poison(stamped.number)
    row = _bill(stamped.number)
    month = _month()
    data = gst_returns.summary(get_conn(), month)
    assert data["b2b"], data
    doc = data["b2b"][0]
    assert doc["number"] == stamped.number
    assert doc["taxable_paise"] == row["taxable_paise"]
    assert doc["cgst_paise"] == row["cgst_paise"]
    assert doc["sgst_paise"] == row["sgst_paise"]
    assert doc["igst_paise"] == row["igst_paise"]
    assert doc["grand_total_paise"] == row["grand_total_paise"]
    outward = data["gstr3b"]["outward_taxable_paise"]
    assert outward["taxable_paise"] == row["taxable_paise"]
    assert outward["grand_total_paise"] == row["grand_total_paise"]
    assert data["gstr3b"]["itc_is_gstr2b"] is False
    assert data["gstr2b"] == "import_only"
    assert data["privacy"] == "return_only"

    text = gst_returns.gstr1_json_text(get_conn(), month)
    portal = json.loads(text)
    inv = portal["b2b"][0]["inv"][0]
    assert inv["inum"] == stamped.number
    assert _paise(inv["val"]) == row["grand_total_paise"]
    assert sum(_paise(item["itm_det"]["txval"]) for item in inv["itms"]) == row["taxable_paise"]
    assert sum(_paise(item["itm_det"]["camt"]) for item in inv["itms"]) == row["cgst_paise"]
    assert sum(_paise(item["itm_det"]["samt"]) for item in inv["itms"]) == row["sgst_paise"]
    assert sum(_paise(item["itm_det"]["iamt"]) for item in inv["itms"]) == row["igst_paise"]
    _assert_books_stay_home(text, portal)

    three = json.loads(gst_returns.gstr3b_json_text(get_conn(), month))
    assert _paise(three["table_3_1_outward_taxable"]["txval"]) == row["taxable_paise"]
    assert "GSTR-2B" in three["note"]
    assert "itc_elg" not in three
    _assert_books_stay_home(json.dumps(three), three)

    pack = sarkar.einvoice_json(stamped.number)
    _assert_books_stay_home(json.dumps(pack), pack)

    sheet = gst_returns.gstr1_xlsx(get_conn(), month)
    xml = zipfile.ZipFile(io.BytesIO(sheet)).read("xl/worksheets/sheet1.xml").decode()
    assert stamped.number in xml
    assert BANK not in sheet.decode("latin1", errors="ignore")


def _tag_purchase(number: str, source_no: str) -> None:
    inst = get_conn().execute(
        "SELECT draft_id, party_id FROM instruments WHERE number = ?",
        (number,),
    ).fetchone()
    sauda = json.loads(get_conn().execute(
        "SELECT sauda_json FROM drafts WHERE id = ?", (inst["draft_id"],)
    ).fetchone()["sauda_json"])
    sauda["source_bill_no"] = source_no
    with db.tx() as c:
        c.execute(
            "UPDATE drafts SET sauda_json = ? WHERE id = ?",
            (json.dumps(sauda), inst["draft_id"]),
        )
        c.execute(
            "UPDATE parties SET gstin = ? WHERE id = ?",
            (SUPPLIER_GSTIN, inst["party_id"]),
        )


def test_gstr2b_import_matches_one_purchase_and_flags_a_mismatch():
    kitab.create_party("Mill Co", gstin=SUPPLIER_GSTIN, place="Delhi")
    kitab.create_sku("Bag", aliases=["bag"], hsn="4202", gst_rate=18)
    first = stamping.stamp(extract.hear("mill se 4 bag 100 pe udhaar").draft_id)
    second = stamping.stamp(extract.hear("mill se 6 bag 80 pe udhaar").draft_id)
    _tag_purchase(first.number, "MILL-1")
    _tag_purchase(second.number, "MILL-2")
    bill_a = _bill(first.number)
    bill_b = _bill(second.number)
    payload = {
        "data": {
            "docdata": {
                "b2b": [
                    {
                        "ctin": SUPPLIER_GSTIN,
                        "trdnm": "Mill Co",
                        "inv": [{
                            "inum": "MILL-1",
                            "dt": "19-11-2026",
                            "val": _rupees(bill_a["grand_total_paise"]),
                            "items": [{
                                "num": 1, "rt": 18,
                                "txval": _rupees(bill_a["taxable_paise"]),
                                "igst": _rupees(bill_a["igst_paise"]),
                                "cgst": _rupees(bill_a["cgst_paise"]),
                                "sgst": _rupees(bill_a["sgst_paise"]),
                                "cess": 0,
                            }],
                        }],
                    },
                    {
                        "ctin": SUPPLIER_GSTIN,
                        "trdnm": "Mill Co",
                        "inv": [{
                            "inum": "MILL-2",
                            "dt": "19-11-2026",
                            "val": _rupees(bill_b["grand_total_paise"]),
                            "items": [{
                                "num": 1, "rt": 18,
                                "txval": _rupees(bill_b["taxable_paise"] + 100),
                                "igst": _rupees(bill_b["igst_paise"]),
                                "cgst": _rupees(bill_b["cgst_paise"]),
                                "sgst": _rupees(bill_b["sgst_paise"]),
                                "cess": 0,
                            }],
                        }],
                    },
                ]
            }
        }
    }
    result = gst_returns.match_gstr2b(
        get_conn(), _month(), json.dumps(payload))
    assert result["generates_2b"] is False
    assert result["matched"] == 1
    assert result["mismatch"] == 1
    by_no = {row["invoice_no"]: row for row in result["rows"]}
    assert by_no["MILL-1"]["status"] == "matched"
    assert by_no["MILL-1"]["delta_taxable_paise"] == 0
    assert by_no["MILL-1"]["books_number"] == first.number
    assert by_no["MILL-2"]["status"] == "mismatch"
    assert by_no["MILL-2"]["delta_taxable_paise"] == 100
    assert "khata" not in json.dumps(result).lower()


def test_bill_under_50000_does_not_offer_eway(monkeypatch):
    stamped = _stamp("Ramesh Hardware ko 1 bag 500 pe cash")
    called: list = []

    def _fake(payload):
        called.append(payload)
        return {"ewbNo": "9999999999"}

    monkeypatch.setattr("app.compliance.jobs.provider.generate_ewb", _fake)
    assert _bill(stamped.number)["grand_total_paise"] < gst_returns.EWAY_THRESHOLD_PAISE
    view = document.view(stamped.number, moving_goods=True)
    assert view["eway"]["over_threshold"] is False
    assert view["eway"]["offer"] is False
    assert view["eway"]["show"] is False
    assert view["eway"]["status"] == "NOT_APPLICABLE"
    out = document.request_ewb(
        stamped.number, moving_goods=True, vehicle="DL01AB1234",
        distance_km=12, ship_to="Noida",
    )
    assert out["eway"]["offer"] is False
    assert out["eway"]["status"] != "GENERATED"
    assert called == []
    assert sarkar.of_number(stamped.number)["ewb_number"] == ""

    exact = _stamp("Ramesh Hardware ko 1 bag 50000 pe cash")
    assert _bill(exact.number)["grand_total_paise"] <= gst_returns.EWAY_THRESHOLD_PAISE
    assert document.view(exact.number, moving_goods=True)["eway"]["offer"] is False


def test_eway_and_einvoice_not_generated_without_provider_payload(monkeypatch):
    small = _stamp("Ramesh Hardware ko 1 bag 500 pe cash")
    einvoice = document.request_einvoice(small.number)
    assert einvoice["einvoice"]["status"] != "GENERATED"
    assert einvoice["einvoice"]["irn"] == ""
    assert einvoice["einvoice"]["signed_qr_present"] is False
    assert "client_secret" not in json.dumps(einvoice)
    with db.tx() as c:
        c.execute(
            "INSERT INTO compliance_jobs"
            " (job_type, number, status, idempotency_key)"
            " VALUES ('EINVOICE_GENERATE', ?, 'SUCCESS', ?)",
            (small.number, f"EINVOICE_GENERATE:{small.number}:empty"),
        )
    forced = document.view(small.number)
    assert forced["einvoice"]["status"] != "GENERATED"
    assert forced["einvoice"]["detail_code"] == "no_provider_payload"

    big = _stamp("Ramesh Hardware ko 1 bag 60000 pe cash")
    assert _bill(big.number)["grand_total_paise"] > gst_returns.EWAY_THRESHOLD_PAISE
    quiet = document.view(big.number)
    assert quiet["eway"]["show"] is True
    assert quiet["eway"]["offer"] is False
    out = document.request_ewb(
        big.number, moving_goods=True, vehicle="DL01AB1234",
        distance_km=18, ship_to="Noida",
    )
    assert out["eway"]["status"] != "GENERATED"
    assert out["eway"]["ewb_number"] == ""
    assert sarkar.of_number(big.number)["ewb_number"] == ""

    seen = {}

    def fake(payload):
        seen["payload"] = payload
        blob = json.dumps(payload).lower()
        assert "khata" not in blob
        assert "bank_account" not in blob
        assert "stock_qty" not in blob
        return {"ewbNo": "361008888888", "ewbDt": "19/11/2026"}

    monkeypatch.setattr("app.compliance.jobs.provider.generate_ewb", fake)
    done = document.request_ewb(
        big.number, moving_goods=True, vehicle="DL01AB1234",
        transporter="", distance_km=18, ship_to="Noida",
    )
    assert done["eway"]["status"] == "GENERATED"
    assert done["eway"]["ewb_number"] == "361008888888"
    assert seen["payload"]["vehicleNo"] == "DL01AB1234"
    assert seen["payload"]["_grand_paise"] > gst_returns.EWAY_THRESHOLD_PAISE


def test_timeout_stays_unknown_and_does_not_generate_again(monkeypatch):
    stamped = _stamp("Ramesh Hardware ko 1 bag 500 pe cash")
    gens = {"n": 0}

    def gen(_payload):
        gens["n"] += 1
        raise ProviderError("IRP_TIMEOUT", "IRP timeout", transient=True)

    def look(*_args, **_kwargs):
        raise ProviderError("IRP_TIMEOUT", "IRP timeout", transient=True)

    monkeypatch.setattr(jobs.provider, "generate_irn", gen)
    monkeypatch.setattr(jobs.provider, "get_by_document", look)
    first = jobs.enqueue("EINVOICE_GENERATE", stamped.number)
    assert first["status"] == "UNKNOWN"
    assert gens["n"] == 1
    second = jobs.enqueue("EINVOICE_GENERATE", stamped.number)
    assert second["status"] == "UNKNOWN"
    assert gens["n"] == 1
    status = document.view(stamped.number)["einvoice"]
    assert status["status"] == "UNKNOWN"
    assert status["status"] != "GENERATED"
    assert sarkar.of_number(stamped.number)["irn"] == ""


def test_eway_timeout_does_not_generate_again(monkeypatch):
    stamped = _stamp("Ramesh Hardware ko 1 bag 60000 pe cash")
    assert _bill(stamped.number)["grand_total_paise"] > gst_returns.EWAY_THRESHOLD_PAISE
    gens = {"n": 0}

    def gen(_payload):
        gens["n"] += 1
        raise ProviderError("IRP_TIMEOUT", "IRP timeout", transient=True)

    monkeypatch.setattr(jobs.provider, "generate_ewb", gen)
    first = document.request_ewb(
        stamped.number, moving_goods=True, vehicle="DL01AB1234",
        distance_km=10, ship_to="Noida",
    )
    assert first["eway"]["status"] == "UNKNOWN"
    assert gens["n"] == 1
    second = document.request_ewb(
        stamped.number, moving_goods=True, vehicle="DL01AB1234",
        distance_km=10, ship_to="Noida",
    )
    assert second["eway"]["status"] == "UNKNOWN"
    assert second["eway"]["ewb_number"] == ""
    assert gens["n"] == 1
    assert sarkar.of_number(stamped.number)["ewb_number"] == ""


def test_signed_qr_only_after_provider_persist():
    stamped = _stamp("Ramesh Hardware ko 1 bag 500 pe cash")
    with pytest.raises(sarkar.SarkarError):
        sarkar.official_qr_png(stamped.number)
    sarkar.import_irn(stamped.number, "C" * 64, signed_qr="user-typed-qr-string")
    imported = document.view(stamped.number)
    assert imported["einvoice"]["status"] != "GENERATED"
    assert imported["einvoice"]["signed_qr_present"] is False
    with pytest.raises(sarkar.SarkarError):
        sarkar.official_qr_png(stamped.number)
    payload = "irp-signed-qr-payload-ok"
    sarkar.persist_official(
        stamped.number, "D" * 64, "ACK1", "19/11/2026", signed_qr=payload)
    view = document.view(stamped.number)
    assert view["einvoice"]["status"] == "GENERATED"
    assert view["einvoice"]["signed_qr_present"] is True
    assert view["einvoice"]["irn"].startswith("D")
    assert view["einvoice"]["qr_url"].endswith("/qr.png")
    png = sarkar.official_qr_png(stamped.number)
    assert png.startswith(b"\x89PNG")


def test_gst_return_routes_follow_role():
    rbac.gate_path("POST", "/api/gst/returns/gstr2b", "OWNER")
    with pytest.raises(HTTPException):
        rbac.gate_path("POST", "/api/gst/returns/gstr2b", "SALES")
