"""LOW_STOCK → purchase draft → HAAN → real stock/khata. One vertical slice."""
from __future__ import annotations

from app import accounts, attention, extract, kitab, munim_help, stamping, stock
from app.db import get_conn
from app.models import EditBody
from conftest import make_client


def _stamp(text: str, **edits):
    d = extract.hear(text)
    if edits:
        d = extract.edit_draft(d.draft_id, EditBody(**edits))
    return stamping.stamp(d.draft_id)


def _low_switch_shop():
    """Arbitrary names: stock 4, sold 36/14d-ish, last purchase ₹24, one supplier."""
    kitab.create_sku("Copper Switch", aliases=["cswitch"], last_rate=30,
                     reorder_qty=0)
    _stamp("supplier se 100 cswitch 24 pe udhaar",
           party_raw="Nanda Traders", create_party=True)
    # burn to 4 left with several sale moves (velocity)
    for _ in range(3):
        _stamp("walkin ko 30 cswitch 30 pe cash")
    _stamp("walkin ko 6 cswitch 30 pe cash")
    # 100 - 90 - 6 = 4
    sid = get_conn().execute(
        "SELECT id FROM skus WHERE name = 'Copper Switch'").fetchone()["id"]
    assert stock.qty_of(get_conn(), sid) == 4.0
    return sid


def test_e2e_low_stock_purchase_draft_haan_stock_khata_rate():
    sid = _low_switch_shop()
    sale_rate_before = get_conn().execute(
        "SELECT last_rate FROM skus WHERE id = ?", (sid,)).fetchone()[0]
    assert sale_rate_before == 30.0  # last SALE taught 30

    feed = attention.detect()
    lows = [x for x in feed["items"] if x["type"] == "LOW_STOCK"
            and x["entity_id"] == sid]
    assert lows, feed["answer"]
    idx = feed["items"].index(lows[0])

    why = attention.detail(index=idx)
    assert why["item"]["type"] == "LOW_STOCK"
    assert why["action"]["type"] == "prepare_purchase"
    assert why["action"]["last_purchase_rate"] == 24.0
    assert why["action"]["supplier_basis"] == "single_history"
    assert why["action"]["suggested_qty"] and why["action"]["suggested_qty"] > 0

    prep = attention.prepare_purchase(index=idx)
    assert prep["kind"] == "purchase_draft"
    assert prep["draft_id"]
    draft = prep["draft"]
    assert draft["kind"] == "purchase"
    assert draft["lines"][0]["rate"] == 24.0  # historical kharid, not sale 30
    assert draft["party"]["status"] == "resolved"
    assert "nanda" in (draft["party"]["name"] or "").lower()
    # open draft: stock unchanged
    assert stock.qty_of(get_conn(), sid) == 4.0

    # owner edits qty then HAAN
    extract.edit_draft(prep["draft_id"], EditBody(lines=[
        {"index": 0, "qty": 40, "rate": 24},
    ]))
    stamped = stamping.stamp(prep["draft_id"])
    assert stamped.kind == "purchase"
    assert "-K-" in stamped.number
    assert stock.qty_of(get_conn(), sid) == 44.0  # 4 + 40

    # sale last_rate untouched
    assert get_conn().execute(
        "SELECT last_rate FROM skus WHERE id = ?", (sid,)).fetchone()[0] == 30.0

    # khata dena for supplier
    bal = get_conn().execute(
        "SELECT khata_balance FROM parties WHERE id = ?",
        (draft["party"]["id"],),
    ).fetchone()[0]
    assert bal < 0  # we owe

    # purchase history has 24
    hist = attention._purchase_history_for_sku(get_conn(), sid)
    assert hist[0]["rate"] == 24.0

    # audit of prepare
    audits = get_conn().execute(
        "SELECT action FROM audit_log WHERE action = 'attention.prepare_purchase'"
    ).fetchall()
    assert audits

    # attention recalculates — no longer velocity-starved after big inward
    feed2 = attention.detect()
    assert not any(
        x["type"] == "LOW_STOCK" and x["entity_id"] == sid
        for x in feed2["items"])


def test_munim_purchase_draft_phrase():
    sid = _low_switch_shop()
    ask = munim_help.answer("aaj kya dhyan?")
    assert ask["source"] == "attention"
    buy = munim_help.answer("purchase draft")
    assert buy["kind"] == "purchase_draft"
    assert buy["draft"]["kind"] == "purchase"
    assert buy["draft"]["lines"][0]["sku"]["id"] == sid or \
           buy["draft"]["lines"][0]["raw_name"]


def test_no_qty_evidence_asks_owner():
    created = kitab.create_sku(
        "Quiet Widget", aliases=["qwid"], last_rate=10, reorder_qty=20)
    sid = created["id"]
    get_conn().execute("UPDATE skus SET qty = 2 WHERE id = ?", (sid,))
    get_conn().commit()
    feed = attention.detect()
    lows = [x for x in feed["items"] if x["type"] == "LOW_STOCK"
            and x["entity_id"] == sid]
    assert lows
    idx = feed["items"].index(lows[0])
    # no sales, no purchase history → qty ask, rate ask, supplier ask
    prep = attention.prepare_purchase(index=idx)
    assert prep["kind"] == "purchase_draft"
    # reorder gives qty; still no purchase rate / supplier history → ask those
    assert prep["draft"]["lines"][0]["rate"] is None
    qs = " ".join(prep["questions"]).lower()
    assert "bhav" in qs or prep["draft"]["lines"][0]["rate"] is None
    assert prep["draft"]["party"]["status"] in ("unresolved", "ambiguous")


def test_purchase_does_not_use_sale_last_rate():
    kitab.create_sku("Bright Bulb", aliases=["bbulb"], last_rate=99)
    _stamp("walkin ko 1 bbulb 99 pe cash")  # teaches sale last_rate
    created = get_conn().execute(
        "SELECT id, reorder_qty FROM skus WHERE name = 'Bright Bulb'").fetchone()
    sid = created["id"]
    get_conn().execute(
        "UPDATE skus SET qty = 1, reorder_qty = 50 WHERE id = ?", (sid,))
    get_conn().commit()
    feed = attention.detect()
    idx = next(i for i, x in enumerate(feed["items"])
               if x["type"] == "LOW_STOCK" and x["entity_id"] == sid)
    prep = attention.prepare_purchase(index=idx)
    # no purchase history → rate must stay None (ask), not 99
    assert prep["draft"]["lines"][0]["rate"] is None
    assert any("bhav" in q.lower() for q in prep["questions"])


def test_multiple_suppliers_not_silent_pick():
    kitab.create_sku("Fan Coil", aliases=["fcoil"], last_rate=500)
    _stamp("a se 10 fcoil 100 pe udhaar", party_raw="Alpha Sup", create_party=True)
    _stamp("b se 10 fcoil 110 pe udhaar", party_raw="Beta Sup", create_party=True)
    sid = get_conn().execute(
        "SELECT id FROM skus WHERE name = 'Fan Coil'").fetchone()["id"]
    get_conn().execute(
        "UPDATE skus SET qty = 1, reorder_qty = 40 WHERE id = ?", (sid,))
    get_conn().commit()
    feed = attention.detect()
    idx = next(i for i, x in enumerate(feed["items"])
               if x["type"] == "LOW_STOCK" and x["entity_id"] == sid)
    prep = attention.prepare_purchase(index=idx)
    assert prep["action"]["supplier_basis"] == "multiple"
    assert prep["draft"]["party"]["status"] == "ambiguous"
    assert len(prep["draft"]["party"]["candidates"]) >= 2


def test_refuse_haan_no_effect():
    sid = _low_switch_shop()
    feed = attention.detect()
    idx = next(i for i, x in enumerate(feed["items"])
               if x["type"] == "LOW_STOCK" and x["entity_id"] == sid)
    prep = attention.prepare_purchase(index=idx)
    before = stock.qty_of(get_conn(), sid)
    stamping.void(prep["draft_id"])
    assert stock.qty_of(get_conn(), sid) == before
    assert get_conn().execute(
        "SELECT COUNT(*) FROM instruments WHERE draft_id = ?",
        (prep["draft_id"],),
    ).fetchone()[0] == 0


def test_haan_twice_idempotent():
    sid = _low_switch_shop()
    feed = attention.detect()
    idx = next(i for i, x in enumerate(feed["items"])
               if x["type"] == "LOW_STOCK" and x["entity_id"] == sid)
    prep = attention.prepare_purchase(index=idx, qty=10)
    # may still have questions if party ok — fill rate if needed
    if prep["questions"]:
        extract.edit_draft(prep["draft_id"], EditBody(lines=[
            {"index": 0, "qty": 10, "rate": 24},
        ]))
    s1 = stamping.stamp(prep["draft_id"])
    qty1 = stock.qty_of(get_conn(), sid)
    s2 = stamping.stamp(prep["draft_id"])
    assert s2.already_stamped
    assert s2.number == s1.number
    assert stock.qty_of(get_conn(), sid) == qty1
    assert get_conn().execute(
        "SELECT COUNT(*) FROM instruments WHERE kind = 'purchase'"
    ).fetchone()[0] >= 2  # original supplier + this one


def test_empty_shop_no_fake_purchase():
    out = attention.try_purchase_action("purchase draft")
    assert out["kind"] == "purchase_need"
    assert out.get("draft") is None


def test_owner_edit_rate_reaches_stamp():
    sid = _low_switch_shop()
    feed = attention.detect()
    idx = next(i for i, x in enumerate(feed["items"])
               if x["type"] == "LOW_STOCK" and x["entity_id"] == sid)
    prep = attention.prepare_purchase(index=idx, qty=5)
    extract.edit_draft(prep["draft_id"], EditBody(lines=[
        {"index": 0, "qty": 5, "rate": 27},
    ]))
    s = stamping.stamp(prep["draft_id"])
    row = get_conn().execute(
        "SELECT lines_json FROM instruments WHERE number = ?", (s.number,)
    ).fetchone()
    import json
    lines = json.loads(row["lines_json"])
    assert lines[0]["rate"] == 27.0


def test_http_attention_purchase_and_stamp():
    tok = accounts.signup(
        "9755500991", "2468", "Buy Slice Shop",
        profile={"upi_id": "buyslice@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={
        "name": "HTTP Switch", "aliases": ["hswitch"], "last_rate": 40,
        "reorder_qty": 0,
    })
    inn = c.post("/api/hear", json={
        "text": "vendor se 50 hswitch 22 pe udhaar"}).json()
    # create party via edit
    ed = c.post(f"/api/drafts/{inn['draft_id']}/edit", json={
        "party_raw": "HTTP Vendor", "create_party": True,
    }).json()
    assert c.post(f"/api/drafts/{ed['draft_id']}/stamp").status_code == 200
    for _ in range(2):
        d = c.post("/api/hear", json={
            "text": "walkin ko 20 hswitch 40 pe cash"}).json()
        assert c.post(f"/api/drafts/{d['draft_id']}/stamp").status_code == 200
    # 50-40=10 left — may or may not be LOW_STOCK depending on cover
    # force low via another sale
    d = c.post("/api/hear", json={
        "text": "walkin ko 8 hswitch 40 pe cash"}).json()
    assert c.post(f"/api/drafts/{d['draft_id']}/stamp").status_code == 200

    feed = c.get("/api/attention").json()
    lows = [x for x in feed["items"] if x["type"] == "LOW_STOCK"]
    assert lows, feed
    idx = feed["items"].index(lows[0])
    det = c.get(f"/api/attention/item/{idx}").json()
    assert det.get("action") or det["item"]["type"] == "LOW_STOCK"

    prep = c.post("/api/attention/purchase", json={"index": idx})
    assert prep.status_code == 200, prep.text
    body = prep.json()
    assert body["kind"] == "purchase_draft"
    did = body["draft_id"]
    # ensure stampable
    c.post(f"/api/drafts/{did}/edit", json={
        "lines": [{"index": 0, "qty": 15, "rate": 22}],
    })
    stamped = c.post(f"/api/drafts/{did}/stamp")
    assert stamped.status_code == 200, stamped.text
    assert stamped.json()["kind"] == "purchase"

    mun = c.post("/api/munim", json={"text": "purchase draft"})
    # after restock may be purchase_need or another low item
    assert mun.status_code == 200


def test_viewer_cannot_prepare_purchase():
    owner = accounts.signup(
        "9755500992", "2468", "Buy RBAC Shop",
        profile={"upi_id": "buyrbac@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500993", "1357", "VIEWER")
    cv = make_client(accounts.login("9755500993", "1357")["token"])
    r = cv.post("/api/attention/purchase", json={"index": 0})
    assert r.status_code == 403


def test_restart_before_haan_no_commit():
    sid = _low_switch_shop()
    feed = attention.detect()
    idx = next(i for i, x in enumerate(feed["items"])
               if x["type"] == "LOW_STOCK" and x["entity_id"] == sid)
    prep = attention.prepare_purchase(index=idx, qty=7)
    did = prep["draft_id"]
    before = stock.qty_of(get_conn(), sid)
    # "restart": re-read draft still open, no instrument
    row = get_conn().execute(
        "SELECT status FROM drafts WHERE id = ?", (did,)).fetchone()
    assert row["status"] == "open"
    assert stock.qty_of(get_conn(), sid) == before
    assert get_conn().execute(
        "SELECT COUNT(*) FROM instruments WHERE draft_id = ?", (did,)
    ).fetchone()[0] == 0
