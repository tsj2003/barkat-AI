"""Hallucination guard: jo raw_text me nahi wo serial NAHI. LLM plug
gap-fill kare to bhi — invented serial drop + sawaal, kabhi stock nahi."""
from __future__ import annotations

from app import extract, stock
from app.db import get_conn
from app.models import EditBody


def test_ocr_fields_cannot_inject_hsn_absent_from_receipt():
    """fields me koi number bhej diya, rec pe HSN likha nahi — drop."""
    from app import extract
    d = extract.stock_hear(
        "Haier LED TV\nS/N: SN-HAIER-TEST-001",
        {"raw_name": "Haier LED TV", "qty": 1, "hsn": "8528"},
        source="ocr")
    assert d.lines[0].sku.hsn == ""

    fields = {"raw_name": "Haier LED", "qty": 1,
              "serials": ["SN-HAIER-TEST-001", "SN-FAKE-999"]}
    text = "S/N: SN-HAIER-TEST-001"          # FAKE raw me nahi hai
    d = extract.stock_hear(text, fields, source="ocr")
    assert d.serials == ["SN-HAIER-TEST-001"]
    assert "SN-FAKE-999" not in d.serials


def test_edit_draft_owner_fingers_are_truth(tmp_path):
    """Owner apne haath se serial likhe to wo SACH hai — guard sirf
    model/OCR path par hai (wo alag test hai)."""
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"])
    d = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    e = extract.edit_draft(d.draft_id, EditBody(serials=["SN111", "SN222"]))
    assert [x.upper() for x in e.serials] == ["SN111", "SN222"]


def test_llm_gap_fill_cannot_inject_serial(monkeypatch):
    """Plug ON ho bhi to invented serial stock me nahi ghus sakta."""
    from app import kitab
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"])
    monkeypatch.setattr(extract.llm, "available", lambda: True)
    monkeypatch.setattr(
        extract.llm, "propose_sauda",
        lambda text, brief: ({"kind": "stock_in", "party_raw": "Haier LED",
                              "serials": ["SN-LLM-INVENTED-77"],
                              "lines": []}, 10, 10),)
    d = extract.stock_hear("Haier ki LED 2 piece stock me daalo",
                           {"raw_name": "Haier LED", "qty": 2}, source="paste")
    assert "SN-LLM-INVENTED-77" not in d.serials
    assert d.serials == []
    assert any("serial number do" in q for q in d.questions)
