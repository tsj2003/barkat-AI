"""The Bol counter. One shop, one page, port 8787."""
from __future__ import annotations

from contextlib import asynccontextmanager
import datetime
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app import db, daybook, extract, gold, gstreg, khata, kitab, shop, stamping
from app.extract import DraftError
from app.extractors import llm, stt
from app.kitab import KitabError
from app.migrations import run as migrate
from app.models import (
    CloseBody,
    DayCloseOut,
    DraftOut,
    DibiyaOut,
    EditBody,
    HearBody,
    KhataLedgerOut,
    KhataListOut,
    PartyCreateBody,
    ShopBody,
    SkuCreateBody,
    StampOut,
    TodayOut,
)

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
INVOICE_DIR = ROOT / "invoices"
INVOICE_DIR.mkdir(exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrate(db.get_conn())          # schema in code; seed on first boot
    yield


app = FastAPI(title="Bol", lifespan=lifespan, docs_url=None, redoc_url=None)

log = logging.getLogger("bol.counter")


@app.exception_handler(Exception)
async def on_blast(_request: Request, exc: Exception):
    """The pad never shows a stack trace. Traceback goes to the server log;
    the counter gets one honest line in Hinglish."""
    log.exception("pad blast: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "andar galti hui — dubara koshish karo (internal error)"},
    )


@app.get("/")
def counter() -> FileResponse:
    return FileResponse(WEB_DIR / "counter.html")


@app.post("/api/hear", response_model=DraftOut)
def hear(body: HearBody) -> DraftOut:
    return extract.hear(body.text, body.lang_hint)


@app.post("/api/drafts/{draft_id}/edit", response_model=DraftOut)
def edit(draft_id: int, body: EditBody) -> DraftOut:
    try:
        return extract.edit_draft(draft_id, body)
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.post("/api/drafts/{draft_id}/stamp", response_model=StampOut)
def stamp(draft_id: int) -> StampOut:
    try:
        return stamping.stamp(draft_id)
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.post("/api/drafts/{draft_id}/void")
def void(draft_id: int) -> dict:
    try:
        stamping.void(draft_id)
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    return {"ok": True}


@app.get("/api/parties")
def parties() -> list[dict]:
    return kitab.list_parties()


@app.post("/api/parties")
def parties_create(body: PartyCreateBody) -> dict:
    try:
        return kitab.create_party(body.name, body.place, body.gstin)
    except KitabError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.get("/api/skus")
def skus() -> list[dict]:
    return kitab.list_skus()


@app.post("/api/skus")
def skus_create(body: SkuCreateBody) -> dict:
    try:
        return kitab.create_sku(
            body.name, unit=body.unit, hsn=body.hsn, gst_rate=body.gst_rate,
            aliases=body.aliases, last_rate=body.last_rate,
        )
    except KitabError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.get("/api/today", response_model=TodayOut)
def today() -> TodayOut:
    return stamping.today()


@app.get("/api/bills", response_model=TodayOut)
def bills(date: str | None = None) -> TodayOut:
    return stamping.day_bills(date or datetime.date.today().isoformat())


@app.get("/api/dibiya", response_model=DibiyaOut)
def dibiya(date: str | None = None) -> DibiyaOut:
    return daybook.status(date)


@app.post("/api/dibiya/close", response_model=DayCloseOut)
def dibiya_close(body: CloseBody) -> DayCloseOut:
    return daybook.close(body.counted_rupees, body.note)


@app.get("/api/khata", response_model=KhataListOut)
def khata_list() -> KhataListOut:
    return khata.summary()


@app.get("/api/khata/{party_id}", response_model=KhataLedgerOut)
def khata_party(party_id: str) -> KhataLedgerOut:
    try:
        return khata.ledger(party_id)
    except KeyError:
        raise HTTPException(
            status_code=404, detail=f"khata nahi mila: {party_id}"
        ) from None


@app.get("/api/stt-mode")
def stt_mode() -> dict:
    return {"mode": stt.mode()}


@app.get("/api/ear")
def ear() -> dict:
    """Pad honesty line: what heard you, and how much gold we own."""
    return {
        "rules": True,
        "stt": stt.mode(),
        "extractor": llm.extractor_mode(),
        "gold_pairs": gold.count(),
    }


@app.get("/api/gold/export")
def gold_export() -> dict:
    """Write data/gold/gold.jsonl — local only, never uploaded anywhere."""
    path, rows = gold.export_jsonl()
    return {"path": str(path), "rows": rows}


@app.get("/api/gst-register")
def gst_register(month: str) -> dict:
    rows = gstreg.month_rows(month)
    return {"month": month, "rows": rows, "totals": gstreg.month_totals(rows)}


@app.get("/api/gst-register.csv")
def gst_register_csv(month: str) -> Response:
    return Response(
        content=gstreg.month_csv(month),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="gst-{month}.csv"'},
    )


@app.get("/api/shop")


@app.put("/api/shop")
def shop_put(body: ShopBody) -> dict:
    return shop.update(
        body.legal_name, city=body.city, gstin=body.gstin, phone=body.phone,
        state_code=body.state_code, invoice_prefix=body.invoice_prefix,
        fy_start_month=body.fy_start_month,
    )


@app.post("/api/transcribe")
async def transcribe(request: Request) -> dict:
    """Raw WAV bytes in, text out. Only live when the STT plug is on
    (sarvam key, or Bol-kaan weights). Optional; no multipart dependency."""
    if stt.mode() == "browser":
        raise HTTPException(
            status_code=400,
            detail="stt plug off — browser Web Speech is the default ear",
        )
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="khaali audio")
    try:
        return {"text": stt.transcribe(data)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"stt plug failed: {e}") from None


app.mount("/invoices", StaticFiles(directory=str(INVOICE_DIR)), name="invoices")
