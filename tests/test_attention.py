"""Aaj dhyan dene layak — deterministic exception engine.

Arbitrary shop names. No hardcoded production lists. Derived from SQLite.
"""
from __future__ import annotations

from datetime import date, timedelta

from app import accounts, attention, extract, kitab, munim_help, stamping, stock
from app.db import get_conn
from app.models import EditBody
from conftest import make_client


def _stamp(text: str, **edits):
    d = extract.hear(text)
    if edits:
        d = extract.edit_draft(d.draft_id, EditBody(**edits))
    return stamping.stamp(d.draft_id)


def _backdate_bill(number: str, days: int):
    old = (date.today() - timedelta(days=days)).isoformat()
    c = get_conn()
    c.execute("UPDATE instruments SET dated = ? WHERE number = ?", (old, number))
    c.commit()


def _types(feed: dict) -> set[str]:
    return {x["type"] for x in feed.get("items") or []}


# ---------------- overdue ----------------


def test_overdue_one_party_arbitrary_name():
    kitab.create_party("Mehta Electricals")
    kitab.create_sku("Copper Wire", aliases=["wire"], last_rate=100)
    s = _stamp("Mehta Electricals ko 10 wire 100 pe udhaar")
    _backdate_bill(s.number, 17)
    feed = attention.detect()
    overs = [x for x in feed["items"] if x["type"] == "OVERDUE"]
    assert len(overs) == 1
    assert overs[0]["entity_name"] == "Mehta Electricals"
    assert overs[0]["metrics"]["oldest_days"] >= 17
    assert overs[0]["severity"] == "MEDIUM"
    assert any("17" in e["text"] or "din" in e["text"]
               for e in overs[0]["evidence"])
    # no "bad payer" language
    blob = (overs[0]["title"] + overs[0]["reason"]).lower()
    assert "bad" not in blob and "risky" not in blob


def test_overdue_multiple_and_none_recent():
    kitab.create_party("Alpha Traders")
    kitab.create_party("Beta Mart")
    kitab.create_sku("Pad Switch", aliases=["pswitch"], last_rate=30)
    a = _stamp("Alpha Traders ko 5 pswitch 30 pe udhaar")
    _backdate_bill(a.number, 40)
    b = _stamp("Beta Mart ko 3 pswitch 30 pe udhaar")
    _backdate_bill(b.number, 12)
    # fresh — under min days, must not alert
    _stamp("Alpha Traders ko 1 pswitch 30 pe udhaar")
    feed = attention.detect()
    overs = [x for x in feed["items"] if x["type"] == "OVERDUE"]
    names = {x["entity_name"] for x in overs}
    assert "Alpha Traders" in names
    assert "Beta Mart" in names
    high = [x for x in overs if x["entity_name"] == "Alpha Traders"][0]
    assert high["severity"] == "HIGH"  # 31+


def test_overdue_no_parties():
    feed = attention.detect()
    assert "OVERDUE" not in _types(feed)


def test_overdue_partial_payment_still_ages():
    kitab.create_party("Chawla Stores")
    kitab.create_sku("Fuse", aliases=["fuse"], last_rate=50)
    s = _stamp("Chawla Stores ko 20 fuse 50 pe udhaar")
    _backdate_bill(s.number, 20)
    _stamp("Chawla Stores ne 200 diye cash")
    feed = attention.detect()
    overs = [x for x in feed["items"] if x["type"] == "OVERDUE"
             and x["entity_name"] == "Chawla Stores"]
    assert len(overs) == 1
    assert overs[0]["metrics"]["outstanding_paise"] > 0
    assert overs[0]["metrics"]["outstanding_paise"] < s.grand_total_paise


def test_recent_udhaar_not_overdue():
    kitab.create_party("Fresh Party Co")
    kitab.create_sku("Clip", aliases=["clip"], last_rate=10)
    _stamp("Fresh Party Co ko 2 clip 10 pe udhaar")
    feed = attention.detect()
    assert not any(
        x["type"] == "OVERDUE" and x["entity_name"] == "Fresh Party Co"
        for x in feed["items"])


# ---------------- low stock ----------------


def test_low_stock_zero_and_velocity():
    created = kitab.create_sku(
        "Neon Tape", aliases=["ntape"], last_rate=20, reorder_qty=0)
    sid = created["id"]
    _stamp("40 ntape stock me daalo")
    # burn most — leave 2; multiple sale moves for velocity
    for _ in range(3):
        _stamp("walkin ko 12 ntape 20 pe cash")
    # qty 4 left if 40-36; do one more to near zero
    _stamp("walkin ko 2 ntape 20 pe cash")
    qty = stock.qty_of(get_conn(), sid)
    assert qty <= 4
    feed = attention.detect()
    lows = [x for x in feed["items"] if x["type"] == "LOW_STOCK"
            and x["entity_id"] == sid]
    assert lows, feed["answer"]
    assert lows[0]["metrics"]["sold_window"] >= 30
    assert any("sale" in e["text"] for e in lows[0]["evidence"])


def test_low_stock_reorder_without_velocity():
    created = kitab.create_sku(
        "Quiet Bolt", aliases=["qbolt"], last_rate=5, reorder_qty=50)
    sid = created["id"]
    _stamp("10 qbolt stock me daalo")
    feed = attention.detect()
    lows = [x for x in feed["items"] if x["type"] == "LOW_STOCK"
            and x["entity_id"] == sid]
    assert lows
    assert lows[0]["severity"] in ("LOW", "MEDIUM", "HIGH")
    assert any("reorder" in e["text"] for e in lows[0]["evidence"])


def test_healthy_stock_no_false_alarm():
    created = kitab.create_sku(
        "Plenty Rope", aliases=["prope"], last_rate=40, reorder_qty=5)
    sid = created["id"]
    _stamp("200 prope stock me daalo")
    _stamp("walkin ko 2 prope 40 pe cash")
    feed = attention.detect()
    assert not any(
        x["type"] == "LOW_STOCK" and x["entity_id"] == sid
        for x in feed["items"])


def test_low_stock_missing_history_reorder_only():
    """No sales — only reorder hit is honest; no invented velocity."""
    created = kitab.create_sku(
        "Shelf Only", aliases=["shelfo"], last_rate=9, reorder_qty=20)
    sid = created["id"]
    get_conn().execute("UPDATE skus SET qty = 5 WHERE id = ?", (sid,))
    get_conn().commit()
    feed = attention.detect()
    lows = [x for x in feed["items"] if x["type"] == "LOW_STOCK"
            and x["entity_id"] == sid]
    assert lows
    assert lows[0]["metrics"]["sold_window"] == 0
    assert "cover" not in (lows[0]["reason"] or "") or "0" in lows[0]["reason"]


# ---------------- rates ----------------


def test_purchase_rate_up():
    kitab.create_sku("Panel LED", aliases=["pled"], last_rate=5000)
    _stamp("supplier se 2 pled 10000 pe udhaar",
           party_raw="Sharma Dist", create_party=True)
    _stamp("Sharma Dist se 2 pled 11000 pe udhaar")
    feed = attention.detect()
    ups = [x for x in feed["items"] if x["type"] == "PURCHASE_RATE_UP"
           and "panel led" in (x.get("entity_name") or "").lower()]
    assert ups, feed["answer"]
    assert ups[0]["metrics"]["pct"] >= 5.0
    assert ups[0]["metrics"]["prev_rate"] == 10000
    assert ups[0]["metrics"]["last_rate"] == 11000


def test_sale_rate_down():
    kitab.create_sku("Door Latch", aliases=["dlatch"], last_rate=100)
    for _ in range(4):
        _stamp("walkin ko 1 dlatch 100 pe cash")
    _stamp("walkin ko 1 dlatch 80 pe cash")
    feed = attention.detect()
    downs = [x for x in feed["items"] if x["type"] == "SALE_RATE_DOWN"
             and "Door Latch" in x["title"]]
    assert downs, feed["answer"]
    assert downs[0]["metrics"]["pct"] <= -10.0


def test_rate_insufficient_history_silent():
    kitab.create_sku("One Shot", aliases=["oshot"], last_rate=50)
    _stamp("walkin ko 1 oshot 50 pe cash")
    feed = attention.detect()
    assert not any(
        x["type"] in ("SALE_RATE_DOWN", "PURCHASE_RATE_UP")
        and "One Shot" in x.get("title", "")
        for x in feed["items"])


def test_normal_sale_rate_no_alert():
    kitab.create_sku("Stable Cap", aliases=["scap"], last_rate=25)
    for r in (25, 26, 24, 25, 25):
        _stamp(f"walkin ko 1 scap {r} pe cash")
    feed = attention.detect()
    assert not any(
        x["type"] == "SALE_RATE_DOWN" and "Stable Cap" in x["title"]
        for x in feed["items"])


# ---------------- overdraw ----------------


def test_overdraw_repeated_attempts():
    kitab.create_sku("Gate Valve", aliases=["gvalve"], last_rate=200)
    _stamp("5 gvalve stock me daalo")
    d1 = extract.hear("walkin ko 20 gvalve 200 pe cash")
    d2 = extract.hear("walkin ko 15 gvalve 200 pe cash")
    d3 = extract.hear("walkin ko 12 gvalve 200 pe cash")
    assert any("Phir bhi becho" in q for q in d1.questions)
    assert any("Phir bhi becho" in q for q in d2.questions)
    assert any("Phir bhi becho" in q for q in d3.questions)
    feed = attention.detect()
    od = [x for x in feed["items"] if x["type"] == "OVERDRAW_ATTEMPT"]
    assert od
    assert od[0]["metrics"]["attempts"] >= 3
    assert od[0]["severity"] == "HIGH"


def test_overdraw_single_warn():
    kitab.create_sku("Pipe Elbow", aliases=["pelbow"], last_rate=40)
    _stamp("3 pelbow stock me daalo")
    d = extract.hear("walkin ko 10 pelbow 40 pe cash")
    assert any("Phir bhi becho" in q for q in d.questions)
    feed = attention.detect()
    od = [x for x in feed["items"] if x["type"] == "OVERDRAW_ATTEMPT"]
    assert od
    assert od[0]["severity"] == "MEDIUM"


def test_allow_overdraw_stamped_low_signal():
    kitab.create_sku("Hose", aliases=["hose"], last_rate=60)
    _stamp("2 hose stock me daalo")
    d = extract.hear("walkin ko 5 hose 60 pe cash")
    extract.edit_draft(d.draft_id, EditBody(allow_overdraw=True))
    stamping.stamp(d.draft_id)
    feed = attention.detect()
    # questions cleared → attempt may be 0; allow_overdraw path still notes
    allowed = [x for x in feed["items"] if x["type"] == "OVERDRAW_ALLOWED"]
    attempts = [x for x in feed["items"] if x["type"] == "OVERDRAW_ATTEMPT"]
    assert allowed or attempts  # at least one honest signal
    if allowed:
        assert allowed[0]["severity"] == "LOW"
        blob = (allowed[0]["title"] + allowed[0]["reason"]).lower()
        assert "staff" not in blob and "chor" not in blob


def test_no_false_overdraw_when_stock_ok():
    kitab.create_sku("Safe Tap", aliases=["stap"], last_rate=70)
    _stamp("50 stap stock me daalo")
    _stamp("walkin ko 2 stap 70 pe cash")
    feed = attention.detect()
    assert "OVERDRAW_ATTEMPT" not in _types(feed)
    assert "OVERDRAW_ALLOWED" not in _types(feed)


# ---------------- voids ----------------


def test_voids_today_neutral_wording():
    kitab.create_sku("Washer", aliases=["washer"], last_rate=15)
    for _ in range(3):
        d = extract.hear("walkin ko 1 washer 15 pe cash")
        stamping.void(d.draft_id)
    feed = attention.detect()
    voids = [x for x in feed["items"] if x["type"] == "VOIDS_TODAY"]
    assert voids
    assert voids[0]["metrics"]["void_count"] >= 3
    blob = (voids[0]["title"] + voids[0]["reason"]).lower()
    assert "staff" not in blob
    assert "galat" not in blob or "pattern" in blob


def test_one_void_no_alert():
    kitab.create_sku("Nut", aliases=["nutx"], last_rate=8)
    d = extract.hear("walkin ko 1 nutx 8 pe cash")
    stamping.void(d.draft_id)
    feed = attention.detect()
    assert "VOIDS_TODAY" not in _types(feed)


# ---------------- general / munim / http ----------------


def test_empty_shop_honest_answer():
    feed = attention.detect()
    assert feed["source"] == "attention"
    assert feed["count"] == 0 or isinstance(feed["items"], list)
    # fresh seed may have reorder=0 and no sales → typically empty
    if feed["count"] == 0:
        assert "nahi mili" in feed["answer"].lower() or "theek" in feed["answer"].lower()


def test_munim_aaj_dhyan_and_kyun():
    kitab.create_party("Orbit Lights")
    kitab.create_sku("Tube", aliases=["tube"], last_rate=120)
    s = _stamp("Orbit Lights ko 5 tube 120 pe udhaar")
    _backdate_bill(s.number, 25)
    ask = munim_help.answer("aaj kya dhyan?")
    assert ask["source"] == "attention"
    assert ask["kind"] == "attention"
    assert ask["count"] >= 1
    why = munim_help.answer("kyun 1")
    assert why["source"] == "attention"
    assert why["kind"] == "attention_detail"
    assert why["item"] is not None
    assert why["item"]["evidence"]


def test_detail_missing_index():
    out = attention.detail(index=99)
    assert out["item"] is None
    assert "nahi mila" in out["answer"].lower()


def test_restart_derived_same_facts():
    """No persistence table — re-detect is identical (restart-safe derivation)."""
    kitab.create_party("Persist Check LLC")
    kitab.create_sku("Relay", aliases=["relay"], last_rate=90)
    s = _stamp("Persist Check LLC ko 4 relay 90 pe udhaar")
    _backdate_bill(s.number, 15)
    a = attention.detect()
    b = attention.detect()
    assert a["count"] == b["count"]
    assert [x["type"] for x in a["items"]] == [x["type"] for x in b["items"]]
    assert [x["entity_name"] for x in a["items"] if x["type"] == "OVERDUE"] == \
           [x["entity_name"] for x in b["items"] if x["type"] == "OVERDUE"]


def test_http_attention_feed_and_detail():
    tok = accounts.signup(
        "9755500881", "2468", "Attention Dukaan",
        profile={"upi_id": "att@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/parties", json={"name": "HTTP Party One"})
    c.post("/api/skus", json={"name": "HTTP Item", "aliases": ["hitem"],
                              "last_rate": 55})
    d = c.post("/api/hear",
               json={"text": "HTTP Party One ko 3 hitem 55 pe udhaar"}).json()
    stamped = c.post(f"/api/drafts/{d['draft_id']}/stamp").json()
    old = (date.today() - timedelta(days=18)).isoformat()
    # book is per-shop; update via API shop's db through hear path —
    # use attention after backdate on current test shop would be wrong book.
    # Stamp on signup shop: doorkeeper switches book. Backdate via SQL on that book.
    from app import accounts as acc
    slug = acc.login("9755500881", "2468")["shop"]["slug"]
    book = acc.book_path(slug)
    import sqlite3
    conn = sqlite3.connect(book)
    conn.execute("UPDATE instruments SET dated = ? WHERE number = ?",
                 (old, stamped["number"]))
    conn.commit()
    conn.close()

    feed = c.get("/api/attention?limit=8")
    assert feed.status_code == 200, feed.text
    body = feed.json()
    assert body["source"] == "attention"
    assert body["count"] >= 1
    assert any(x["type"] == "OVERDUE" for x in body["items"])

    det = c.get("/api/attention/item/0")
    assert det.status_code == 200
    assert det.json()["item"]["evidence"]

    mun = c.post("/api/munim", json={"text": "aaj kya dhyan?"})
    assert mun.status_code == 200
    assert mun.json()["source"] == "attention"


def test_http_attention_requires_login():
    c = make_client()
    assert c.get("/api/attention").status_code == 401


def test_viewer_can_read_attention_via_munim():
    owner = accounts.signup(
        "9755500882", "2468", "Att RBAC Shop",
        profile={"upi_id": "attrbac@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500883", "1357", "VIEWER")
    cv = make_client(accounts.login("9755500883", "1357")["token"])
    r = cv.get("/api/attention")
    assert r.status_code == 200
    m = cv.post("/api/munim", json={"text": "aaj kya dhyan?"})
    assert m.status_code == 200
    assert m.json()["source"] == "attention"


def test_ca_without_khata_view_blocked_on_munim():
    owner = accounts.signup(
        "9755500884", "2468", "Att CA Shop",
        profile={"upi_id": "attca@upi"},
    )
    slug = owner["shop"]["slug"]
    accounts.invite(owner["phone"], slug, "9755500885", "1357", "CA")
    ca = make_client(accounts.login("9755500885", "1357")["token"])
    # GET open to logged-in
    assert ca.get("/api/attention").status_code == 200
    # POST munim needs khata.view
    assert ca.post("/api/munim", json={"text": "aaj kya dhyan?"}).status_code == 403


def test_duplicate_party_names_overdue_uses_resolved_entity():
    """Two similar names — each overdue party is its own exception."""
    kitab.create_party("Singh Tools")
    kitab.create_party("Singh Tools East")
    kitab.create_sku("Hammer", aliases=["hammer"], last_rate=200)
    a = _stamp("Singh Tools ko 2 hammer 200 pe udhaar")
    b = _stamp("Singh Tools East ko 2 hammer 200 pe udhaar")
    _backdate_bill(a.number, 20)
    _backdate_bill(b.number, 20)
    feed = attention.detect()
    overs = [x for x in feed["items"] if x["type"] == "OVERDUE"]
    names = {x["entity_name"] for x in overs}
    assert "Singh Tools" in names
    assert "Singh Tools East" in names
