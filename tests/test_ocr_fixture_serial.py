"""OCR golden path: test-khud PNG banata hai (PIL), RapidOCR padhta hai,
exact serial HAAN ke baad stock me aata hai. Yehi operational 100% hai."""
from __future__ import annotations

import io

import pytest

from conftest import make_client

pytest.importorskip("rapidocr_onnxruntime", reason="OCR plug optional hai")
pytest.importorskip("PIL", reason="fixture ke liye pillow")


def _fixture_png(text: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 420), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(
            "/System/Library/Fonts/Helvetica.ttc", 56)
    except OSError:
        font = ImageFont.load_default()
    draw.text((30, 40), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _shop_with_serial_sku():
    from app import accounts
    tok = accounts.signup("9755500011", "2468", "OCR Electronics",
                          trade="electronics",
                          profile={"upi_id": "ocr@upi"})["token"]
    # SKU usi kitab me jaye jis book par request chalega (API se)
    make_client(tok).post("/api/skus", json={
        "name": "Haier LED", "unit": "pcs", "track": "serial",
        "brand": "Haier", "aliases": ["led"]})
    return tok


def test_fixture_image_yields_exact_serial_after_haan():
    tok = _shop_with_serial_sku()
    c = make_client(tok)
    png = _fixture_png("Haier LED\nS/N: SN-HAIER-TEST-001")
    r = c.post("/api/ocr", content=png,
               headers={"Content-Type": "image/png"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kind"] == "stock_in"
    assert "SN-HAIER-TEST-001" in [s.upper() for s in d["serials"]], d

    # HAAN: serial exact wala stock me (shop book se, API ke raste)
    stamp = c.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert stamp.status_code == 200, stamp.text
    detail = c.get("/api/stock/haier-led").json()
    codes = [scode.upper() for scode in detail["serials_in"]]
    assert "SN-HAIER-TEST-001" in codes


def test_ocr_without_engine_is_honest_400(monkeypatch):
    from app import ocr as ocrmod
    monkeypatch.setattr(ocrmod, "_engine",
                        lambda: (_ for _ in ()).throw(
                            RuntimeError("ocr plug off — engine nahi hai")))
    tok = _shop_with_serial_sku()
    r = make_client(tok).post("/api/ocr", content=b"png",
                              headers={"Content-Type": "image/png"})
    assert r.status_code == 400
    assert "plug off" in r.json()["detail"]
    read = make_client(tok).post("/api/ocr/read", content=b"png",
                                 headers={"Content-Type": "image/png"})
    assert read.status_code == 400
    assert read.json()["detail"] == "ocr_unavailable"
    assert "engine nahi" not in read.text
    assert "andar galti" not in read.text
