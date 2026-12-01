"""दुकान: shop identity is data. Junia is the seed, not the limit."""
from __future__ import annotations

from app import extract, shop, stamping
from app.db import get_conn


def test_first_boot_seeds_junia_row():
    row = shop.current()
    assert row["legal_name"] == "Junia Trading Corporation"
    assert row["city"] == "Delhi"
    assert row["state_code"] == "07"
    assert row["invoice_prefix"] == "JUNIA"
    assert row["fy_start_month"] == 4


def test_prefix_change_flows_into_next_stamp():
    shop.update("Sharma Traders", city="Ludhiana", state_code="03",
                invoice_prefix="sharma", upi_id="sharma@upi")
    d = extract.hear("Gupta ji 2 box 1500 cash")
    s = stamping.stamp(d.draft_id)
    import datetime
    fy = datetime.date.today().year
    assert s.number == f"A1-{fy}"

    # B2C walk-in (Gupta ji, no GSTIN) follows the shop's own state —
    # Punjab shop → intra-state CGST+SGST, not a silent Delhi IGST.
    assert d.totals.cgst_paise > 0 and d.totals.igst_paise == 0
    row = shop.current()
    assert row["legal_name"] == "Sharma Traders"


def test_shop_get_route_needs_no_body():
    """GET /api/shop must not share the PUT handler (body-required 422).
    The route sits behind the doorkeeper, so bring a token."""
    from app import accounts
    from conftest import make_client

    tok = accounts.signup(
        "9876543210", "1234", "Junia Trading Corporation",
        profile={"upi_id": "junia@upi"})["token"]
    r = make_client(tok).get("/api/shop")
    assert r.status_code == 200
    body = r.json()
    assert body["legal_name"]
    assert body["invoice_prefix"]


def test_shop_update_logs_event_and_keeps_one_row():
    shop.update("Junia Trading Corporation", invoice_prefix="JUNIA")
    conn = get_conn()
    assert conn.execute("SELECT COUNT(*) FROM shop").fetchone()[0] == 1
    kinds = [r["kind"] for r in conn.execute(
        "SELECT kind FROM events WHERE kind = 'shop_updated'")]
    assert kinds.count("shop_updated") >= 1
