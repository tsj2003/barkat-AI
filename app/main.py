"""The Bol counter. One shop, one page, port 8787."""
from __future__ import annotations

from contextlib import asynccontextmanager
import datetime
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import accounts, attention, audit, books, ca_export, db, daybook, extract, gold, gstreg, khata, kitab, labels, munim_help, ocr, payments, plans, quotations, rbac, registrations, reports, sarkar, shop, shop_modules, slip, stamping, stock, sync as syncmod
from app import auth_routes, brand as brand_mod, identity, share_page
from app import gst_returns
from app.compliance import document as cdocument
from app.compliance import jobs as cjobs, onboarding, vault as cvault
from app.extract import DraftError
from app.extractors import llm, stt
from app.kitab import KitabError
from app.migrations import run as migrate
from app.models import (
    AdmitItemBody,
    AdmitItemOut,
    BillDetailOut,
    BillsHistoryOut,
    CloseBody,
    DayCloseOut,
    DraftOut,
    DibiyaOut,
    EditBody,
    HearBody,
    KhataLedgerOut,
    KhataListOut,
    LoginBody,
    MonthPulseOut,
    PartyCreateBody,
    ReviseBody,
    ShopBody,
    SignupBody,
    SkuCreateBody,
    SlipOut,
    StampOut,
    StockAdjustBody,
    PhotoConfirmBody,
    GodownCreateBody,
    GodownRenameBody,
    StockTransferBody,
    TodayOut,
    WhatsappHisaabOut,
)
from app.settings import settings

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
WEBAPP_DIST = ROOT / "webapp" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Listen before schema work. A migrate that talks to Postgres can take
    # longer than App Service's startup probe, and the site then never opens.
    import threading

    def _boot() -> None:
        try:
            migrate(db.get_conn())
        except Exception:
            logging.getLogger("bol").exception("startup migrate failed")

    threading.Thread(target=_boot, name="bol-migrate", daemon=True).start()
    yield


app = FastAPI(title="Bol", lifespan=lifespan, docs_url=None, redoc_url=None)

_DEV_CORS_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:5180",
    "http://localhost:5180",
    "http://127.0.0.1:8787",
    "http://localhost:8787",
)


def _cors_origin_list() -> list[str]:
    configured = [
        o.strip()
        for o in (settings.cors_allow_origins or "").split(",")
        if o.strip()
    ]
    if configured:
        return configured
    if (settings.app_env or "").lower() == "development":
        return list(_DEV_CORS_ORIGINS)
    return []


class HashedAssets(StaticFiles):
    """Vite filenames include a content hash, so the browser can keep them."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


_cors_origins = _cors_origin_list()
app.add_middleware(GZipMiddleware, minimum_size=800)
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )
app.include_router(auth_routes.router)
if (WEBAPP_DIST / "assets").is_dir():
    app.mount("/assets", HashedAssets(directory=WEBAPP_DIST / "assets"), name="webapp_assets")

log = logging.getLogger("bol.counter")


@app.exception_handler(Exception)
async def on_blast(_request: Request, exc: Exception):
    """The pad never shows a stack trace. Traceback goes to the server log;
    the counter gets one honest line in Hinglish.

    HTTPException (409 duplicate godown, 404, validation) must keep its
    status and its own detail. A duplicate name is not an internal error.
    """
    if isinstance(exc, HTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(status_code=exc.status_code, content={"detail": detail})
    log.exception("pad blast: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": _public_fault(exc)},
    )


def _public_fault(exc: Exception) -> str:
    """A real failure names itself. No stack, no SQL, no secrets."""
    line = ""
    text = str(exc).strip()
    if text:
        line = text.splitlines()[0].strip()[:120]
    low = line.lower()
    leak = (
        "select ", "insert ", "update ", "delete ", "traceback",
        "password", "secret", "token", "bearer",
    )
    if line and not any(bit in low for bit in leak):
        return f"andar galti hui — {line}"
    return f"andar galti hui — dubara koshish karo ({type(exc).__name__})"


# ------------------------------------------------------------------ gate
# Legacy: Bearer phone+PIN → shop slug → book.
# Greenfield: HttpOnly session cookie → user → active business → book.

PUBLIC_PATHS = {
    "/", "/in",
    "/api/ping", "/api/signup", "/api/login", "/api/logout",
    "/health", "/ready", "/metrics",
    "/manifest.webmanifest", "/icon.svg", "/favicon.svg",
    "/login-bg.png", "/login-bg.jpg",
    "/api/brand",
    "/api/stt-mode",
    "/api/plans",
    "/api/auth/otp/request", "/api/auth/otp/verify", "/api/auth/google",
    "/api/auth/google/start", "/api/auth/google/callback",
    "/api/auth/providers",
    "/api/auth/email/request", "/api/auth/email/verify",
    "/api/auth/firebase",
    "/api/auth/logout",
    "/api/payments/webhook",
    "/legacy",
}


def _spa_shell_request(request: Request) -> bool:
    """Browser HTML shell routes — auth is enforced inside the React app."""
    if request.method != "GET":
        return False
    path = request.url.path
    if path.startswith("/api") or path.startswith("/invoices"):
        return False
    if path.startswith("/assets/") or path == "/legacy":
        return False
    if path in ("/health", "/ready", "/metrics"):
        return False
    return (WEBAPP_DIST / "index.html").exists()


@app.middleware("http")
async def doorkeeper(request: Request, call_next):
    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith("/assets/") or path.startswith("/legacy"):
        return await call_next(request)
    if _spa_shell_request(request):
        return await call_next(request)

    # Greenfield session: HttpOnly cookie, or Authorization Bearer (JWT / opaque)
    cookie = request.cookies.get(settings.session_cookie_name)
    authorization = request.headers.get("authorization")
    try:
        sess = identity.resolve_session(cookie, authorization)
    except Exception:  # noqa: BLE001 — a dead database must not freeze the page
        sess = None
    if sess is not None:
        raw = cookie or (
            authorization[7:].strip()
            if authorization and authorization.lower().startswith("bearer ")
            else None
        )
        book = identity.active_book_path(raw) if raw else None
        if book is None and sess.active_business_id:
            book = identity.active_book_path_for_session(sess)
        request.state.user_id = sess.user_id
        request.state.session_id = sess.id
        request.state.phone = ""
        request.state.shop_slug = ""
        request.state.role = "OWNER"
        if sess.active_business_id:
            request.state.business_id = sess.active_business_id
            try:
                me = identity._me_payload(sess.user_id, sess)
                active = next(
                    (b for b in me["businesses"] if b["id"] == sess.active_business_id),
                    None,
                )
                if active:
                    request.state.shop_slug = active["slug"]
                    request.state.role = active.get("role") or "OWNER"
            except identity.IdentityError:
                pass
        if book:
            tok = db.set_book(book)
            try:
                return await call_next(request)
            finally:
                db.reset_book(tok)
        return await call_next(request)

    # Legacy Bearer token (phone+PIN HMAC)
    auth = authorization or ""
    token = (auth[7:].strip() if auth.lower().startswith("bearer ")
             else request.query_params.get("token", ""))
    claims = accounts.verify(token)
    if claims is None:
        return JSONResponse(status_code=401, content={"detail": "pehle login karo"})
    request.state.phone = claims["sub"]
    request.state.shop_slug = claims["shop"]
    request.state.role = claims.get("role") or accounts.role_of(
        claims["sub"], claims["shop"])
    try:
        rbac.gate_path(request.method, path, request.state.role)
    except HTTPException as e:
        return JSONResponse(status_code=e.status_code, content={"detail": e.detail})
    book = accounts.book_path(claims["shop"])
    tok = db.set_book(book)
    try:
        return await call_next(request)
    finally:
        db.reset_book(tok)


@app.get("/")
def counter() -> FileResponse:
    # Prefer greenfield webapp when built; else legacy pad
    index = WEBAPP_DIST / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-store"})
    return FileResponse(
        WEB_DIR / "counter.html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/in")
@app.get("/in/")
def linkedin_share() -> Response:
    """Hindi-first share URL for LinkedIn / WhatsApp. Injects OG tags for crawlers."""
    index = WEBAPP_DIST / "index.html"
    if index.exists():
        body = share_page.inject_share_meta(index.read_text(encoding="utf-8"))
        return HTMLResponse(body, headers={"Cache-Control": "no-store"})
    return HTMLResponse(
        (
            "<!doctype html><html lang='hi'><head>"
            f"<title>{share_page.OG_TITLE}</title>"
            f"<meta name='description' content='{share_page.OG_DESC}'/>"
            f"<link rel='canonical' href='{share_page.CANONICAL}'/>"
            "</head><body><p>बरकत</p></body></html>"
        ),
        headers={"Cache-Control": "no-store"},
    )


@app.get("/login-bg.jpg")
@app.get("/login-bg.png")
def login_background_image() -> FileResponse:
    """Desktop login photo. The old .png URL serves the same small JPEG."""
    for candidate in (
        WEBAPP_DIST / "login-bg.jpg",
        ROOT / "webapp" / "public" / "login-bg.jpg",
    ):
        if candidate.exists():
            return FileResponse(
                candidate,
                media_type="image/jpeg",
                headers={"Cache-Control": "public, max-age=86400"},
            )
    raise HTTPException(status_code=404, detail="login image nahi mili")


@app.get("/legacy")
def legacy_counter() -> FileResponse:
    return FileResponse(
        WEB_DIR / "counter.html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/ping")
def ping() -> dict:
    """Public heartbeat for deploy checks. Reveals nothing sensitive."""
    return {"ok": True, "app": brand_mod.brand.short_name}


@app.get("/health")
def health_live() -> dict:
    return {"ok": True, "app": "bol"}


@app.get("/ready")
def health_ready() -> dict:
    accounts._conn_or_open().execute("SELECT 1").fetchone()
    return {"ok": True}


@app.get("/metrics")
def metrics() -> dict:
    """No secrets. Shop-level job counts only after login; public = process-wide none."""
    return {"app": "bol", "ok": True}


@app.post("/api/logout")
def logout() -> dict:
    return {"ok": True}


@app.post("/api/signup")
def signup(body: SignupBody) -> dict:
    try:
        return accounts.signup(body.phone, body.pin, body.shop_name,
                               body.owner_name, body.trade,
                               profile={
                                   "trade_name": body.trade_name,
                                   "address1": body.address1,
                                   "address2": body.address2,
                                   "city": body.city,
                                   "pincode": body.pincode,
                                   "state_code": body.state_code,
                                   "email": body.email,
                                   "gstin": body.gstin,
                                   "pan": body.pan,
                                   "upi_id": body.upi_id,
                                   "has_upi_qr": body.has_upi_qr,
                                   "invoice_prefix": body.invoice_prefix,
                                   "tax_inclusive": body.tax_inclusive,
                                   "default_gst": body.default_gst,
                               })
    except accounts.AuthError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.post("/api/login")
def login(body: LoginBody) -> dict:
    try:
        return accounts.login(body.phone, body.pin)
    except accounts.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None


@app.get("/api/me")
def me(request: Request) -> dict:
    row = shop.current()
    slug = getattr(request.state, "shop_slug", "")
    stamped = 0
    try:
        stamped = int(
            db.get_conn().execute(
                "SELECT COUNT(*) FROM instruments"
            ).fetchone()[0]
        )
    except Exception:  # noqa: BLE001
        stamped = 0
    return {
        "phone": getattr(request.state, "phone", ""),
        "role": getattr(request.state, "role", "VIEWER"),
        "plan": plans.of_slug(slug) if slug else {},
        "shop": dict(row) if row else None,
        "ads_enabled": bool(settings.ads_enabled),
        "has_stamped": stamped > 0,
    }


@app.get("/manifest.webmanifest")
def manifest() -> dict:
    """Add-to-home-screen: Barkat opens like an app on the dukaan's phone."""
    b = brand_mod.brand
    return {
        "name": f"{b.name} {b.name_hindi}",
        "short_name": b.short_name,
        "description": b.tagline_english,
        "start_url": "/",
        "display": "standalone",
        "background_color": "#F6F0DF",
        "theme_color": "#F6F0DF",
        "lang": "hi",
        "icons": [
            {
                "src": "/favicon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
            {
                "src": "/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "maskable",
            },
        ],
    }


def _brand_icon_file() -> Path:
    for candidate in (
        WEBAPP_DIST / "favicon.svg",
        ROOT / "webapp" / "public" / "favicon.svg",
    ):
        if candidate.exists():
            return candidate
    raise HTTPException(status_code=404, detail="icon nahi mili")


@app.get("/icon.svg")
@app.get("/favicon.svg")
def brand_icon() -> FileResponse:
    return FileResponse(
        _brand_icon_file(),
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.post("/api/hear", response_model=DraftOut)
def hear(body: HearBody) -> DraftOut:
    return extract.hear(body.text, body.lang_hint)


@app.post("/api/drafts/{draft_id}/append", response_model=DraftOut)
def append_draft(draft_id: int, body: HearBody) -> DraftOut:
    """Second speak on the open bill. Same draft, same party, no stamp."""
    try:
        return extract.append_heard(draft_id, body.text, body.lang_hint)
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.post("/api/drafts/{draft_id}/edit", response_model=DraftOut)
def edit(draft_id: int, body: EditBody) -> DraftOut:
    try:
        return extract.edit_draft(draft_id, body)
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.post("/api/drafts/{draft_id}/admit-item", response_model=AdmitItemOut)
def admit_item(draft_id: int, body: AdmitItemBody, request: Request) -> AdmitItemOut:
    """Spoken item was missing. This confirm writes the stock row, not the bill."""
    try:
        out = extract.admit_missing_item(draft_id, body)
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    try:
        audit.record(
            getattr(request.state, "phone", "")
            or str(getattr(request.state, "user_id", "") or ""),
            "inventory.adjust", "sku", out.sku_id,
            meta={"qty": out.stock_qty, "bill_pending": out.bill_pending,
                  "via": "voice"},
        )
    except Exception:  # noqa: BLE001
        pass
    return out


@app.post("/api/drafts/{draft_id}/stamp", response_model=StampOut)
def stamp(request: Request, draft_id: int) -> StampOut:
    try:
        out = stamping.stamp(
            draft_id,
            actor=str(getattr(request.state, "user_id", "")
                      or getattr(request.state, "phone", "") or ""),
        )
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    try:
        from app.cache_redis import invalidate_dashboard
        invalidate_dashboard(getattr(request.state, "business_id", None))
    except Exception:  # noqa: BLE001
        pass
    try:
        audit.record(getattr(request.state, "phone", ""), "invoice.finalize",
                     "instrument", out.number)
    except Exception:  # noqa: BLE001
        pass
    return out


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
        return kitab.create_party(body.name, body.place, body.gstin,
                                  opening=body.opening,
                                  phone=body.phone,
                                  salutation=body.salutation)
    except KitabError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.get("/api/skus")
def skus() -> list[dict]:
    return kitab.list_skus()


@app.get("/api/catalog/suggest")
def catalog_suggest(q: str = "", sku_id: str = "", limit: int = 8) -> dict:
    """Pad typeahead: saaman + brand rack + in-stock serial. GET = koi write nahi."""
    return kitab.suggest_catalog(q, sku_id=sku_id, limit=limit)


@app.get("/api/catalog/rack")
def catalog_rack(q: str = "", limit: int = 12) -> dict:
    """Shop brand shelf — empty q = saari brands; q = stem/category filter."""
    from app import rack as rack_mod
    conn = db.get_conn()
    limit = max(1, min(int(limit or 12), 40))
    q = (q or "").strip()
    if not q:
        idx = rack_mod.shop_brand_index(conn)
        brands = sorted(
            [{"name": s["name"], "key": s["key"], "count": s["count"],
              "samples": s["samples"], "why": "shop", "score": 50}
             for s in idx.values()],
            key=lambda x: (-x["count"], x["name"].lower()),
        )[:limit]
        return {"brands": brands, "rack": {
            "kind": "shop", "token": "", "brands": brands,
            "sku_count": sum(b["count"] for b in brands),
        }}
    out = kitab.suggest_catalog(q, limit=limit)
    return {"brands": out.get("brands") or [], "rack": out.get("rack"),
            "items": out.get("items") or []}


@app.get("/api/rag/search")
def rag_search(q: str = "", limit: int = 8) -> dict:
    """RAG retrieve — THIS shop's FTS chunks. No balances / secrets."""
    from app import rag as rag_mod
    return rag_mod.retrieve(q, limit=limit)


@app.post("/api/rag/reindex")
def rag_reindex() -> dict:
    """Rebuild FTS from live Kitab / parties / gold / FAQ."""
    from app import rag as rag_mod
    return rag_mod.reindex()


@app.get("/api/godowns")
def godowns_list() -> list[dict]:
    return stock.list_godowns(db.get_conn())


@app.post("/api/godowns")
def godowns_create(body: GodownCreateBody, request: Request) -> dict:
    try:
        with db.tx() as c:
            out = stock.create_godown(c, body.name)
    except stock.StockError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    audit.record(
        getattr(request.state, "phone", "")
        or str(getattr(request.state, "user_id", "") or ""),
        "godown.create", "godown", out["id"],
        meta={"name": out["name"]},
    )
    return out


@app.delete("/api/godowns/{godown_id}")
def godowns_delete(godown_id: str, request: Request) -> dict:
    try:
        with db.tx() as c:
            out = stock.delete_godown(c, godown_id)
    except stock.StockError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    audit.record(
        getattr(request.state, "phone", "")
        or str(getattr(request.state, "user_id", "") or ""),
        "godown.delete", "godown", out["id"],
        meta={"name": out["name"]},
    )
    return {"ok": True, **out}


@app.patch("/api/godowns/{godown_id}")
def godowns_rename(godown_id: str, body: GodownRenameBody, request: Request) -> dict:
    """Rename a room. Stock moves stay on the godown id."""
    try:
        with db.tx() as c:
            out = stock.rename_godown(c, godown_id, body.name)
    except stock.StockError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    audit.record(
        getattr(request.state, "phone", "")
        or str(getattr(request.state, "user_id", "") or ""),
        "godown.rename", "godown", out["id"],
        meta={"name": out["name"]},
    )
    return out


@app.get("/api/stock")
def stock_list() -> list[dict]:
    """Stock room: har SKU ka card (qty, track, brand, lots/serials ginti)."""
    return stock.stock_cards(db.get_conn())


@app.get("/api/stock/alerts")
def stock_alerts() -> dict:
    return {"low_stock": books.low_stock()}


@app.get("/api/stock/expiring")
def stock_expiring(days: int = 60) -> dict:
    """Batch lots with ISO expiry in the window. Tenant book from auth."""
    return {"days": days, "lots": stock.expiring_lots(db.get_conn(), days=days)}


@app.get("/api/stock/lookup")
def stock_lookup(code: str = "") -> dict:
    """Barcode / SKU id. OCR/camera digits are untrusted until Kitab matches."""
    try:
        return stock.lookup_code(db.get_conn(), code)
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"barcode nahi mila: {code}") from None


@app.post("/api/stock/adjust")
def stock_adjust(body: StockAdjustBody, request: Request) -> dict:
    """Ginnti → append-only adjust move. HAAN is this POST, not a qty UPDATE."""
    try:
        with db.tx() as c:
            out = stock.count_to(
                c, body.sku_id, body.counted_qty,
                note=body.note, batch_code=body.batch_code,
                serials=body.serials, godown_id=body.godown_id or None,
            )
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"sku nahi mila: {body.sku_id}") from None
    except stock.StockError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    from app.cache_redis import invalidate_dashboard
    invalidate_dashboard(getattr(request.state, "business_id", None))
    audit.record(
        getattr(request.state, "phone", "")
        or str(getattr(request.state, "user_id", "") or ""),
        "stock.adjust", "sku", body.sku_id,
        meta={"counted": body.counted_qty, "note": (body.note or "")[:80]},
    )
    return out


def _photo_matches(lines: list[dict]) -> list[dict]:
    conn = db.get_conn()
    out = []
    for ln in lines:
        hit = stock.match_photo_line(
            conn, ln.get("name") or "", ln.get("barcode") or "",
        )
        out.append({**ln, **hit})
    return out


@app.post("/api/stock/photo")
def stock_photo_confirm(body: PhotoConfirmBody, request: Request) -> dict:
    """HAAN on a photo draft. Adds quantity; it does not replace the count."""
    try:
        with db.tx() as c:
            added = stock.confirm_photo(
                c,
                [ln.model_dump() for ln in body.lines],
                kind=body.kind,
            )
    except stock.StockError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except KitabError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except KeyError as e:
        raise HTTPException(status_code=404, detail=f"sku nahi mila: {e}") from None
    from app.cache_redis import invalidate_dashboard
    invalidate_dashboard(getattr(request.state, "business_id", None))
    audit.record(
        getattr(request.state, "phone", "")
        or str(getattr(request.state, "user_id", "") or ""),
        "stock.photo", "stock", "photo",
        meta={
            "kind": body.kind if body.kind in ("bill", "product") else "product",
            "lines": [
                {
                    "sku_id": row["sku_id"],
                    "qty": row["qty"],
                    "rate_paise": row["rate_paise"],
                    "created": row["created"],
                }
                for row in added
            ],
        },
    )
    return {"added": added}


@app.post("/api/stock/transfer")
def stock_transfer(body: StockTransferBody, request: Request) -> dict:
    """HAAN: maal ek godown se doosre me. Shop qty same, bins move."""
    try:
        with db.tx() as c:
            out = stock.transfer(
                c, body.sku_id, body.qty,
                from_godown_id=body.from_godown_id,
                to_godown_id=body.to_godown_id,
                note=body.note, batch_code=body.batch_code,
                serials=body.serials,
            )
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"sku nahi mila: {body.sku_id}") from None
    except stock.StockError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    from app.cache_redis import invalidate_dashboard
    invalidate_dashboard(getattr(request.state, "business_id", None))
    audit.record(
        getattr(request.state, "phone", "")
        or str(getattr(request.state, "user_id", "") or ""),
        "stock.transfer", "sku", body.sku_id,
        meta={
            "qty": body.qty,
            "from": body.from_godown_id,
            "to": body.to_godown_id,
            "note": (body.note or "")[:80],
        },
    )
    return out


@app.get("/api/stock/{sku_id}")
def stock_detail(sku_id: str) -> dict:
    try:
        return stock.sku_stock(db.get_conn(), sku_id)
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"sku nahi mila: {sku_id}") from None


class StockParseBody(BaseModel):
    text: str = Field(min_length=1)


@app.post("/api/stock/parse")
def stock_parse(body: StockParseBody) -> DraftOut:
    """Paste path: WhatsApp-copied text → deterministic fields → draft."""
    fields = ocr.paste_extract(body.text)
    return extract.stock_hear(body.text, fields, source="paste")


async def _read_image_bytes(request: Request) -> bytes:
    """Raw body OR multipart file=/image= when python-multipart is installed."""
    ctype = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in ctype:
        try:
            form = await request.form()
        except Exception:
            return await request.body()
        for key in ("file", "image", "photo", "upload"):
            part = form.get(key)
            if part is None:
                continue
            if hasattr(part, "read"):
                data = await part.read()
                if data:
                    return data
            elif isinstance(part, (bytes, bytearray)):
                return bytes(part)
        return b""
    return await request.body()


@app.post("/api/ocr")
async def ocr_image(request: Request) -> DraftOut:
    """Phone camera/gallery → image bytes → RapidOCR (offline) → wahi
    paste pipeline. Engine na ho to imaandaari 400 — paste karo."""
    data = await _read_image_bytes(request)
    if not data:
        raise HTTPException(status_code=400, detail="khaali image")
    try:
        fields, raw, _uncertain = ocr.read_photo(data)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    except Exception as e:  # noqa: BLE001 — OCR kabhi pad ko nahi girata
        raise HTTPException(status_code=422,
                            detail=f"ocr padh nahi paya: {e}") from None
    return extract.stock_hear(raw, fields, source="ocr")


@app.post("/api/ocr/read")
async def ocr_read(request: Request) -> dict:
    """Photo se fields nikaalo — draft nahi. Pad par HSN optional chipkane ke liye.
    RapidOCR (offline); engine na ho to 400. LLM HSN ghadta nahi."""
    data = await _read_image_bytes(request)
    if not data:
        raise HTTPException(
            status_code=400,
            detail="Image nahi mili — JPEG/PNG photo dobara bhejo",
        )
    try:
        fields, raw, uncertain = ocr.read_photo(data)
    except RuntimeError as e:
        detail = str(e)
        if "plug off" in detail or "engine nahi" in detail:
            detail = "ocr_unavailable"
        raise HTTPException(status_code=400, detail=detail) from None
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=422, detail="ocr_unread") from None
    draft = ocr.present_photo(fields, raw, uncertain)
    if not draft["lines"]:
        code = "".join(
            ch for ch in str(fields.get("ean") or fields.get("barcode") or "")
            if ch.isdigit()
        )
        if len(code) in (8, 12, 13):
            try:
                card = stock.lookup_code(db.get_conn(), code)
            except KeyError:
                card = None
            if card:
                draft["lines"] = [{
                    "name": card["name"],
                    "qty": "",
                    "rate_paise": None,
                    "hsn": card.get("hsn") or "",
                    "barcode": code,
                    "unit": card.get("unit") or "pcs",
                    "serials": [],
                    "batch_code": "",
                    "uncertain": ["qty"],
                    "match_id": card["id"],
                    "match_name": card["name"],
                    "ambiguous": False,
                }]
                draft["kind"] = "product"
    if not draft["lines"]:
        raise HTTPException(status_code=422, detail="ocr_empty")
    draft["lines"] = _photo_matches(draft["lines"])
    first = draft["lines"][0]
    qty_text = str(first.get("qty") or "")
    try:
        from decimal import Decimal, InvalidOperation
        qty_out = float(Decimal(qty_text)) if qty_text else 0.0
    except (InvalidOperation, ValueError):
        qty_out = 0.0
    return {
        "raw": raw,
        "reader": draft["reader"],
        "kind": draft["kind"],
        "lines": draft["lines"],
        "hsn": first.get("hsn") or "",
        "raw_name": first.get("name") or "",
        "qty": qty_out,
        "rate_paise": first.get("rate_paise"),
        "brand": fields.get("brand") or "",
        "model": fields.get("model") or "",
        "ean": first.get("barcode") or "",
        "barcode": first.get("barcode") or "",
        "batch_code": first.get("batch_code") or "",
        "expiry": fields.get("expiry") or "",
        "serials": list(first.get("serials") or []),
        "serial": (first.get("serials") or [""])[0] if first.get("serials") else "",
        "uncertain": first.get("uncertain") or [],
    }


@app.get("/api/hsn")
def hsn_options(q: str = "", limit: int | None = None) -> dict:
    """GST Portal-style HSN search over the local GSTN directory + rate table.

    Empty q → full facilitation list. `q` searches code or description.
    Never scrapes GSTN/IRP. Refresh with `python -m app.hsn_gst import FILE.csv`.
    """
    from app import hsn_gst
    cap = 12 if (q or "").strip() else 0
    if limit is not None:
        cap = limit
    return hsn_gst.search(q, limit=cap)


@app.post("/api/skus")
def skus_create(body: SkuCreateBody) -> dict:
    """New product. Opening qty, when given, is one ledger move — not a silent write."""
    try:
        qty = stock.parse_qty(body.qty) if body.qty is not None else None
        cost_paise = None
        if body.cost_rate is not None:
            if body.cost_rate < 0:
                raise HTTPException(status_code=422, detail="cost negative nahi")
            from app import gst
            cost_paise = gst.to_paise(body.cost_rate)
        with db.tx() as c:
            out = kitab.create_sku(
                body.name, unit=body.unit, hsn=body.hsn, gst_rate=body.gst_rate,
                aliases=body.aliases, last_rate=body.last_rate,
                brand=body.brand, model=body.model, track=body.track,
                schedule=body.schedule, thickness_mm=body.thickness_mm,
                length_ft=body.length_ft, width_ft=body.width_ft,
                barcode=body.barcode, reorder_qty=body.reorder_qty,
                conn=c,
            )
            if qty is not None:
                stock.move(
                    c, out["id"], qty, "opening", note="naya stock",
                    unit_cost_paise=cost_paise,
                )
                out = {**out, "qty": stock.qty_of(c, out["id"])}
        return out
    except KitabError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except stock.StockError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@app.get("/api/today", response_model=TodayOut)
def today() -> TodayOut:
    return stamping.today()


@app.get("/api/bills", response_model=TodayOut)
def bills(date: str | None = None) -> TodayOut:
    return stamping.day_bills(date or datetime.date.today().isoformat())


@app.get("/api/bills/history", response_model=BillsHistoryOut)
def bills_history(q: str = "", limit: int = 50, offset: int = 0) -> BillsHistoryOut:
    return stamping.history_bills(q, limit=limit, offset=offset)


@app.get("/api/bills/{instrument_id}/slip.json", response_model=SlipOut)
def bill_slip_json(instrument_id: int) -> SlipOut:
    try:
        return slip.view(instrument_id)
    except DraftError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@app.get("/api/bills/{instrument_id}/slip")
def bill_slip_bytes(instrument_id: int) -> Response:
    try:
        payload = slip.encode(slip.view(instrument_id))
    except DraftError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    return Response(content=payload, media_type="application/octet-stream")


@app.post("/api/payments/webhook")
async def payment_webhook(request: Request) -> JSONResponse:
    """Provider callback. Bad signature or missing secret never marks paid."""
    if not payments.webhook_enabled():
        return JSONResponse(
            status_code=503,
            content={"detail": "payment webhook off", "paid": False},
        )
    raw = await request.body()
    provider = settings.payment_provider or "razorpay"
    if provider == "cashfree":
        header = request.headers.get("x-webhook-signature")
        kind = "cashfree"
    else:
        header = request.headers.get("x-razorpay-signature")
        kind = "razorpay"
    if not payments.verify_signature(raw, header, kind=kind):
        return JSONResponse(
            status_code=401,
            content={"detail": "bad signature", "paid": False},
        )
    import json
    try:
        payload = json.loads(raw.decode() or "{}")
    except json.JSONDecodeError:
        return JSONResponse(
            status_code=400,
            content={"detail": "bad json", "paid": False},
        )
    parsed = payments.parse_captured(payload, provider)
    if parsed is None:
        return JSONResponse({"status": "ignored", "paid": False})
    shop_slug, bill_number, amount_paise, provider_ref = parsed
    result = payments.apply_captured(
        shop_slug, bill_number, amount_paise, provider_ref,
    )
    return JSONResponse({
        "status": result,
        "paid": result == "paid",
    })


@app.get("/api/bills/{instrument_id}", response_model=BillDetailOut)
def bill_one(instrument_id: int) -> BillDetailOut:
    try:
        return stamping.get_bill(instrument_id)
    except DraftError as e:
        msg = str(e)
        code = 404 if "nahi mili" in msg or "nahi mila" in msg else 409
        raise HTTPException(status_code=code, detail=msg) from None


@app.post("/api/bills/{instrument_id}/revise", response_model=StampOut)
def bill_revise(request: Request, instrument_id: int, body: ReviseBody) -> StampOut:
    try:
        out = stamping.revise(instrument_id, body.draft_id)
    except DraftError as e:
        msg = str(e)
        code = 404 if "nahi mili" in msg or "nahi mila" in msg else 409
        raise HTTPException(status_code=code, detail=msg) from None
    try:
        from app.cache_redis import invalidate_dashboard
        invalidate_dashboard(getattr(request.state, "business_id", None))
    except Exception:  # noqa: BLE001
        pass
    try:
        audit.record(getattr(request.state, "phone", ""), "invoice.edit",
                     "instrument", out.number)
    except Exception:  # noqa: BLE001
        pass
    return out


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


@app.get("/api/khata/{party_id}/hisaab", response_model=WhatsappHisaabOut)
def khata_hisaab(party_id: str) -> WhatsappHisaabOut:
    row = shop.current() or {}
    try:
        return khata.whatsapp_hisaab(party_id, row.get("legal_name") or "Bol")
    except KeyError:
        raise HTTPException(
            status_code=404, detail=f"khata nahi mila: {party_id}"
        ) from None


@app.get("/api/month", response_model=MonthPulseOut)
def month_now() -> MonthPulseOut:
    return khata.month_pulse()


@app.get("/api/books")
def books_dash(month: str | None = None) -> dict:
    return books.dashboard(month)


@app.get("/api/attention")
def attention_feed(limit: int = 8) -> dict:
    """Aaj dhyan dene layak — derived exceptions, no fake scores."""
    lim = max(1, min(int(limit or 8), 20))
    return attention.detect(limit=lim)


@app.get("/api/attention/item/{index}")
def attention_detail(index: int) -> dict:
    """Kyun? — evidence for feed item (0-based)."""
    return attention.detail(index=max(0, int(index)))


class AttentionPurchaseBody(BaseModel):
    index: int | None = None
    sku_id: str | None = None
    qty: float | None = None
    party_id: str | None = None
    pay_mode: str = "udhaar"


@app.post("/api/attention/purchase")
def attention_purchase(body: AttentionPurchaseBody, request: Request) -> dict:
    """LOW_STOCK → real purchase draft. Does NOT stamp — HAAN alag."""
    role = getattr(request.state, "role", "VIEWER")
    if not (rbac.can(role, "invoice.create") or rbac.can(role, "purchase.create")):
        raise HTTPException(
            status_code=403,
            detail=f"role {role} ke paas purchase draft nahi",
        )
    return attention.prepare_purchase(
        index=body.index,
        sku_id=body.sku_id,
        qty=body.qty,
        party_id=body.party_id,
        pay_mode=body.pay_mode or "udhaar",
        actor=getattr(request.state, "phone", "") or "",
    )


class MunimBody(BaseModel):
    text: str = Field(min_length=1)


@app.post("/api/munim")
def munim_ask(body: MunimBody) -> dict:
    """Hinglish help. Attention/explain/khata local; cloud ko nahi."""
    return munim_help.answer(body.text, None)


def _actor(request: Request) -> str:
    return str(getattr(request.state, "user_id", "")
               or getattr(request.state, "phone", "") or "")


@app.get("/api/quotations")
def quotations_list(status: str = "", q: str = "",
                    limit: int = 80, offset: int = 0) -> dict:
    return quotations.list_quotes(status=status, q=q, limit=limit, offset=offset)


@app.post("/api/quotations")
def quotations_create(body: quotations.QuoteCreateBody, request: Request) -> dict:
    try:
        out = quotations.create(body, actor=_actor(request))
    except quotations.QuotationError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None
    observability_inc_quote()
    return out


def observability_inc_quote() -> None:
    try:
        from app import observability
        observability.inc("quotation_created_total")
    except Exception:  # noqa: BLE001
        pass


@app.get("/api/quotations/{quote_id}")
def quotations_one(quote_id: int) -> dict:
    try:
        return quotations.get(quote_id)
    except quotations.QuotationError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.post("/api/quotations/{quote_id}/send")
def quotations_send(quote_id: int, request: Request) -> dict:
    try:
        return quotations.transition(quote_id, "sent", actor=_actor(request))
    except quotations.QuotationError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.post("/api/quotations/{quote_id}/accept")
def quotations_accept(quote_id: int, request: Request) -> dict:
    try:
        return quotations.transition(quote_id, "accepted", actor=_actor(request))
    except quotations.QuotationError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.post("/api/quotations/{quote_id}/cancel")
def quotations_cancel(quote_id: int, request: Request) -> dict:
    try:
        return quotations.transition(quote_id, "cancelled", actor=_actor(request))
    except quotations.QuotationError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.post("/api/quotations/{quote_id}/convert")
def quotations_convert(quote_id: int, body: quotations.QuoteConvertBody,
                       request: Request) -> dict:
    """Copy lines into a sale draft. haan=true is the HAAN stamp."""
    if body.haan:
        rbac.require(request, "quotation.convert")
        rbac.require(request, "invoice.finalize")
    try:
        out = quotations.convert(
            quote_id, haan=body.haan, pay_mode=body.pay_mode,
            actor=_actor(request),
        )
    except quotations.QuotationError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except KitabError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    if body.haan:
        try:
            from app.cache_redis import invalidate_dashboard
            invalidate_dashboard(getattr(request.state, "business_id", None))
        except Exception:  # noqa: BLE001
            pass
        try:
            from app import observability
            observability.inc("quotation_converted_total")
        except Exception:  # noqa: BLE001
            pass
    return out


@app.get("/api/reports")
def reports_get(request: Request, kind: str = "sales", date_from: str = "",
                date_to: str = "", month: str = "") -> dict:
    biz = str(getattr(request.state, "business_id", "") or "")
    try:
        return reports.build(
            kind, date_from=date_from, date_to=date_to, month=month,
            business_id=biz,
        )
    except reports.ReportError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.get("/api/reports.csv")
def reports_csv(request: Request, kind: str = "sales", date_from: str = "",
                date_to: str = "", month: str = "") -> Response:
    biz = str(getattr(request.state, "business_id", "") or "")
    try:
        payload = reports.build(
            kind, date_from=date_from, date_to=date_to, month=month,
            business_id=biz,
        )
    except reports.ReportError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None
    body = reports.to_csv(payload)
    fname = f"{kind}-{date_from or month or 'report'}.csv"
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.post("/api/sync/push")
def sync_push(body: syncmod.SyncPushBody, request: Request) -> dict:
    try:
        return syncmod.push(body, actor=_actor(request))
    except syncmod.SyncError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None
    except DraftError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except KitabError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@app.get("/api/skus/{sku_id}/label")
def sku_label(sku_id: str) -> Response:
    try:
        html = labels.sku_label_html(sku_id)
    except labels.LabelError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None
    return Response(content=html, media_type="text/html; charset=utf-8")


@app.get("/api/einvoice/{number}/qr.png")
def einvoice_qr(number: str) -> Response:
    """IRP signed-QR image. 404 until a provider payload stored the string."""
    try:
        png = sarkar.official_qr_png(number)
    except (sarkar.SarkarError, ValueError) as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@app.get("/api/einvoice/{number}")
def einvoice_pack(number: str) -> dict:
    try:
        return sarkar.einvoice_json(number)
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@app.post("/api/einvoice/{number}/generate")
def einvoice_generate(number: str) -> dict:
    """Queue IRN. GENERATED only after the provider returns one."""
    try:
        return cdocument.request_einvoice(number)
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except cdocument.DocumentError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


class IrnImportBody(BaseModel):
    irn: str = Field(min_length=8)
    ack_no: str = ""
    ack_date: str = ""
    signed_qr: str = ""


@app.post("/api/einvoice/{number}/import")
def einvoice_import(number: str, body: IrnImportBody) -> dict:
    """Portal/CA se aaya IRN — Bol ghadta nahi."""
    try:
        return sarkar.import_irn(
            number, body.irn, body.ack_no, body.ack_date, body.signed_qr)
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


class EwayBody(BaseModel):
    number: str = Field(min_length=1)
    vehicle: str = Field(min_length=1)
    transporter: str = ""
    from_place: str = ""
    to_place: str = ""
    distance_km: float = 0


@app.post("/api/eway")
def eway_make(body: EwayBody) -> dict:
    try:
        return sarkar.save_eway(
            body.number, body.vehicle, body.transporter,
            body.from_place, body.to_place, body.distance_km)
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


class EwbImportBody(BaseModel):
    ewb_number: str = Field(min_length=4)
    ewb_date: str = ""


class EwbGenerateBody(BaseModel):
    moving_goods: bool = False
    vehicle: str = ""
    transporter: str = ""
    distance_km: float = 0
    ship_to: str = ""


@app.post("/api/eway/{number}/generate")
def eway_generate(number: str, body: EwbGenerateBody) -> dict:
    """E-way only over ₹50,000 when goods move. No number without the portal."""
    try:
        return cdocument.request_ewb(
            number, moving_goods=body.moving_goods, vehicle=body.vehicle,
            transporter=body.transporter, distance_km=body.distance_km,
            ship_to=body.ship_to,
        )
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except cdocument.DocumentError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.post("/api/eway/{number}/import")
def eway_import(number: str, body: EwbImportBody) -> dict:
    try:
        return sarkar.import_ewb(number, body.ewb_number, body.ewb_date)
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@app.get("/api/compliance/status")
def compliance_status() -> dict:
    """Onboarding + provider health. Secrets ke values kabhi nahi."""
    return onboarding.status()


class GstinBody(BaseModel):
    gstin: str = Field(min_length=1)


@app.post("/api/compliance/gstin")
def compliance_gstin(body: GstinBody) -> dict:
    return onboarding.submit_gstin(body.gstin)


class SecretBody(BaseModel):
    kind: str = Field(min_length=1)
    value: str = Field(min_length=1)


@app.post("/api/compliance/secret")
def compliance_secret(body: SecretBody) -> dict:
    """Vault me daalo. Response me value nahi — sirf masked status."""
    try:
        return onboarding.configure_secret(body.kind, body.value)
    except cvault.VaultError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@app.post("/api/compliance/otp/send")
def compliance_otp_send() -> dict:
    return onboarding.send_otp()


class OtpVerifyBody(BaseModel):
    otp: str = ""


@app.post("/api/compliance/otp/verify")
def compliance_otp_verify(body: OtpVerifyBody) -> dict:
    """OTP persist nahi. Body ka otp response me nahi."""
    return onboarding.verify_otp(body.otp)


class JobEnqueueBody(BaseModel):
    job_type: str = Field(min_length=1)
    number: str = Field(min_length=1)


@app.post("/api/compliance/jobs")
def compliance_job_enqueue(body: JobEnqueueBody) -> dict:
    """Queue. SUCCESS sirf provider ke asli IRN par — yahan nahi ghadte."""
    return cjobs.enqueue(body.job_type, body.number)


@app.post("/api/compliance/auth")
def compliance_auth() -> dict:
    """Live IRP authenticate. READY sirf asli token par."""
    try:
        out = onboarding.go_live()
        audit.record("", "irp.authenticate", "onboarding", out.get("state", ""))
        return out
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(e)) from None


@app.post("/api/compliance/jobs/{job_id}/reconcile")
def compliance_job_reconcile(job_id: int) -> dict:
    return cjobs.reconcile(job_id)


@app.get("/api/compliance/{number}/offer")
def compliance_offer(number: str) -> dict:
    try:
        return cdocument.view(number)
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@app.get("/api/compliance/{number}")
def compliance_of(number: str) -> dict:
    try:
        return sarkar.of_number(number)
    except sarkar.SarkarError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@app.get("/api/stt-mode")
def stt_mode() -> dict:
    return {"mode": stt.mode()}


@app.get("/api/ear")
def ear() -> dict:
    """Pad honesty line: what heard you, and how much training truth we own
    (HAAN gold / teacher silver / generator synth — naape hue, jhooth nahi)."""
    facts = {
        "rules": True,
        "stt": stt.mode(),
        "extractor": llm.extractor_mode(),
    }
    facts.update(gold.gym_counts())
    return facts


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


@app.get("/api/ca/tally.xml")
def ca_tally_xml(month: str) -> Response:
    """CA ke TallyPrime ke liye mahine ke vouchers — Gateway of Tally →
    Import Data → Vouchers. Hum import nahi karte, export karte hain."""
    return Response(
        content=ca_export.tally_xml(db.get_conn(), month),
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="tally-{month}.xml"'},
    )


@app.get("/api/ca/purchase.csv")
def ca_purchase_csv(month: str) -> Response:
    return Response(
        content=ca_export.purchase_csv(db.get_conn(), month),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="purchase-{month}.csv"'},
    )


@app.get("/api/ca/hsn.csv")
def ca_hsn_csv(month: str) -> Response:
    return Response(
        content=ca_export.hsn_csv(db.get_conn(), month),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="hsn-{month}.csv"'},
    )


def _gst_month_or_400(month: str):
    try:
        return gst_returns.require_month(month)
    except gst_returns.GstReturnError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.get("/api/gst/returns")
def gst_returns_summary(month: str) -> dict:
    _gst_month_or_400(month)
    return gst_returns.summary(db.get_conn(), month)


@app.get("/api/gst/returns/gstr1.json")
def gst_returns_gstr1_json(month: str) -> Response:
    month = _gst_month_or_400(month)
    body = gst_returns.gstr1_json_text(db.get_conn(), month)
    return Response(
        content=body.encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="gstr1-{month}.json"'},
    )


@app.get("/api/gst/returns/gstr1.xlsx")
def gst_returns_gstr1_xlsx(month: str) -> Response:
    month = _gst_month_or_400(month)
    body = gst_returns.gstr1_xlsx(db.get_conn(), month)
    return Response(
        content=body,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f'attachment; filename="gstr1-{month}.xlsx"'},
    )


@app.get("/api/gst/returns/gstr3b.json")
def gst_returns_gstr3b(month: str) -> Response:
    month = _gst_month_or_400(month)
    body = gst_returns.gstr3b_json_text(db.get_conn(), month)
    return Response(
        content=body.encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition":
                 f'attachment; filename="gstr3b-{month}.json"'},
    )


class Gstr2bBody(BaseModel):
    month: str = Field(min_length=7, max_length=7)
    text: str = Field(min_length=1, max_length=2_000_000)


@app.post("/api/gst/returns/gstr2b")
def gst_returns_gstr2b(body: Gstr2bBody) -> dict:
    """Match a portal-downloaded GSTR-2B file. Barkat does not create 2B."""
    try:
        return gst_returns.match_gstr2b(db.get_conn(), body.month, body.text)
    except gst_returns.GstReturnError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


@app.get("/api/shop")
def shop_get() -> dict:
    row = shop.current()
    if row is None:
        raise HTTPException(status_code=404, detail="dukaan nahi mili")
    return dict(row)


@app.put("/api/shop")
def shop_put(body: ShopBody) -> dict:
    return shop.update(
        body.legal_name, city=body.city, gstin=body.gstin, phone=body.phone,
        state_code=body.state_code, invoice_prefix=body.invoice_prefix,
        upi_id=body.upi_id, trade=body.trade,
        trade_name=body.trade_name, owner_name=body.owner_name,
        address1=body.address1, address2=body.address2,
        pincode=body.pincode, email=body.email, pan=body.pan,
        tax_inclusive=body.tax_inclusive, default_gst=body.default_gst,
        fy_start_month=body.fy_start_month,
        invoice_paper=body.invoice_paper,
        bank_name=body.bank_name,
        bank_account_name=body.bank_account_name,
        bank_account_no=body.bank_account_no,
        bank_account_type=body.bank_account_type,
        bank_ifsc=body.bank_ifsc,
        invoice_terms=body.invoice_terms,
    )


def _shop_media(kind: str, request: Request, data: bytes) -> dict:
    slug = getattr(request.state, "shop_slug", "x")
    try:
        path = shop.save_media(kind, data, slug)
    except shop.MediaError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None
    return {"ok": True, "path": path}


@app.post("/api/shop/logo")
async def shop_logo(request: Request) -> dict:
    """Logo (png/jpg) — PDF top-right. Optional, 2MB tak."""
    data = await request.body()
    out = _shop_media("logo", request, data)
    return {"ok": True, "logo_path": out["path"]}


@app.post("/api/shop/upi-qr")
async def shop_upi_qr(request: Request) -> dict:
    """Business-account UPI QR photo — VPA na ho to bill par yahi chhapta."""
    data = await request.body()
    out = _shop_media("upi_qr", request, data)
    return {"ok": True, "upi_qr_path": out["path"]}


@app.get("/api/shop/upi-qr.png")
def shop_upi_qr_png(pa: str = "", pn: str = "") -> Response:
    """Live UPI payment QR — same generator the bill PDF uses.

    ?pa= override for form preview before save; else shop.upi_id.
    """
    row = shop.current()
    vpa = (pa or "").strip() or ((row["upi_id"] if row else "") or "").strip()
    name = (pn or "").strip() or (
        (row["legal_name"] if row else "") or "Shop"
    )
    try:
        png = pdf.upi_qr_png(vpa, pn=name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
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
    ctype = (request.headers.get("content-type") or "").lower()
    filename = "boliye.wav"
    if "webm" in ctype:
        filename = "boliye.webm"
    elif "mpeg" in ctype or "mp3" in ctype:
        filename = "boliye.mp3"
    elif "mp4" in ctype or "m4a" in ctype or "aac" in ctype:
        filename = "boliye.m4a"
    try:
        return {"text": stt.transcribe(data, filename)}
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        code = 429 if "limit" in msg.lower() else 502
        raise HTTPException(status_code=code, detail=msg) from None


class InviteBody(BaseModel):
    phone: str
    pin: str
    role: str = "VIEWER"
    owner_name: str = ""


@app.get("/api/users")
def users_list(request: Request) -> dict:
    slug = getattr(request.state, "shop_slug", "")
    return {"users": accounts.users_of(slug), "plan": plans.of_slug(slug)}


@app.post("/api/users")
def users_invite(request: Request, body: InviteBody) -> dict:
    slug = getattr(request.state, "shop_slug", "")
    try:
        return accounts.invite(
            getattr(request.state, "phone", ""), slug,
            body.phone, body.pin, body.role, body.owner_name)
    except accounts.AuthError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


class GstRegBody(BaseModel):
    gstin: str
    legal_name: str = ""
    state_code: str = ""
    address: str = ""
    einvoice: bool = False
    ewb: bool = False


@app.get("/api/gstin")
def gstin_list() -> dict:
    return {"registrations": registrations.list_all()}


@app.post("/api/gstin")
def gstin_upsert(body: GstRegBody) -> dict:
    try:
        return registrations.upsert(
            body.gstin, body.legal_name, body.state_code, body.address,
            body.einvoice, body.ewb)
    except registrations.GstinError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@app.get("/api/audit")
def audit_list(request: Request) -> dict:
    rbac.require(request, "audit.view")
    return {"rows": audit.recent()}


@app.get("/api/admin/tenants")
def admin_tenants(request: Request) -> dict:
    if not accounts.is_platform_admin(getattr(request.state, "phone", "")):
        raise HTTPException(status_code=403, detail="platform admin nahi")
    return {"tenants": accounts.list_tenants()}


class PlanBody(BaseModel):
    slug: str
    plan: str
    status: str = "active"


@app.post("/api/admin/plan")
def admin_plan(request: Request, body: PlanBody) -> dict:
    if not accounts.is_platform_admin(getattr(request.state, "phone", "")):
        raise HTTPException(status_code=403, detail="platform admin nahi")
    try:
        return accounts.set_plan(body.slug, body.plan, body.status)
    except plans.PlanError as e:
        raise HTTPException(status_code=400, detail=e.detail) from None


@app.get("/api/plans")
def plans_catalog() -> dict:
    return {
        "inclusive": True,
        "yearly_save_percent": 20,
        "plans": plans.catalog(),
    }


class ChoosePlanBody(BaseModel):
    plan: str


@app.post("/api/plan")
def choose_plan(request: Request, body: ChoosePlanBody) -> dict:
    rbac.require(request, "users.manage")
    slug = getattr(request.state, "shop_slug", "")
    try:
        accounts.set_plan(slug, body.plan)
    except plans.PlanError as e:
        raise HTTPException(status_code=400, detail=e.detail) from None
    return plans.of_slug(slug)


class ExpenseBody(BaseModel):
    category: str
    amount: str
    spent_on: str = ""
    note: str = ""
    pay_mode: str = "cash"


class RecurringBody(BaseModel):
    spoken: str
    every_days: int = 30
    next_on: str = ""


class LoyaltyBody(BaseModel):
    party_id: str
    points: int


class MessageBody(BaseModel):
    body: str


def _module_http(err: shop_modules.ModuleError) -> HTTPException:
    return HTTPException(status_code=err.status, detail=err.detail)


@app.get("/api/modules")
def modules_home(request: Request) -> dict:
    return shop_modules.snapshot(getattr(request.state, "shop_slug", ""))


@app.post("/api/expenses")
def expenses_add(request: Request, body: ExpenseBody) -> dict:
    rbac.require(request, "expense.manage")
    try:
        return shop_modules.add_expense(
            getattr(request.state, "shop_slug", ""),
            body.spent_on, body.category, body.amount, body.note, body.pay_mode,
        )
    except shop_modules.ModuleError as e:
        raise _module_http(e) from None


@app.post("/api/expenses/{expense_id}/void")
def expenses_void(request: Request, expense_id: int) -> dict:
    rbac.require(request, "expense.manage")
    try:
        return shop_modules.void_expense(
            getattr(request.state, "shop_slug", ""), expense_id)
    except shop_modules.ModuleError as e:
        raise _module_http(e) from None


@app.post("/api/recurring")
def recurring_add(request: Request, body: RecurringBody) -> dict:
    rbac.require(request, "invoice.create")
    try:
        return shop_modules.add_recurring(
            getattr(request.state, "shop_slug", ""),
            body.spoken, body.every_days, body.next_on,
        )
    except shop_modules.ModuleError as e:
        raise _module_http(e) from None


@app.post("/api/recurring/spawn")
def recurring_spawn(request: Request) -> dict:
    rbac.require(request, "invoice.create")
    try:
        return shop_modules.spawn_due(getattr(request.state, "shop_slug", ""))
    except shop_modules.ModuleError as e:
        raise _module_http(e) from None
    except extract.DraftError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@app.post("/api/loyalty/redeem")
def loyalty_redeem(request: Request, body: LoyaltyBody) -> dict:
    rbac.require(request, "khata.edit")
    try:
        return shop_modules.redeem_points(
            getattr(request.state, "shop_slug", ""), body.party_id, body.points)
    except shop_modules.ModuleError as e:
        raise _module_http(e) from None


@app.post("/api/messages")
def messages_add(request: Request, body: MessageBody) -> dict:
    rbac.require(request, "invoice.create")
    try:
        return shop_modules.add_message(
            getattr(request.state, "shop_slug", ""), body.body)
    except shop_modules.ModuleError as e:
        raise _module_http(e) from None


@app.get("/invoices/{slug}/{name}")
def invoice_file(slug: str, name: str, request: Request) -> FileResponse:
    """Bills are private: the token in the query string must belong to the
    same dukaan as the slug. Old pre-slug files fall back to flat dir.
    Reads pdf.INVOICE_DIR live (tests repoint it per test)."""
    if slug != getattr(request.state, "shop_slug", ""):
        raise HTTPException(status_code=404, detail="bill nahi mila")
    safe = Path(name).name
    if not safe.endswith(".pdf"):
        raise HTTPException(status_code=404, detail="bill nahi mila")
    from app import pdf as pdf_mod           # late + live attribute
    path = pdf_mod.INVOICE_DIR / slug / safe
    if not path.exists():                    # legacy bills, pre-doorkeeper
        path = INVOICE_DIR / safe
    if not path.exists():
        raise HTTPException(status_code=404, detail="bill nahi mila")
    return FileResponse(path)


@app.get("/{full_path:path}")
def spa_fallback(full_path: str) -> FileResponse:
    """Client-router deep links → webapp index when built; else 404."""
    index = WEBAPP_DIST / "index.html"
    if index.exists() and not full_path.startswith("api/"):
        return FileResponse(index, headers={"Cache-Control": "no-store"})
    raise HTTPException(status_code=404, detail="not found")
