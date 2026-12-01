"""Phase 0 API shopkeeper path — no browser.

Signup as General → me flags → Kitab item → hear → HAAN → A4+thermal PDF
footer + titles. Ads stay OFF.

Run:  .venv/bin/python scripts/e2e_phase0_api.py
"""
from __future__ import annotations

import io
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

from pypdf import PdfReader

PORT = 8813
BASE = f"http://127.0.0.1:{PORT}"
TMP = pathlib.Path("/tmp/bol-e2e-phase0-api")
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


def req(method: str, path: str, token: str | None = None, body: dict | None = None):
    import json
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(
        BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            payload = json.loads(raw)
        except Exception:  # noqa: BLE001
            payload = {"detail": raw.decode(errors="replace")}
        return e.code, payload


def pdf_text(token: str, pdf_url: str) -> tuple[str, float]:
    headers = {"Authorization": f"Bearer {token}"}
    r = urllib.request.Request(BASE + pdf_url, headers=headers)
    with urllib.request.urlopen(r, timeout=30) as resp:
        raw = resp.read()
    assert raw[:4] == b"%PDF"
    reader = PdfReader(io.BytesIO(raw))
    w = float(reader.pages[0].mediabox.width)
    text = "".join(p.extract_text() or "" for p in reader.pages)
    return text, w


def run() -> int:
    print("\n=== Phase 0 API shopkeeper path ===\n")
    server = boot()
    state: dict = {}
    try:
        check("01 signup general", lambda: _signup(state))
        check("02 me flags", lambda: _me(state))
        check("03 add item", lambda: _sku(state))
        check("04 hear draft", lambda: _hear(state))
        check("05 HAAN stamp A4", lambda: _stamp_a4(state))
        check("06 me has_stamped", lambda: _stamped(state))
        check("07 switch thermal", lambda: _thermal(state))
        check("08 stamp thermal PDF", lambda: _stamp_thermal(state))
        check("09 kachcha BILL title", lambda: _kachcha(state))
        check("10 counter HTML has Phase0 chrome", lambda: _html_chrome())
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:  # noqa: BLE001
            server.kill()
        shutil.rmtree(TMP, ignore_errors=True)

    failed = [r for r in results if not r[1]]
    print(f"\n{'=' * 60}")
    print(f"{'API GREEN' if not failed else 'API FAIL'} — "
          f"{len(results) - len(failed)}/{len(results)} pass")
    for name, ok, detail in failed:
        print(f"  • {name}: {detail}")
    return 1 if failed else 0


def _signup(state):
    code, body = req("POST", "/api/signup", body={
        "phone": "9876500022", "pin": "2468",
        "shop_name": "Hardware Wala Gupta",
        "trade": "general",
        "upi_id": "0022@oksbi",
        "gstin": "07AABCU9603R1ZM",
        "pan": "AABCU9603R",
        "address1": "Main Market",
        "city": "Delhi",
        "pincode": "110006",
    })
    assert code == 200, body
    state["token"] = body["token"]
    return body["shop"]["legal_name"]


def _me(state):
    code, me = req("GET", "/api/me", token=state["token"])
    assert code == 200, me
    assert me["shop"]["trade"] == "general"
    assert me["ads_enabled"] is False
    assert me["has_stamped"] is False
    return "ok"


def _sku(state):
    code, body = req("POST", "/api/skus", token=state["token"], body={
        "name": "Switch", "unit": "pcs", "aliases": ["switch", "pswitch"],
        "last_rate": 40,
    })
    assert code in (200, 201) or body.get("id") or body.get("name"), (code, body)
    return str(body)


def _hear(state):
    code, d = req("POST", "/api/hear", token=state["token"], body={
        "text": "Raj ko 3 switch 40 pe cash",
    })
    assert code == 200, d
    assert d.get("draft_id")
    state["draft_id"] = d["draft_id"]
    return f"draft={d['draft_id']}"


def _stamp_a4(state):
    code, s = req("POST", f"/api/drafts/{state['draft_id']}/stamp",
                  token=state["token"], body={})
    assert code == 200, s
    assert s.get("pdf_url")
    state["pdf"] = s["pdf_url"]
    text, w = pdf_text(state["token"], s["pdf_url"])
    assert abs(w - 595.27) < 2, w
    assert "TAX INVOICE" in text
    assert "Made with Barkat" in text
    assert "Voice-first Business OS" in text
    assert "BILL TO" in text or "Bill To" in text
    return s["number"]


def _stamped(state):
    code, me = req("GET", "/api/me", token=state["token"])
    assert me["has_stamped"] is True
    return "stamped"


def _thermal(state):
    code, sh = req("PUT", "/api/shop", token=state["token"], body={
        "legal_name": "Hardware Wala Gupta",
        "invoice_paper": "thermal_3inch",
        "upi_id": "0022@oksbi",
        "trade": "general",
        "city": "Delhi",
        "gstin": "07AABCU9603R1ZM",
    })
    assert code == 200, sh
    assert sh["invoice_paper"] == "thermal_3inch"
    return "thermal"


def _stamp_thermal(state):
    code, d = req("POST", "/api/hear", token=state["token"], body={
        "text": "Raj ko 1 switch 40 pe cash",
    })
    assert code == 200, d
    code, s = req("POST", f"/api/drafts/{d['draft_id']}/stamp",
                  token=state["token"], body={})
    assert code == 200, s
    text, w = pdf_text(state["token"], s["pdf_url"])
    assert abs(w - 226.77) < 1.0, w
    assert "Made with Barkat" in text
    assert "Total" in text
    return f"w={w:.2f}"


def _kachcha(state):
    code, d = req("POST", "/api/hear", token=state["token"], body={
        "text": "Raj ko 1 switch 40 pe cash",
    })
    assert code == 200, d
    code, d2 = req("POST", f"/api/drafts/{d['draft_id']}/edit",
                   token=state["token"], body={"gst_bill": False})
    assert code == 200, d2
    code, s = req("POST", f"/api/drafts/{d['draft_id']}/stamp",
                  token=state["token"], body={})
    assert code == 200, s
    text, _w = pdf_text(state["token"], s["pdf_url"])
    assert "TAX INVOICE" not in text
    assert "BILL" in text
    assert "Made with Barkat" in text
    return "kachcha BILL"


def _html_chrome():
    with urllib.request.urlopen(BASE + "/", timeout=10) as r:
        html = r.read().decode()
    assert "Free GST Billing" in html
    assert 'data-trade="general"' in html
    assert "nav-advanced" in html
    assert 'id="firstrun"' in html
    assert 'id="adslot"' in html
    assert "bill banao, WhatsApp bhejo" in html
    return "chrome strings ok"


if __name__ == "__main__":
    sys.exit(run())
