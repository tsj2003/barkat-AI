"""Launch-day production check — every Bol feature through a REAL browser.

Boots an isolated server (tmp books), drives headless Chromium through the
whole counter like a dukaandar would: signup -> bol -> sawaal -> seekho ->
HAAN -> PDF/QR -> WhatsApp -> khata -> dibiya -> GST -> doosri dukaan ->
mobile viewport. Prints a numbered PASS/FAIL checklist; exit 1 on any fail.

Run:  .venv/bin/python scripts/e2e_check.py
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

PORT = 8811
BASE = f"http://127.0.0.1:{PORT}"
TMP = pathlib.Path("/tmp/bol-e2e")
VENV = pathlib.Path(__file__).resolve().parent.parent / ".venv" / "bin" / "python"
ROOT = pathlib.Path(__file__).resolve().parent.parent

P1, P2, PIN = "9811199999", "9811199998", "2468"

results: list[tuple[str, bool, str]] = []


def check(name: str, fn):
    try:
        detail = fn()
        results.append((name, True, detail or ""))
        print(f"  ✅ {name}" + (f"  — {detail}" if detail else ""))
    except Exception as e:                                   # noqa: BLE001
        results.append((name, False, str(e)))
        print(f"  ❌ {name}  — {e}")


def boot_server() -> subprocess.Popen:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    env = dict(os.environ)
    env["DATABASE_PATH"] = str(TMP / "bol.db")
    env["ACCOUNTS_DB_PATH"] = str(TMP / "accounts.db")
    env["SHOPS_DIR"] = str(TMP / "shops")
    proc = subprocess.Popen(
        [str(VENV), "-m", "uvicorn", "app.main:app", "--port", str(PORT),
         "--log-level", "warning"],
        env=env, cwd=str(ROOT),
        stdout=open(TMP / "server.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{BASE}/api/ping", timeout=1)
            return proc
        except Exception:                                    # noqa: BLE001
            time.sleep(0.5)
    raise RuntimeError("server boot nahi hua — "
                       + (TMP / "server.log").read_text()[-500:])


def tf(page, expr: str, timeout: int = 9000):
    """Wait for a JS condition on the page."""
    page.wait_for_function(expr, timeout=timeout)


def run() -> int:
    server = boot_server()
    pdf1 = {"url": "", "slug": ""}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            page = ctx.new_page()
            page.on("dialog", lambda d: d.accept())

            check("01 gate: bina login kuch nahi khulta",
                  lambda: (page.goto(BASE), _gate_visible(page)))
            check("02 login: galat PIN par imaandaar error",
                  lambda: _wrong_pin(page))
            check("03 signup: nayi dukaan khud banati hai",
                  lambda: _signup(page, P1, PIN, "E2E Kirana Store", "Papa ji"))
            check("04 brand: header me apni dukaan, Junia nahi",
                  lambda: tf(page, "() => document.getElementById('shopline')"
                                  ".textContent.includes('E2E Kirana Store')"))
            check("05 BOLIYE button: dabao to reaction milta hai (pehle marta tha)",
                  lambda: _boliye_responds(page))
            check("06 sauda: type karo -> draft aur sawaal aate hain",
                  lambda: _hear(page, "ramesh ko 40 bag 380 pe udhaar",
                                questions=True))
            check("07 party: '+ naya banao' se Ramesh bana",
                  lambda: _create_party(page, "ramesh"))
            check("08 item: bag ko bhi bana liya (seekh gaya)",
                  lambda: _make_item(page))
            check("09 HAAN: stamp hua, number + khata line aaya",
                  lambda: _stamp(page, "E2E-", contains="",
                                 khata_contains="udhaar"))
            check("10 PDF: token se khulta hai, asli PDF hai",
                  lambda: _pdf_from_done(page, ctx, pdf1))
            check("11 WhatsApp: wa.me popup asli text ke saath",
                  lambda: _whatsapp(page))
            check("12 seekha: dobara bolne par ZERO sawaal (alias yaad)",
                  lambda: (_pad(page), _next(page),
                           _hear(page, "ramesh ko 2 bag 380 cash",
                                 questions=False)))
            check("13 cash sale: khata KO NAHI hilata (aaj ka bug-fix)",
                  lambda: _stamp(page, "E2E-", khata_text_empty=True))
            check("14 receipt: pavti, P-series",
                  lambda: (_next(page),
                           _hear(page, "ramesh ne 5000 diye", questions=False),
                           _stamp(page, "E2E-", contains="-P-")))
            check("15 return: credit note, khata wapas",
                  lambda: (_next(page),
                           _hear(page, "ramesh ka 2 bag vapas", questions=False),
                           _stamp(page, "E2E-", khata_contains="wapas")))
            check("16 purchase: mill se udhaar, K-series",
                  lambda: (_next(page),
                           _hear(page, "mill se 100 bag 350 pe udhaar",
                                 questions=True),
                           _create_party(page, "mill"),
                           _stamp(page, "E2E-", contains="-K-")))
            check("17 contra: bank mein dala, na PDF na WhatsApp btn",
                  lambda: (_next(page),
                           _hear(page, "pachas hazaar bank mein dale",
                                 questions=False),
                           _stamp(page, "", contains="-C-", no_paper=True)))
            check("18 bills room: din bhar ke 5 voucher dikhe",
                  lambda: _bills_room(page, 5))
            check("19 khata room: UI aur API ka lena-dena ek jaisa",
                  lambda: _khata_room(page))
            check("20 dibiya: din band, farak likha",
                  lambda: _dibiya_close(page))
            check("21 shop room: UPI + naya prefix save, brand badla",
                  lambda: _shop_room(page))
            check("22 naya bill: naya prefix + QR wala PDF",
                  lambda: (_pad(page), _next(page),
                           _hear(page, "ramesh ko 1 bag 100 cash",
                                 questions=False),
                           _stamp(page, "E2E2-"),
                           _qr_pdf(page, ctx)))
            check("23 GST room: register + CSV dono zinda",
                  lambda: _gst_room(ctx))
            check("24 reload: session yaad hai (token tika)",
                  lambda: _reload_persists(page))
            check("25 void: NAHI dabao to draft gaya, bill nahi bana",
                  lambda: _void_flow(page))
            check("26 logout: darwaza band",
                  lambda: _logout(page))
            check("27 doosri dukaan: apni kitab, paraya PDF 404",
                  lambda: _isolation(page, ctx, pdf1["url"]))
            check("28 mobile (390px): bottom nav, bada mic, no side-scroll",
                  lambda: _mobile(browser))

            browser.close()
    finally:
        server.terminate()
        if pdf1["slug"]:
            shutil.rmtree(ROOT / "invoices" / pdf1["slug"], ignore_errors=True)
        shutil.rmtree(TMP, ignore_errors=True)

    failed = [r for r in results if not r[1]]
    print(f"\n{'=' * 60}\n{'SAB GREEN' if not failed else 'FAIL'} — "
          f"{len(results) - len(failed)}/{len(results)} pass")
    return 1 if failed else 0


# ---------------------------------------------------------------- steps ---

def _gate_visible(page):
    tf(page, "() => !document.getElementById('authgate')"
             ".classList.contains('hidden')")


def _pad(page):
    page.click("#nav button[data-room='pad']")
    tf(page, "() => !document.getElementById('room-pad')"
             ".classList.contains('hidden')")


def _wrong_pin(page):
    page.fill("#li_phone", P1)
    page.fill("#li_pin", "0000")
    page.click("#loginform button[type=submit]")
    tf(page, "() => document.getElementById('lierr').textContent"
             ".includes('galat')")


def _signup(page, phone, pin, shop, owner=""):
    page.click("#tosignup")
    page.fill("#su_shop", shop)
    page.fill("#su_owner", owner)
    page.fill("#su_phone", phone)
    page.fill("#su_pin", pin)
    page.fill("#su_upi", f"{phone[-4:]}@upi")
    page.fill("#su_gstin", "07AABCU9603R1ZM")
    page.fill("#su_address1", "12 Sadar Bazar")
    page.fill("#su_city", "Delhi")
    page.fill("#su_pincode", "110006")
    page.click("#signupform button[type=submit]")
    page.wait_for_load_state("load")
    tf(page, "() => document.getElementById('authgate')"
             ".classList.contains('hidden')")
    tf(page, f"() => document.getElementById('shopline')"
             f".textContent.includes('{shop}')")


def _boliye_responds(page):
    box = page.locator("#hold").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    try:
        tf(page, "() => document.getElementById('hold').classList.contains('rec')"
                 " || document.getElementById('hearing')"
                 ".textContent.trim().length > 0")
    finally:
        page.mouse.up()
    page.evaluate("() => { if (typeof stopEar === 'function') stopEar(); }")
    tf(page, "() => !document.getElementById('hold').classList.contains('rec')")


def _hear(page, text, questions: bool):
    page.fill("#text", text)
    page.click("#typeform button[type=submit]")
    tf(page, "() => !document.getElementById('draft').classList.contains('hidden')")
    if questions:
        tf(page, "() => document.querySelectorAll('#questions li').length >= 1"
                 " && document.getElementById('stamp').disabled")
    else:
        tf(page, "() => document.querySelectorAll('#questions li').length === 0"
                 " && !document.getElementById('stamp').disabled")


def _create_party(page, raw):
    # party ab hamesha-input hai: naam likho → + naya banao
    page.fill("#partyname", raw)
    page.click("#newparty")
    tf(page, f"() => document.getElementById('partyname').value"
             f".toLowerCase().includes('{raw}')")


def _make_item(page):
    tf(page, "() => document.querySelectorAll('#linebody .mkbtn').length >= 1")
    page.click("#linebody .mkbtn")
    tf(page, "() => document.querySelectorAll('#linebody .mkbtn').length === 0")
    tf(page, "() => document.querySelectorAll('#questions li').length === 0"
             " && !document.getElementById('stamp').disabled")


def _stamp(page, startswith, contains="", khata_contains="",
           khata_text_empty=False, no_paper=False):
    tf(page, "() => !document.getElementById('stamp').disabled")
    page.click("#stamp")
    tf(page, "() => !document.getElementById('done').classList.contains('hidden')")
    num = page.text_content("#invnum").strip()
    if startswith:
        assert num.startswith(startswith), f"{num} ne {startswith} se shuru nahi hua"
    if contains:
        assert contains in num, f"{num} me {contains} nahi"
    if no_paper:
        assert page.locator("#washare").is_hidden(), "WhatsApp btn chhupa nahi"
        assert page.locator("#pdflink").is_hidden(), "PDF link chhupa nahi"
    elif khata_text_empty:
        assert page.text_content("#khatatext").strip() == "", \
            "cash bill par khata line likhi (purana bug)"
    elif khata_contains:
        tf(page, f"() => document.getElementById('khatatext')"
                 f".textContent.includes('{khata_contains}')")
    return num


def _pdf_from_done(page, ctx, pdf1):
    href = page.get_attribute("#pdflink", "href")
    assert href and href.startswith("/invoices/"), f"href: {href}"
    pdf1["url"] = href
    pdf1["slug"] = href.split("/")[2]
    r = ctx.request.get(BASE + href)
    assert r.status == 200, f"PDF fetch {r.status}"
    assert r.body()[:5] == b"%PDF-", "PDF nahi hai"
    assert len(r.body()) > 2000, f"PDF chhota: {len(r.body())}"


def _next(page):
    page.click("#nextbill")
    tf(page, "() => document.getElementById('done').classList.contains('hidden')")


def _whatsapp(page):
    with page.expect_popup() as pop:
        page.click("#washare")
    url = pop.value.url
    # wa.me redirect ho sakta hai api.whatsapp.com par — dono theek
    assert ("wa.me/?text=" in url or "whatsapp.com/send" in url), f"popup: {url}"
    assert "Bill+E2E" in url or "Bill%20E2E" in url or "Bill E2E" in url, \
        f"bill number share me nahi: {url}"


def _bills_room(page, want):
    page.click("#nav button[data-room='bills']")
    tf(page, f"() => document.querySelectorAll('#billlist tr').length >= {want}")


def _khata_room(page):
    page.click("#nav button[data-room='khata']")
    tf(page, "() => document.querySelectorAll('#khatalist tr').length >= 2")
    api = page.evaluate("""async () => {
        const t = localStorage.getItem('bol_token');
        const r = await fetch('/api/khata', {headers:{Authorization:'Bearer '+t}});
        const j = await r.json();
        const fmt = p => { const n = Math.abs(Math.round(p / 100));
            return '₹' + n.toLocaleString('en-IN'); };
        return j.parties.map(p => [p.name,
            p.balance_paise > 0 ? fmt(p.balance_paise) : '',
            p.balance_paise < 0 ? fmt(-p.balance_paise) : '']);
    }""")
    rows = page.evaluate("""() => [...document.querySelectorAll('#khatalist tr')]
        .map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent.trim()))""")
    assert len(rows) == len(api), "row count UI != API"
    for name, lena, dena in api:
        row = next(r for r in rows if r[0] == name)
        assert row[2] == lena and row[3] == dena, \
            f"{name}: UI {row[2]}/{row[3]} != API {lena}/{dena}"
    page.click("#khatalist tr")
    tf(page, "() => document.querySelectorAll('#pdledger tr').length >= 2")


def _dibiya_close(page):
    page.click("#nav button[data-room='dibiya']")
    tf(page, "() => document.getElementById('dbook').textContent.includes('₹')")
    page.fill("#counted", "0")
    page.click("#doclose")
    tf(page, "() => document.getElementById('dcloseresult').textContent"
             ".includes('farak')")


def _shop_room(page):
    page.click("#nav button[data-room='shop']")
    tf(page, "() => document.getElementById('slegal').value.length > 0")
    page.fill("#slegal", "E2E Kirana & General")
    page.fill("#supi", "e2ekirana@upi")
    page.fill("#sprefix", "E2E2")
    page.click("#ssave")
    tf(page, "() => document.getElementById('smsg').textContent.includes('save')")
    tf(page, "() => document.getElementById('shopline').textContent"
             ".includes('E2E Kirana & General')")


def _qr_pdf(page, ctx):
    href = page.get_attribute("#pdflink", "href")
    r = ctx.request.get(BASE + href)
    assert r.status == 200 and r.body()[:5] == b"%PDF-"
    assert len(r.body()) > 5200, \
        f"QR ke bina lagbhag 3KB hota — mila {len(r.body())}"


def _gst_room(ctx):
    page = ctx.pages[0]
    page.click("#nav button[data-room='gst']")
    tf(page, "() => document.querySelectorAll('#gstlist tr').length >= 4")
    href = page.get_attribute("#gstcsv", "href")
    r = ctx.request.get(BASE + href)
    assert r.status == 200 and "csv" in r.headers.get("content-type", "")
    assert b"E2E2-" in r.body() or b"E2E-" in r.body()
    xml_href = page.get_attribute("#caxml", "href")
    assert xml_href and "/api/ca/tally.xml" in xml_href
    xr = ctx.request.get(BASE + xml_href)
    assert xr.status == 200 and b"<ENVELOPE>" in xr.body()
    assert b"<VOUCHER" in xr.body()
    pur = ctx.request.get(BASE + page.get_attribute("#capur", "href"))
    assert pur.status == 200
    assert b"Mill" in pur.body() or b"mill" in pur.body()
    hsn = ctx.request.get(BASE + page.get_attribute("#cahsn", "href"))
    assert hsn.status == 200 and hsn.body().startswith(b"HSN,")


def _reload_persists(page):
    page.reload()
    page.wait_for_load_state("load")
    tf(page, "() => document.getElementById('authgate').classList.contains('hidden')")
    tf(page, "() => document.getElementById('shopline').textContent"
             ".includes('E2E Kirana & General')")


def _void_flow(page):
    _pad(page)
    page.fill("#text", "ramesh ko 5 bag 100 cash")
    page.click("#typeform button[type=submit]")
    tf(page, "() => !document.getElementById('draft').classList.contains('hidden')")
    page.click("#voidbtn")                    # dialog auto-accepted
    tf(page, "() => document.getElementById('draft').classList.contains('hidden')")


def _logout(page):
    page.click("#logout")
    page.wait_for_load_state("load")
    _gate_visible(page)


def _isolation(page, ctx, pdf1_url):
    assert pdf1_url, "pehle bill ka URL nahi mila"
    _signup(page, P2, PIN, "Second Dukaan")
    page.click("#nav button[data-room='khata']")
    tf(page, "() => document.querySelectorAll('#khatalist tr').length === 0")
    tok2 = page.evaluate("() => localStorage.getItem('bol_token')")
    r = ctx.request.get(BASE + pdf1_url,
                        headers={"Authorization": f"Bearer {tok2}"})
    assert r.status == 404, f"doosri dukaan ke token se PDF khula! {r.status}"


def _mobile(browser):
    mctx = browser.new_context(viewport={"width": 390, "height": 844},
                               is_mobile=True, has_touch=True)
    mp = mctx.new_page()
    try:
        mp.goto(BASE)
        tf(mp, "() => !document.getElementById('authgate')"
               ".classList.contains('hidden')")
        mp.fill("#li_phone", P1)
        mp.fill("#li_pin", PIN)
        mp.click("#loginform button[type=submit]")
        tf(mp, "() => document.getElementById('authgate')"
               ".classList.contains('hidden')", timeout=15000)
        tf(mp, "() => !document.getElementById('room-pad')"
               ".classList.contains('hidden')", timeout=15000)
        nav = mp.evaluate("""() => {
            const n = document.querySelector('.nav'),
                r = n.getBoundingClientRect();
            return {fixed: getComputedStyle(n).position === 'fixed',
                    bottom: Math.abs(r.bottom - innerHeight) < 80};
        }""")
        assert nav["fixed"] and nav["bottom"], f"nav fixed-bottom nahi: {nav}"
        hold = mp.locator("#hold").bounding_box()
        assert hold and hold["height"] >= 130, f"mic chhota hai: {hold}"
        # draft kholo: stamp button mobile par poori chaudahni le leta hai?
        mp.fill("#text", "ramesh ko 1 bag 50 cash")
        mp.click("#typeform button[type=submit]")
        tf(mp, "() => !document.getElementById('draft')"
               ".classList.contains('hidden')")
        stamp_w = mp.locator("#stamp").bounding_box()["width"]
        assert stamp_w >= 300, f"stamp poora width nahi leta: {stamp_w}"
        overflow = mp.evaluate(
            "() => document.documentElement.scrollWidth - innerWidth")
        assert overflow <= 2, f"horizontal scroll {overflow}px"
    except Exception:
        mp.screenshot(path="/tmp/bol-mobile-fail.png")
        raise
    finally:
        mctx.close()


if __name__ == "__main__":
    sys.exit(run())
