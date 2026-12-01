"""Auth + business API routes for User→Business→Branch identity."""
from __future__ import annotations

from urllib.parse import quote, urlparse

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app import brand as brand_mod
from app import identity
from app.settings import settings

router = APIRouter(tags=["auth"])

SESSION_COOKIE = settings.session_cookie_name


def _cookie_secure() -> bool:
    if settings.session_cookie_secure:
        return True
    return (settings.app_env or "").lower() == "production"


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def _raw_session(request: Request) -> str | None:
    return request.cookies.get(SESSION_COOKIE) or _bearer(request) or None


def _set_session(response: Response, raw: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        max_age=30 * 86400,
        path="/",
    )


def _clear_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def _public_origin(request: Request) -> str:
    configured = (settings.public_app_url or "").strip().rstrip("/")
    if configured:
        return configured
    xf_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if xf_host:
        proto = (
            (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
            or request.url.scheme
        )
        return f"{proto}://{xf_host}"
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return str(request.base_url).rstrip("/")


def _google_redirect_uri(request: Request) -> str:
    configured = (settings.google_redirect_uri or "").strip()
    if configured:
        return configured
    return f"{_public_origin(request)}/api/auth/google/callback"


def _auth_ok(response: Response, me: dict, raw: str) -> dict:
    _set_session(response, raw)
    return identity.attach_tokens(me, raw)


class OtpRequestBody(BaseModel):
    phone: str


class OtpVerifyBody(BaseModel):
    phone: str
    code: str


class EmailOtpRequestBody(BaseModel):
    email: str


class EmailOtpVerifyBody(BaseModel):
    email: str
    code: str


class GoogleBody(BaseModel):
    id_token: str


class FirebaseBody(BaseModel):
    id_token: str


class SelectBusinessBody(BaseModel):
    business_id: str
    branch_id: str | None = None


class CreateBusinessBody(BaseModel):
    legal_name: str
    trade_type: str = ""


@router.get("/api/brand")
def get_brand() -> dict:
    return brand_mod.as_dict()


@router.get("/api/business-types")
def business_types() -> list[dict]:
    """Canonical business-type grid for onboarding — from config, not hardcoded UI."""
    import json
    from pathlib import Path
    path = Path(__file__).with_name("business_types.json")
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/api/auth/providers")
def auth_providers() -> dict:
    return identity.auth_providers_status()


@router.post("/api/auth/otp/request")
def otp_request(body: OtpRequestBody) -> dict:
    try:
        return identity.request_otp(body.phone)
    except identity.IdentityError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@router.post("/api/auth/otp/verify")
def otp_verify(body: OtpVerifyBody, response: Response) -> dict:
    try:
        me, raw = identity.verify_otp(body.phone, body.code)
    except identity.IdentityError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None
    return _auth_ok(response, me, raw)


@router.post("/api/auth/email/request")
def email_otp_request(body: EmailOtpRequestBody) -> dict:
    try:
        return identity.request_email_otp(body.email)
    except identity.IdentityError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@router.post("/api/auth/email/verify")
def email_otp_verify(body: EmailOtpVerifyBody, response: Response) -> dict:
    try:
        me, raw = identity.verify_email_otp(body.email, body.code)
    except identity.IdentityError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None
    return _auth_ok(response, me, raw)


@router.post("/api/auth/firebase")
def firebase_auth(body: FirebaseBody, response: Response) -> dict:
    try:
        me, raw = identity.firebase_sign_in(body.id_token)
    except identity.IdentityError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    return _auth_ok(response, me, raw)


@router.get("/api/auth/google/start")
def google_oauth_start(request: Request, return_to: str = "/") -> RedirectResponse:
    try:
        url, state = identity.begin_google_oauth(
            _google_redirect_uri(request), return_to)
    except identity.IdentityError as e:
        return RedirectResponse(
            f"/?auth_error={quote(str(e)[:180])}", status_code=302
        )
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        key=identity.OAUTH_STATE_COOKIE,
        value=state,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        max_age=identity.OAUTH_STATE_TTL,
        path="/",
    )
    return response


@router.get("/api/auth/google/callback")
def google_oauth_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
) -> RedirectResponse:
    def _fail(msg: str) -> RedirectResponse:
        dest = f"/?auth_error={quote((msg or 'Google login fail')[:180])}"
        r = RedirectResponse(dest, status_code=302)
        r.delete_cookie(identity.OAUTH_STATE_COOKIE, path="/")
        return r

    if error:
        return _fail("Google login cancel ho gaya")
    try:
        _me, raw, return_to = identity.finish_google_oauth(
            code,
            state,
            request.cookies.get(identity.OAUTH_STATE_COOKIE),
        )
    except identity.IdentityError as e:
        return _fail(str(e))
    except RuntimeError as e:
        return _fail(str(e))
    r = RedirectResponse(return_to or "/", status_code=302)
    _set_session(r, raw)
    r.delete_cookie(identity.OAUTH_STATE_COOKIE, path="/")
    return r


@router.post("/api/auth/google")
def google_auth(body: GoogleBody, response: Response) -> dict:
    try:
        me, raw = identity.google_sign_in(body.id_token)
    except identity.IdentityError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    return _auth_ok(response, me, raw)


@router.post("/api/auth/refresh")
def auth_refresh(request: Request) -> dict:
    try:
        return identity.refresh_access(
            request.cookies.get(SESSION_COOKIE),
            request.headers.get("authorization"),
        )
    except identity.IdentityError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None


@router.get("/api/auth/me")
def auth_me(request: Request) -> dict:
    try:
        return identity.me_from_request(
            request.cookies.get(SESSION_COOKIE),
            request.headers.get("authorization"),
        )
    except identity.IdentityError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None


@router.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict:
    identity.logout_request(
        request.cookies.get(SESSION_COOKIE),
        request.headers.get("authorization"),
    )
    _clear_session(response)
    response.delete_cookie(identity.OAUTH_STATE_COOKIE, path="/")
    return {"ok": True}


@router.post("/api/businesses/select")
def businesses_select(body: SelectBusinessBody, request: Request) -> dict:
    try:
        return identity.select_business(
            _raw_session(request), body.business_id, body.branch_id)
    except identity.IdentityError as e:
        raise HTTPException(status_code=403, detail=str(e)) from None


class BranchBody(BaseModel):
    name: str


@router.post("/api/branches")
def branches_create(body: BranchBody, request: Request) -> dict:
    try:
        return identity.add_branch(_raw_session(request), body.name)
    except identity.IdentityError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@router.post("/api/businesses")
def businesses_create(body: CreateBusinessBody, request: Request) -> dict:
    try:
        return identity.create_business(
            _raw_session(request), body.legal_name, body.trade_type)
    except identity.IdentityError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


def _dashboard_identity(request: Request) -> tuple[str, str, str | None]:
    raw = _raw_session(request)
    try:
        me = identity.me_from_token(raw)
    except identity.IdentityError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None
    biz_id = me.get("active_business_id") or ""
    if not biz_id:
        return "", "", None
    active = next(
        (b for b in me["businesses"] if b["id"] == biz_id),
        None,
    )
    name = active["legal_name"] if active else ""
    branch_id = me.get("active_branch_id")
    return str(biz_id), name, branch_id


@router.get("/api/dashboard")
def dashboard(request: Request) -> dict:
    """Real aggregates for active business — never hardcoded."""
    from app.dashboard_service import build_summary, empty_summary

    biz_id, name, branch_id = _dashboard_identity(request)
    if not biz_id:
        return empty_summary("", "", None)
    return build_summary(biz_id, name, branch_id)


@router.get("/api/dashboard/sales-trend")
def dashboard_sales_trend(request: Request, period: str = "7d") -> dict:
    """Daily stamped-sale totals. Does not invent bars."""
    from app.dashboard_service import build_sales_trend, empty_summary

    if period not in ("7d", "7"):
        raise HTTPException(status_code=400, detail="period must be 7d")
    biz_id, name, branch_id = _dashboard_identity(request)
    if not biz_id:
        empty = empty_summary("", "", None)
        return {
            "business_id": "",
            "branch_id": None,
            "period": "7d",
            "days": 7,
            "series": empty["sales_series"],
        }
    out = build_sales_trend(biz_id, days=7, branch_id=branch_id)
    if name:
        out["business_name"] = name
    return out
