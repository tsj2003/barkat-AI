"""Greenfield auth → business → dashboard critical path (API, no browser).

Run:  .venv/bin/python scripts/e2e_saarthi_webapp_api.py
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

PORT = 8817
BASE = f"http://127.0.0.1:{PORT}"
TMP = pathlib.Path("/tmp/bol-e2e-saarthi-webapp")
VENV = pathlib.Path(__file__).resolve().parent.parent / ".venv" / "bin" / "python"
ROOT = pathlib.Path(__file__).resolve().parent.parent

results: list[tuple[str, bool, str]] = []


def check(name: str, fn):
    try:
        detail = fn()
        results.append((name, True, detail or ""))
        print(f"  PASS  {name}" + (f"  — {detail}" if detail else ""))
    except Exception as e:  # noqa: BLE001
        results.append((name, False, str(e)))
        print(f"  FAIL  {name}  — {e}")


def boot() -> subprocess.Popen:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    env = dict(os.environ)
    env["DATABASE_PATH"] = str(TMP / "bol.db")
    env["ACCOUNTS_DB_PATH"] = str(TMP / "accounts.db")
    env["SHOPS_DIR"] = str(TMP / "shops")
    env["APP_ENV"] = "development"
    env["BOL_ADS_ENABLED"] = "false"
    proc = subprocess.Popen(
        [str(VENV), "-m", "uvicorn", "app.main:app", "--port", str(PORT),
         "--log-level", "warning"],
        env=env, cwd=str(ROOT),
        stdout=open(TMP / "server.log", "w"), stderr=subprocess.STDOUT,
    )
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{BASE}/api/ping", timeout=1)
            return proc
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    raise RuntimeError((TMP / "server.log").read_text()[-800:])


class SessionClient:
    def __init__(self):
        self.cookie = ""

    def req(self, method: str, path: str, body: dict | None = None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        r = urllib.request.Request(
            BASE + path, data=data, headers=headers, method=method)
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
                payload = json.loads(raw)
            except Exception:  # noqa: BLE001
                payload = {"detail": raw.decode("utf-8", "replace")}
            raise RuntimeError(f"{e.code} {payload}") from None


def main() -> int:
    proc = boot()
    c = SessionClient()
    try:
        print("Barkat webapp critical path (API)\n")

        def providers():
            _, body = c.req("GET", "/api/auth/providers")
            assert body.get("phone") in ("dev", "firebase", "none"), body
            return str(body.get("phone"))

        check("auth providers", providers)

        def otp_login():
            phone = "9876500011"
            st, body = c.req("POST", "/api/auth/otp/request", {"phone": phone})
            assert st == 200 and body.get("ok"), body
            code = body.get("debug_code") or "123456"
            st, me = c.req("POST", "/api/auth/otp/verify", {"phone": phone, "code": code})
            assert st == 200 and me.get("user"), me
            assert me.get("needs_onboarding") is True
            assert c.cookie, "session cookie missing"
            return me["user"]["id"]

        check("otp request+verify → session", otp_login)

        def types_authed():
            st, body = c.req("GET", "/api/business-types")
            assert st == 200 and isinstance(body, list) and len(body) >= 3
            return f"{len(body)} types"

        check("GET /api/business-types", types_authed)

        def create_biz():
            st, me = c.req(
                "POST",
                "/api/businesses",
                {"legal_name": "Saarthi Test Kirana", "trade_type": "kirana"},
            )
            assert st == 200 and me.get("active_business_id"), me
            assert me.get("needs_onboarding") is False
            return me["active_business_id"]

        check("create business", create_biz)

        def shop_upi():
            st, body = c.req(
                "PUT",
                "/api/shop",
                {
                    "legal_name": "Saarthi Test Kirana",
                    "upi_id": "saarthi@upi",
                    "city": "Delhi",
                    "trade": "kirana",
                },
            )
            assert st == 200, body
            return body.get("upi_id") or "ok"

        check("shop UPI for PDF", shop_upi)

        def dashboard():
            st, body = c.req("GET", "/api/dashboard")
            assert st == 200
            assert "sales_today_paise" in body
            assert body["sales_today_paise"] == 0
            assert body["bills_today"] == 0
            return body.get("business_name") or "ok"

        check("dashboard real zeros", dashboard)

        def seed_sku():
            st, body = c.req(
                "POST",
                "/api/skus",
                {
                    "name": "Switch",
                    "unit": "pcs",
                    "hsn": "8536",
                    "gst_rate": 18,
                    "last_rate": 50,
                    "aliases": ["switch", "pswitch"],
                },
            )
            assert st == 200 and body.get("id"), body
            return body["id"]

        check("seed SKU", seed_sku)

        def hear_stamp():
            st, draft = c.req(
                "POST",
                "/api/hear",
                {"text": "Ramesh ko 2 switch 50 pe cash"},
            )
            assert st == 200 and draft.get("draft_id"), draft
            assert "totals" in draft and "grand_total_paise" in draft["totals"]
            # answer open questions via stamp only when none
            if draft.get("questions"):
                raise AssertionError(f"open questions: {draft['questions']}")
            st, stamp = c.req("POST", f"/api/drafts/{draft['draft_id']}/stamp", {})
            assert st == 200 and stamp.get("instrument_id"), stamp
            assert stamp.get("grand_total_paise", 0) > 0
            return stamp.get("number") or str(stamp["instrument_id"])

        check("hear → HAAN stamp", hear_stamp)

        def dash_after():
            st, body = c.req("GET", "/api/dashboard")
            assert st == 200
            assert body["bills_today"] >= 1
            assert body["sales_today_paise"] > 0
            return f"bills={body['bills_today']} sales={body['sales_today_paise']}"

        check("dashboard reflects stamp", dash_after)

        def khata_stock():
            st, kh = c.req("GET", "/api/khata")
            assert st == 200 and "parties" in kh
            st, stock = c.req("GET", "/api/stock")
            assert st == 200 and isinstance(stock, list)
            assert len(stock) >= 1
            return f"parties={len(kh['parties'])} skus={len(stock)}"

        check("khata + stock", khata_stock)

    finally:
        proc.terminate()
        proc.wait(timeout=10)

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
