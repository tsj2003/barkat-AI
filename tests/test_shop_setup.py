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
                invoice_prefix="sharma")
    d = extract.hear("Gupta ji 2 box 1500 cash")
    s = stamping.stamp(d.draft_id)
    import datetime
    fy = datetime.date.today().year
    assert s.number == f"SHARMA-{fy}-00001"

    # GST now follows the shop's own state code (03 vs Delhi party -> IGST)
    assert d.totals.igst_paise > 0 and d.totals.cgst_paise == 0
    row = shop.current()
    assert row["legal_name"] == "Sharma Traders"


def test_shop_update_logs_event_and_keeps_one_row():
    shop.update("Junia Trading Corporation", invoice_prefix="JUNIA")
    conn = get_conn()
    assert conn.execute("SELECT COUNT(*) FROM shop").fetchone()[0] == 1
    kinds = [r["kind"] for r in conn.execute(
        "SELECT kind FROM events WHERE kind = 'shop_updated'")]
    assert kinds.count("shop_updated") >= 1
