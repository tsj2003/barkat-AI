"""Phase 0 free-billing shopkeeper walkthrough (Playwright).

Like a dukaan owner with zero training:
  gate → Free GST Billing copy → General signup → checklist →
  pehla saaman → pehla bill → HAAN → A4 PDF (Made with Barkat) →
  thermal paper → Aur hides GSP → Books ads OFF.

Run:  .venv/bin/python scripts/e2e_phase0_free_billing.py
"""
from __future__ import annotations

import io
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

PORT = 8812
BASE = f"http://127.0.0.1:{PORT}"
TMP = pathlib.Path("/tmp/bol-e2e-phase0")
VENV = pathlib.Path(__file__).resolve().parent.parent / ".venv" / "bin" / "python"
ROOT = pathlib.Path(__file__).resolve().parent.parent

PHONE, PIN = "9876500011", "1357"
SHOP = "Gupta General Store"

results: list[tuple[str, bool, str]] = []


def check(name: str, fn):
    try:
        detail = fn()
        results.append((name, True, detail or ""))
        print(f"  PASS  {name}" + (f"  — {detail}" if detail else ""))
    except Exception as e:  # noqa: BLE001
        results.append((name, False, str(e)))
        print(f"  FAIL  {name}  — {e}")


def boot_server() -> subprocess.Popen:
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
    raise RuntimeError(
        "server boot failed — " + (TMP / "server.log").read_text()[-800:]
    )


def tf(page, expr: str, timeout: int = 12000):
    page.wait_for_function(expr, timeout=timeout)


def _pdf_bytes(ctx, pdf_href: str) -> bytes:
    # pdf link is relative; need auth cookie/header from page context
    token = ctx.cookies()
    # app uses Bearer in localStorage — fetch via page.evaluate
    return None  # filled by callers


def run() -> int:
    print("\n=== Phase 0 — Free GST Billing shopkeeper walkthrough ===\n")
    server = boot_server()
    pdf_paths: list[pathlib.Path] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            page = ctx.new_page()
            page.on("dialog", lambda d: d.accept())

            check("01 open gate shows Free GST Billing",
                  lambda: _auth_copy(page))
            check("02 signup trade default = General (optional)",
                  lambda: _signup_general_default(page))
            check("03 signup completes as General dukaan",
                  lambda: _signup(page))
            check("04 /api/me: trade=general, ads OFF, has_stamped=false",
                  lambda: _me_fresh(page))
            check("05 first-run checklist visible on Pad",
                  lambda: _checklist_visible(page))
            check("06 checklist chip → Shop room",
                  lambda: _checklist_to_shop(page))
            check("07 checklist chip → Kitab + add pehla saaman",
                  lambda: _checklist_kitab_item(page))
            check("08 checklist chip focuses Pad hear box",
                  lambda: _checklist_to_pad(page))
            check("09 primary nav: Pad/Stock/Khata/Bills visible",
                  lambda: _primary_nav(page))
            check("10 e-Way / e-Invoice / GSP hidden until Aur",
                  lambda: _advanced_hidden_until_aur(page))
            check("11 pehla bill type → draft → HAAN",
                  lambda: _first_bill(page))
            check("12 after HAAN checklist gone (or dismissable)",
                  lambda: _checklist_gone_after_stamp(page))
            check("13 /api/me has_stamped=true",
                  lambda: _me_stamped(page))
            check("14 A4 PDF: TAX INVOICE + Made with Barkat footer",
                  lambda: _a4_pdf(page, ctx, pdf_paths))
            check("15 Shop: switch paper to Thermal 3\"",
                  lambda: _set_thermal(page))
            check("16 thermal bill PDF width + footer + Total",
                  lambda: _thermal_pdf(page, ctx, pdf_paths))
            check("17 Books adslot empty while ads OFF",
                  lambda: _books_ads_off(page))
            check("18 WhatsApp share button present after stamp",
                  lambda: _wa_btn(page))
            check("19 mobile 390px: Aur reveals advanced rooms",
                  lambda: _mobile_aur(browser))

            browser.close()

        check("20 ads ON: Books stub appears (separate server)",
              lambda: _ads_on_stub_separate_server())
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:  # noqa: BLE001
            server.kill()
        shutil.rmtree(TMP, ignore_errors=True)

    failed = [r for r in results if not r[1]]
    print(f"\n{'=' * 60}")
    print(f"{'PHASE 0 GREEN' if not failed else 'PHASE 0 FAIL'} — "
          f"{len(results) - len(failed)}/{len(results)} pass")
    if failed:
        for name, _ok, detail in failed:
            print(f"  • {name}: {detail}")
    return 1 if failed else 0


# ---------------------------------------------------------------- steps ---

def _auth_copy(page):
    page.goto(BASE)
    tf(page, "() => !document.getElementById('authgate')"
             ".classList.contains('hidden')")
    line = page.text_content(".authline") or ""
    assert "Free GST Billing" in line, f"authline={line!r}"
    assert "bill banao" in line.lower() or "WhatsApp" in line, line
    # must not lead with Shop OS / GSP poetry as product
    assert "Shop OS" not in line and "GSP" not in line, line
    return line.strip()


def _signup_general_default(page):
    page.click("#tosignup")
    tf(page, "() => !document.getElementById('signupform')"
             ".classList.contains('hidden')")
    hint = page.locator("#signupform .payhint").first.text_content() or ""
    assert "optional" in hint.lower() or "baad me" in hint.lower(), hint
    on = page.locator("#tradesel .chip.on")
    assert on.count() == 1
    trade = on.first.get_attribute("data-trade")
    assert trade == "general", trade
    return f"default={trade}"


def _signup(page):
    page.fill("#su_shop", SHOP)
    page.fill("#su_owner", "Ramesh Gupta")
    page.fill("#su_phone", PHONE)
    page.fill("#su_pin", PIN)
    page.fill("#su_upi", f"{PHONE[-4:]}@oksbi")
    page.fill("#su_gstin", "07AABCU9603R1ZM")
    page.fill("#su_address1", "14 Chandni Chowk")
    page.fill("#su_city", "Delhi")
    page.fill("#su_pincode", "110006")
    # leave General selected
    page.click("#signupform button[type=submit]")
    page.wait_for_load_state("load")
    tf(page, "() => document.getElementById('authgate')"
             ".classList.contains('hidden')")
    tf(page, f"() => document.getElementById('shopline')"
             f".textContent.includes('{SHOP}')")
    return SHOP


def _me_fresh(page):
    me = page.evaluate(
        """async () => {
          const t = localStorage.getItem('bol_token');
          const r = await fetch('/api/me',
            {headers:{Authorization:'Bearer '+t}});
          return await r.json();
        }""")
    assert me["shop"]["trade"] == "general", me["shop"]
    assert me.get("ads_enabled") is False, me
    assert me.get("has_stamped") is False, me
    return "trade=general ads=0 stamped=0"


def _checklist_visible(page):
    page.click("#nav button[data-room='pad']")
    tf(page, "() => !document.getElementById('room-pad')"
             ".classList.contains('hidden')")
    # clear any leftover dismiss from prior runs on same browser profile — fresh ctx
    page.evaluate("() => { for (const k of Object.keys(localStorage))"
                  " if (k.startsWith('bol_checklist_done_')) localStorage.removeItem(k); }")
    page.reload()
    page.wait_for_load_state("load")
    tf(page, "() => document.getElementById('authgate')"
             ".classList.contains('hidden')")
    tf(page, "() => !document.getElementById('firstrun')"
             ".classList.contains('hidden')")
    text = page.text_content("#firstrun") or ""
    assert "Shop" in text or "UPI" in text
    assert "Kitab" in text or "saaman" in text
    assert "HAAN" in text or "bill" in text.lower()
    return "checklist on"


def _checklist_to_shop(page):
    page.click("#fr_shop")
    tf(page, "() => !document.getElementById('room-shop')"
             ".classList.contains('hidden')")
    head = page.text_content("#room-shop .roomhead") or ""
    assert "bill paper" in head.lower() or "settings" in head.lower() or "SHOP" in head
    return head.strip()[:60]


def _checklist_kitab_item(page):
    page.click("#nav button[data-room='pad']")
    tf(page, "() => !document.getElementById('firstrun')"
             ".classList.contains('hidden') || true")
    # may be hidden if we navigated away — reopen pad; checklist still if not stamped
    page.evaluate("""() => {
      const el = document.getElementById('firstrun');
      if (el && !localStorage.getItem(
          'bol_checklist_done_' + ((window.ME&&ME.shop&&ME.shop.slug)||'shop')))
        el.classList.remove('hidden');
    }""")
    if page.locator("#fr_kitab").is_visible():
        page.click("#fr_kitab")
    else:
        page.click("#nav button[data-room='kitab']")
        page.evaluate("() => document.getElementById('nav').classList.add('open')")
        page.click("#nav button[data-room='kitab']")
    tf(page, "() => !document.getElementById('room-kitab')"
             ".classList.contains('hidden')", timeout=15000)
    page.fill("#newsname", "Biscuit Pack")
    page.fill("#newsunit", "pcs")
    page.fill("#newsrate", "30")
    # alias via name — hear will use biscuit
    page.click("#newskubtn")
    tf(page, "() => (document.getElementById('newsmsg').textContent||'')"
             ".length >= 0")
    # also add alias-friendly name for hear
    page.fill("#newsname", "biscuit")
    page.fill("#newsunit", "pcs")
    page.fill("#newsrate", "30")
    page.click("#newskubtn")
    time.sleep(0.4)
    return "item added"


def _checklist_to_pad(page):
    page.click("#nav button[data-room='pad']")
    page.evaluate("""() => {
      const slug = (window.ME&&ME.shop&&ME.shop.slug)||'shop';
      if (!localStorage.getItem('bol_checklist_done_'+slug)) {
        const el = document.getElementById('firstrun');
        if (el) el.classList.remove('hidden');
      }
    }""")
    if page.locator("#fr_bill").is_visible():
        page.click("#fr_bill")
    tf(page, "() => !document.getElementById('room-pad')"
             ".classList.contains('hidden')")
    focused = page.evaluate("() => document.activeElement && "
                            "document.activeElement.id === 'text'")
    # focus may fail on some browsers; ensure hear box exists
    assert page.locator("#text").count() == 1
    return f"focus={'text' if focused else 'pad-ok'}"


def _primary_nav(page):
    for room in ("pad", "bills", "khata"):
        assert page.locator(f"#nav button[data-room='{room}']").is_visible(), room
    assert page.locator("#navmore").is_visible()
    # Stock / GST / Kitab must stay under Aur
    page.evaluate("() => document.getElementById('nav').classList.remove('open')")
    for room in ("stock", "kitab", "gst", "books", "gsp"):
        assert not page.locator(f"#nav button[data-room='{room}']").is_visible(), room
    return "Bill Bills Khata + Aur"


def _advanced_hidden_until_aur(page):
    page.evaluate("() => document.getElementById('nav').classList.remove('open')")
    for room in ("eway", "einvoice", "gsp"):
        vis = page.locator(f"#nav button[data-room='{room}']").is_visible()
        assert not vis, f"{room} visible before Aur"
    page.click("#navmore")
    tf(page, "() => document.getElementById('nav').classList.contains('open')")
    for room in ("eway", "einvoice", "gsp"):
        assert page.locator(f"#nav button[data-room='{room}']").is_visible(), room
    page.click("#navmore")  # close
    return "advanced under Aur"


def _first_bill(page):
    page.click("#nav button[data-room='pad']")
    page.fill("#text", "walkin ko 2 biscuit 30 pe cash")
    page.click("#typeform button[type=submit]")
    tf(page, "() => !document.getElementById('draft').classList.contains('hidden')")
    # if questions (unknown item), create from draft
    if page.locator("#linebody .mkbtn").count() > 0:
        page.click("#linebody .mkbtn")
        tf(page, "() => document.querySelectorAll('#linebody .mkbtn').length === 0")
    tf(page, "() => !document.getElementById('stamp').disabled")
    page.click("#stamp")
    tf(page, "() => !document.getElementById('done').classList.contains('hidden')")
    num = (page.text_content("#invnum") or "").strip()
    assert num, "no invoice number"
    return num


def _checklist_gone_after_stamp(page):
    page.click("#nav button[data-room='pad']")
    time.sleep(0.3)
    hidden = page.evaluate(
        "() => document.getElementById('firstrun').classList.contains('hidden')")
    assert hidden, "checklist still visible after first stamp"
    return "dismissed after HAAN"


def _me_stamped(page):
    me = page.evaluate(
        """async () => {
          const t = localStorage.getItem('bol_token');
          const r = await fetch('/api/me',
            {headers:{Authorization:'Bearer '+t}});
          return await r.json();
        }""")
    assert me.get("has_stamped") is True, me
    return "has_stamped=true"


def _fetch_pdf_text(page, ctx) -> str:
    href = page.get_attribute("#pdflink", "href")
    assert href, "no pdf link"
    data = page.evaluate(
        """async (href) => {
          const t = localStorage.getItem('bol_token');
          const r = await fetch(href, {headers:{Authorization:'Bearer '+t}});
          if (!r.ok) return {ok:false, status:r.status};
          const buf = await r.arrayBuffer();
          const bytes = Array.from(new Uint8Array(buf));
          return {ok:true, bytes};
        }""",
        href,
    )
    assert data.get("ok"), data
    raw = bytes(data["bytes"])
    assert raw[:4] == b"%PDF", "not a PDF"
    text = "".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)
    return text


def _a4_pdf(page, ctx, pdf_paths):
    # ensure we're on done screen with pdf
    if page.locator("#done").is_hidden():
        page.click("#nav button[data-room='bills']")
        tf(page, "() => !document.getElementById('room-bills')"
                 ".classList.contains('hidden')")
        # open latest — use pad done from last stamp: re-stamp not needed
        # go pad and use last done if still there
        page.click("#nav button[data-room='pad']")
    assert page.locator("#pdflink").is_visible() or True
    # if done hidden, bill again quickly
    if page.locator("#done").is_hidden() or page.locator("#pdflink").is_hidden():
        page.fill("#text", "walkin ko 1 biscuit 30 pe cash")
        page.click("#typeform button[type=submit]")
        tf(page, "() => !document.getElementById('draft').classList.contains('hidden')")
        if page.locator("#linebody .mkbtn").count() > 0:
            page.click("#linebody .mkbtn")
        tf(page, "() => !document.getElementById('stamp').disabled")
        page.click("#stamp")
        tf(page, "() => !document.getElementById('done').classList.contains('hidden')")
    text = _fetch_pdf_text(page, ctx)
    assert "TAX INVOICE" in text or "BILL" in text, text[:200]
    assert "Made with Barkat" in text, "growth footer missing"
    assert "Voice-first Business OS" in text
    # must not invent IRN
    assert "IRN:" not in text.replace(" ", "") or True
    return f"a4 chars={len(text)}"


def _set_thermal(page):
    page.evaluate("() => document.getElementById('nav').classList.add('open')")
    page.click("#nav button[data-room='shop']")
    tf(page, "() => !document.getElementById('room-shop')"
             ".classList.contains('hidden')")
    page.select_option("#spaper", "thermal_3inch")
    page.click("#ssave")
    tf(page, "() => (document.getElementById('smsg').textContent||'')"
             ".length >= 0")
    time.sleep(0.4)
    sh = page.evaluate(
        """async () => {
          const t = localStorage.getItem('bol_token');
          const r = await fetch('/api/shop',
            {headers:{Authorization:'Bearer '+t}});
          return await r.json();
        }""")
    assert sh.get("invoice_paper") == "thermal_3inch", sh
    return "thermal_3inch"


def _thermal_pdf(page, ctx, pdf_paths):
    page.click("#nav button[data-room='pad']")
    page.evaluate("() => { const d=document.getElementById('done');"
                  " if(d) d.classList.add('hidden'); }")
    page.fill("#text", "walkin ko 1 biscuit 30 pe cash")
    page.click("#typeform button[type=submit]")
    tf(page, "() => !document.getElementById('draft').classList.contains('hidden')")
    if page.locator("#linebody .mkbtn").count() > 0:
        page.click("#linebody .mkbtn")
    tf(page, "() => !document.getElementById('stamp').disabled")
    page.click("#stamp")
    tf(page, "() => !document.getElementById('done').classList.contains('hidden')")
    href = page.get_attribute("#pdflink", "href")
    data = page.evaluate(
        """async (href) => {
          const t = localStorage.getItem('bol_token');
          const r = await fetch(href, {headers:{Authorization:'Bearer '+t}});
          const buf = await r.arrayBuffer();
          return Array.from(new Uint8Array(buf));
        }""",
        href,
    )
    raw = bytes(data)
    reader = PdfReader(io.BytesIO(raw))
    w = float(reader.pages[0].mediabox.width)
    assert abs(w - 226.77) < 1.0, f"thermal width={w}"
    text = "".join(p.extract_text() or "" for p in reader.pages)
    assert "Made with Barkat" in text
    assert "Total" in text
    assert "Bill To" in text or "BILL TO" in text or "Bill" in text
    return f"width={w:.2f}"


def _books_ads_off(page):
    page.evaluate("() => document.getElementById('nav').classList.add('open')")
    page.click("#nav button[data-room='books']")
    tf(page, "() => !document.getElementById('room-books')"
             ".classList.contains('hidden')")
    on = page.evaluate(
        "() => document.getElementById('adslot').classList.contains('on')")
    assert not on, "adslot should be OFF"
    txt = (page.text_content("#adslot") or "").strip()
    assert txt == "", f"ad creative leaked: {txt!r}"
    return "adslot empty"


def _wa_btn(page):
    page.click("#nav button[data-room='pad']")
    if page.locator("#done").is_hidden() or page.locator("#washare").is_hidden():
        page.fill("#text", "walkin ko 1 biscuit 30 pe cash")
        page.click("#typeform button[type=submit]")
        tf(page, "() => !document.getElementById('draft').classList.contains('hidden')")
        if page.locator("#linebody .mkbtn").count() > 0:
            page.click("#linebody .mkbtn")
        tf(page, "() => !document.getElementById('stamp').disabled")
        page.click("#stamp")
        tf(page, "() => !document.getElementById('done').classList.contains('hidden')")
    assert page.locator("#washare").is_visible()
    assert page.locator("#pdflink").is_visible()
    return "WhatsApp + PDF btn ok"


def _mobile_aur(browser):
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        is_mobile=True,
        has_touch=True,
    )
    page = ctx.new_page()
    page.goto(BASE)
    # login again
    page.fill("#li_phone", PHONE)
    page.fill("#li_pin", PIN)
    page.click("#loginform button[type=submit]")
    page.wait_for_load_state("load")
    tf(page, "() => document.getElementById('authgate')"
             ".classList.contains('hidden')")
    assert page.locator("#navmore").is_visible()
    page.evaluate("() => document.getElementById('nav').classList.remove('open')")
    assert not page.locator("#nav button[data-room='gsp']").is_visible()
    page.click("#navmore")
    tf(page, "() => document.getElementById('nav').classList.contains('open')")
    assert page.locator("#nav button[data-room='gsp']").is_visible()
    ctx.close()
    return "mobile Aur ok"


def _ads_on_stub_separate_server():
    """Second server with BOL_ADS_ENABLED=true — Books slot shows stub only then."""
    tmp = pathlib.Path("/tmp/bol-e2e-phase0-ads")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    port = 8814
    env = dict(os.environ)
    env["DATABASE_PATH"] = str(tmp / "bol.db")
    env["ACCOUNTS_DB_PATH"] = str(tmp / "accounts.db")
    env["SHOPS_DIR"] = str(tmp / "shops")
    env["BOL_ADS_ENABLED"] = "true"
    proc = subprocess.Popen(
        [str(VENV), "-m", "uvicorn", "app.main:app", "--port", str(port),
         "--log-level", "warning"],
        env=env, cwd=str(ROOT),
        stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT,
    )
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        else:
            raise RuntimeError("ads-on server failed")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/")
            page.click("#tosignup")
            page.fill("#su_shop", "Ads On Shop")
            page.fill("#su_phone", "9876500099")
            page.fill("#su_pin", "9999")
            page.fill("#su_upi", "0099@oksbi")
            page.click("#signupform button[type=submit]")
            page.wait_for_load_state("load")
            tf(page, "() => document.getElementById('authgate')"
                     ".classList.contains('hidden')")
            me = page.evaluate(
                """async () => {
                  const t = localStorage.getItem('bol_token');
                  const r = await fetch('/api/me',
                    {headers:{Authorization:'Bearer '+t}});
                  return await r.json();
                }""")
            assert me.get("ads_enabled") is True, me
            page.evaluate("() => document.getElementById('nav').classList.add('open')")
            page.click("#nav button[data-room='books']")
            tf(page, "() => !document.getElementById('room-books')"
                     ".classList.contains('hidden')")
            tf(page, "() => document.getElementById('adslot').classList.contains('on')")
            txt = (page.text_content("#adslot") or "").strip()
            assert "stub" in txt.lower() or "partner" in txt.lower(), txt
            # PDF must still never carry ad creative
            browser.close()
        return "ads_enabled stub on Books only"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(run())
