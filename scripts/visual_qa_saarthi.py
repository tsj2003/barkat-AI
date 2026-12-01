"""Screenshot Barkat UI at requested viewports vs the design reference.

Usage (servers must serve the built webapp):
  APP_ENV=development OTP_PROVIDER=dev python scripts/visual_qa_saarthi.py
"""
from __future__ import annotations

import json
import os
import pathlib
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QA_BASE", "http://127.0.0.1:8799")
OUT = pathlib.Path(os.environ.get("QA_OUT", "/tmp/saarthi-visual-qa"))
PHONE = "9810099999"
OTP = os.environ.get("OTP_DEV_CODE", "123456")

VIEWPORTS = [
    (375, 812),
    (390, 844),
    (414, 896),
    (430, 932),
    (768, 1024),
    (1024, 768),
    (1280, 800),
    (1440, 900),
    (1920, 1080),
]

ROUTES = [
    "/home",
    "/bills",
    "/stock",
    "/customers",
    "/more",
    "/voice",
    "/invoice/new",
]


class Session:
    def __init__(self):
        self.cookie = ""

    def req(self, method: str, path: str, body: dict | None = None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                raw = resp.read()
                set_cookie = resp.headers.get("Set-Cookie")
                if set_cookie:
                    self.cookie = set_cookie.split(";", 1)[0]
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except Exception:  # noqa: BLE001
                return e.code, {"detail": raw.decode("utf-8", "replace")}


def session_value(c: Session) -> str:
    if "=" in c.cookie:
        return c.cookie.split("=", 1)[1]
    return c.cookie


def seed_real_shop(c: Session) -> int | None:
    """Create real SKUs / party / one stamped bill — never fake IRN or mock totals."""
    for sku in (
        {"name": "Aerial Antenna", "unit": "pcs", "last_rate": 770, "barcode": "ANT-001", "reorder_qty": 2},
        {"name": "Crompton LED Bulb 9W", "unit": "pcs", "last_rate": 250, "barcode": "CROM-9W", "reorder_qty": 5},
        {"name": "Switch Board", "unit": "pcs", "last_rate": 130, "barcode": "SW-002"},
        {"name": "2.5 sqmm Wire", "unit": "m", "last_rate": 1240, "barcode": "SW-012"},
    ):
        st, body = c.req("POST", "/api/skus", sku)
        if st not in (200, 409):
            raise SystemExit(f"sku create failed {st} {body}")
    st, body = c.req(
        "POST",
        "/api/parties",
        {"name": "Ram Electronics", "place": "Delhi", "phone": "9876543210"},
    )
    if st not in (200, 409):
        raise SystemExit(f"party create failed {st} {body}")
    st, draft = c.req("POST", "/api/hear", {"text": "ram electronics ko 2 crompton led bulb 250 cash"})
    if st != 200 or not draft.get("draft_id"):
        return None
    st, stamped = c.req("POST", f"/api/drafts/{draft['draft_id']}/stamp")
    if st != 200:
        return None
    return stamped.get("instrument_id")


def bootstrap() -> tuple[str, int | None]:
    c = Session()
    st, body = c.req("POST", "/api/auth/otp/request", {"phone": PHONE})
    if st != 200:
        raise SystemExit(f"otp request failed {st} {body}")
    code = body.get("debug_code") or OTP
    st, me = c.req("POST", "/api/auth/otp/verify", {"phone": PHONE, "code": code})
    if st != 200:
        raise SystemExit(f"otp verify failed {st} {me}")
    if me.get("needs_onboarding") or not me.get("active_business_id"):
        st, me = c.req(
            "POST",
            "/api/businesses",
            {"legal_name": "Sharma Electronics", "trade_type": "electronics"},
        )
        if st != 200:
            raise SystemExit(f"create business failed {st} {me}")
    instrument_id = seed_real_shop(c)
    return session_value(c), instrument_id


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    token, instrument_id = bootstrap()
    routes = list(ROUTES)
    if instrument_id:
        routes.append(f"/invoice/{instrument_id}")
        khata = Session()
        khata.cookie = f"bol_session={token}"
        st, data = khata.req("GET", "/api/khata")
        if st == 200:
            parties = data.get("parties") or []
            if parties:
                routes.append(f"/customers/{parties[0]['party_id']}")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for w, h in VIEWPORTS:
            ctx = browser.new_context(viewport={"width": w, "height": h})
            ctx.add_cookies(
                [
                    {
                        "name": "bol_session",
                        "value": token,
                        "url": BASE,
                    }
                ]
            )
            page = ctx.new_page()
            for route in routes:
                page.goto(BASE + route, wait_until="networkidle", timeout=60_000)
                page.wait_for_timeout(350)
                slug = route.strip("/").replace("/", "_") or "root"
                path = OUT / f"{w}x{h}_{slug}.png"
                page.screenshot(path=str(path), full_page=False)
                print(path)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
