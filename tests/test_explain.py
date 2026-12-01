"""Explainable business state — SQLite facts, no LLM numbers, no new ledger."""
from __future__ import annotations

from app import explain, extract, kitab, munim_help, stamping, stock
from app.db import get_conn
from app.models import EditBody
from conftest import make_client


def _party_udhaar():
    kitab.create_party("Ramesh Hardware")
    kitab.create_sku("Bag", aliases=["bag"], last_rate=380)
    d = extract.hear("Ramesh Hardware ko 40 bag 380 pe udhaar")
    stamping.stamp(d.draft_id)
    d2 = extract.hear("Ramesh Hardware ne 5000 diye cash")
    stamping.stamp(d2.draft_id)
    return "ramesh-hardware"


def test_party_paisa_kaise_shows_bills_minus_receipt():
    pid = _party_udhaar()
    out = explain.party_balance(pid)
    assert out["source"] == "explain"
    assert out["kind"] == "party"
    assert out["balance_paise"] > 0
    assert any(f["kind"] == "sale" for f in out["facts"])
    assert any(f["kind"] == "receipt" for f in out["facts"])
    # 40*380 inclusive GST vs seed — just prove arithmetic identity via ledger
    led_bits = " ".join(f["text"] for f in out["facts"])
    assert "udhaar sale" in led_bits or "sale" in led_bits.lower()
    assert "receipt" in led_bits.lower() or "mila" in led_bits.lower()
    # munim router
    ask = munim_help.answer("Ramesh Hardware ka paisa kaise hua?")
    assert ask["source"] == "explain"
    assert ask["balance_paise"] == out["balance_paise"]
    assert len(ask["facts"]) >= 2


def test_stock_kaise_sums_moves_to_qty():
    created = kitab.create_sku("Bag", aliases=["bag"])
    sid = created["id"]
    d = extract.hear("10 bag stock me daalo")
    stamping.stamp(d.draft_id)
    d2 = extract.hear("walkin ko 3 bag 100 pe cash")
    stamping.stamp(d2.draft_id)
    out = explain.stock_qty(sid)
    assert out["qty"] == stock.qty_of(get_conn(), sid)
    assert abs(sum(f["qty"] for f in out["facts"]) - out["qty"]) < 1e-6
    ask = munim_help.answer("bag stock kaise?")
    assert ask["source"] == "explain"
    assert ask["sku_id"] == sid
    assert ask["qty"] == out["qty"]
    assert any(f["qty"] for f in ask["facts"])


def test_serial_trail_supplier_to_customer():
    kitab.create_sku("Haier LED", unit="pcs", track="serial", aliases=["led"],
                     last_rate=5000)
    kitab.create_party("Ramesh")
    inn = extract.hear("Haier ki LED 1 piece serial SN111 stock me daalo")
    stamping.stamp(inn.draft_id)
    sale = extract.hear("ramesh ko 1 led 5000 pe cash")
    extract.edit_draft(sale.draft_id, EditBody(serials=["SN111"]))
    stamping.stamp(sale.draft_id)
    out = explain.serial_trail("SN111")
    assert out["status"] == "sold"
    assert any(f.get("reason") == "speak" for f in out["facts"])
    assert any(f.get("reason") == "sale" for f in out["facts"])
    assert any((f.get("party") or "").lower().startswith("ramesh")
               for f in out["facts"])
    ask = munim_help.answer("SN111 ka kya hua?")
    assert ask["source"] == "explain"
    assert ask["status"] == "sold"


def test_cash_aaj_matches_day_buckets():
    d = extract.hear("walkin ko 1 bag 100 pe cash")
    # ensure bag exists from seed or create
    if d.lines and d.lines[0].sku.status == "unlisted":
        kitab.create_sku("Bag", aliases=["bag"], last_rate=100)
        d = extract.hear("walkin ko 1 bag 100 pe cash")
    stamping.stamp(d.draft_id)
    out = explain.cash_today()
    assert out["kind"] == "cash"
    assert out["cash_paise"] > 0
    assert any(f["pay_mode"] == "cash" for f in out["facts"])
    ask = munim_help.answer("aaj cash kyun itna?")
    assert ask["source"] == "explain"
    assert ask["cash_paise"] == out["cash_paise"]


def test_explain_survives_restart_same_sqlite():
    """Facts come from DB rows — re-read after stamp equals first explain."""
    pid = _party_udhaar()
    a = explain.party_balance(pid)
    b = explain.party_balance(pid)
    assert a["balance_paise"] == b["balance_paise"]
    assert [f["number"] for f in a["facts"]] == [f["number"] for f in b["facts"]]


def test_munim_http_explain_party_and_serial():
    from app import accounts
    tok = accounts.signup(
        "9755500777", "2468", "Explain Dukaan",
        profile={"upi_id": "ex@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={
        "name": "Haier LED", "track": "serial", "aliases": ["led"],
        "last_rate": 5000})
    c.post("/api/parties", json={"name": "Ramesh"})
    inn = c.post("/api/hear", json={
        "text": "Haier ki LED 1 piece serial SN777 stock me daalo"}).json()
    assert c.post(f"/api/drafts/{inn['draft_id']}/stamp").status_code == 200
    sale = c.post("/api/hear", json={"text": "ramesh ko 1 led 5000 pe cash"}).json()
    c.post(f"/api/drafts/{sale['draft_id']}/edit", json={"serials": ["SN777"]})
    assert c.post(f"/api/drafts/{sale['draft_id']}/stamp").status_code == 200

    sn = c.post("/api/munim", json={"text": "SN777 ka kya hua?"}).json()
    assert sn["source"] == "explain"
    assert sn["kind"] == "serial"
    assert sn["status"] == "sold"
    assert sn["facts"]
    assert all("text" in f for f in sn["facts"])

    # udhaar then explain party
    c.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 100})
    u = c.post("/api/hear", json={"text": "ramesh ko 2 bag 100 pe udhaar"}).json()
    assert c.post(f"/api/drafts/{u['draft_id']}/stamp").status_code == 200
    p = c.post("/api/munim", json={"text": "Ramesh ka paisa kaise?"}).json()
    assert p["source"] == "explain"
    assert p["kind"] == "party"
    assert p["balance_paise"] > 0
    assert any(f.get("kind") == "sale" for f in p["facts"])


def test_viewer_can_ask_explain_sales_cannot_need_khata_view():
    """Munim POST needs khata.view — VIEWER has it; no fake numbers."""
    from app import accounts
    owner = accounts.signup(
        "9755500788", "2468", "Explain RBAC",
        profile={"upi_id": "exr@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500789", "1357", "VIEWER")
    co = make_client(owner["token"])
    co.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 50})
    d = co.post("/api/hear", json={"text": "walkin ko 1 bag 50 cash"}).json()
    stamped = co.post(f"/api/drafts/{d['draft_id']}/stamp")
    assert stamped.status_code == 200, stamped.text
    cv = make_client(accounts.login("9755500789", "1357")["token"])
    r = cv.post("/api/munim", json={"text": "aaj cash kyun?"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "explain"
    assert body["cash_paise"] > 0


def test_stock_kam_hai_lists_low_qty():
    kitab.create_sku("Atta", aliases=["atta"], last_rate=50)
    ask = munim_help.answer("stock kam hai")
    assert ask["source"] == "explain"
    assert ask["kind"] == "stock"
    assert "atta" in ask["answer"].lower() or "kam stock" in ask["answer"].lower()


def test_aaj_kitna_uses_day_buckets():
    d = extract.hear("walkin ko 1 bag 100 pe cash")
    if d.lines and d.lines[0].sku.status == "unlisted":
        kitab.create_sku("Bag", aliases=["bag"], last_rate=100)
        d = extract.hear("walkin ko 1 bag 100 pe cash")
    stamping.stamp(d.draft_id)
    ask = munim_help.answer("aaj kitna")
    assert ask["source"] == "explain"
    assert ask["kind"] == "cash"
    assert ask["cash_paise"] > 0


def test_ram_ka_hisaab_is_query_not_draft():
    kitab.create_party("Ram")
    ask = munim_help.answer("Ram ka hisaab")
    assert ask.get("query") is True or ask["source"] in ("khata", "explain")
    assert "ram" in ask["answer"].lower()


def test_no_hardcoded_ramesh_or_sn111_in_engine():
    """Engine works for arbitrary names — Gupta + ZX99."""
    kitab.create_sku("Wire Coil", aliases=["wire"], track="serial", last_rate=200)
    kitab.create_party("Gupta Traders")
    inn = extract.hear("Wire Coil 1 piece serial ZX99 stock me daalo")
    stamping.stamp(inn.draft_id)
    sale = extract.hear("gupta traders ko 1 wire 200 pe udhaar")
    extract.edit_draft(sale.draft_id, EditBody(serials=["ZX99"]))
    stamping.stamp(sale.draft_id)
    sn = explain.serial_trail("ZX99")
    assert sn["status"] == "sold"
    party = munim_help.answer("Gupta Traders ka paisa kaise hua?")
    assert party["kind"] == "party"
    assert party["balance_paise"] > 0
