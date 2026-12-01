"""Shop dashboard aggregates — canonical instrument totals only.

Never invent sales. Histogram buckets come from stamped sale instruments.
Redis keys are always tenant/business scoped. Prometheus never labels
these counters with PII or rupee amounts.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app import cache_redis, db, observability


def _count(conn, sql: str, args: tuple = ()) -> int:
    try:
        row = conn.execute(sql, args).fetchone()
        return int((row[0] if row is not None else 0) or 0)
    except Exception:  # noqa: BLE001
        return 0


def series_last_days(conn, days: int = 7) -> list[dict[str, Any]]:
    """One grouped read. Seven daily queries were seven hops to the database."""
    today = date.today()
    start = (today - timedelta(days=days - 1)).isoformat()
    end = today.isoformat()
    rows = conn.execute(
        "SELECT dated AS bucket,"
        " COALESCE(SUM(grand_total_paise), 0) AS s,"
        " COUNT(*) AS n FROM instruments"
        " WHERE kind = 'sale' AND dated >= ? AND dated <= ?"
        " GROUP BY dated",
        (start, end),
    ).fetchall()
    by_day = {r["bucket"]: r for r in rows}
    out: list[dict[str, Any]] = []
    for i in range(days - 1, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        row = by_day.get(d)
        out.append({
            "bucket": d,
            "amount_paise": int(row["s"] or 0) if row else 0,
            "bill_count": int(row["n"] or 0) if row else 0,
        })
    return out


def _recent_bills(conn, limit: int = 5) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT i.id, i.number, i.grand_total_paise, i.pay_mode, i.dated,"
        " COALESCE(p.name, '') AS party_name"
        " FROM instruments i"
        " LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.kind = 'sale'"
        " ORDER BY i.id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "invoice_number": r["number"] or "",
            "customer_name": r["party_name"] or "—",
            "total_paise": int(r["grand_total_paise"] or 0),
            "payment_status": r["pay_mode"] or "",
            "dated": r["dated"] or "",
        }
        for r in rows
    ]


def _low_stock_where(conn) -> str:
    """Same predicate for count and list — zero-qty counts as low when
    the shop has not set any reorder points."""
    watched = _count(conn, "SELECT COUNT(*) FROM skus WHERE reorder_qty > 0")
    if watched > 0:
        return "qty IS NOT NULL AND reorder_qty > 0 AND qty <= reorder_qty"
    return "qty IS NOT NULL AND qty <= 0"


def _low_stock(conn, limit: int = 5) -> list[dict[str, Any]]:
    where = _low_stock_where(conn)
    try:
        rows = conn.execute(
            f"SELECT id, name, qty, reorder_qty, unit FROM skus"
            f" WHERE {where} ORDER BY qty ASC LIMIT ?",
            (limit,),
        ).fetchall()
    except Exception:  # noqa: BLE001
        rows = conn.execute(
            "SELECT id, name, qty, unit FROM skus"
            " WHERE qty IS NOT NULL AND qty <= 0"
            " ORDER BY qty ASC LIMIT ?",
            (limit,),
        ).fetchall()
    out = []
    for r in rows:
        keys = r.keys() if hasattr(r, "keys") else []
        out.append({
            "product_id": r["id"],
            "name": r["name"],
            "current_quantity": float(r["qty"] or 0),
            "min_quantity": float(r["reorder_qty"] if "reorder_qty" in keys else 0),
            "unit": (r["unit"] if "unit" in keys else "") or "",
        })
    return out


def _pending_parties(conn, limit: int = 5) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, name, khata_balance FROM parties"
        " WHERE khata_balance > 0"
        " ORDER BY khata_balance DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {
            "party_id": r["id"],
            "name": r["name"],
            "outstanding_paise": int(r["khata_balance"] or 0),
        }
        for r in rows
    ]


def empty_summary(business_id: str, business_name: str,
                  branch_id: str | None = None) -> dict[str, Any]:
    today = date.today()
    return {
        "business_id": business_id,
        "branch_id": branch_id,
        "date": today.isoformat(),
        "business_name": business_name,
        "sales_today_paise": 0,
        "bills_today": 0,
        "collected_today_paise": 0,
        "pending_paise": 0,
        "pending_party_count": 0,
        "credit_bills_today": 0,
        "customer_count": 0,
        "customers_new_this_month": 0,
        "sku_count": 0,
        "low_stock_count": 0,
        "sales_series": [
            {
                "bucket": (today - timedelta(days=i)).isoformat(),
                "amount_paise": 0,
                "bill_count": 0,
            }
            for i in range(6, -1, -1)
        ],
        "recent_bills": [],
        "low_stock": [],
        "pending_parties": [],
        "cache": "miss",
    }


def _from_conn(conn, business_id: str, business_name: str,
               branch_id: str | None) -> dict[str, Any]:
    today = date.today()
    today_s = today.isoformat()
    month_start = today.replace(day=1).isoformat()

    snap = conn.execute(
        "SELECT"
        " (SELECT COALESCE(SUM(grand_total_paise), 0) FROM instruments"
        "   WHERE dated = ? AND kind = 'sale') AS sales,"
        " (SELECT COUNT(*) FROM instruments"
        "   WHERE dated = ? AND kind = 'sale') AS bills,"
        " (SELECT COALESCE(SUM(grand_total_paise), 0) FROM instruments"
        "   WHERE dated = ? AND kind = 'sale'"
        "   AND pay_mode IN ('cash', 'upi', 'bank')) AS collected,"
        " (SELECT COALESCE(SUM(khata_balance), 0) FROM parties"
        "   WHERE khata_balance > 0) AS pending,"
        " (SELECT COUNT(*) FROM parties WHERE khata_balance > 0) AS pending_n,"
        " (SELECT COUNT(*) FROM instruments"
        "   WHERE dated = ? AND kind = 'sale' AND pay_mode = 'udhaar')"
        "   AS credit_bills,"
        " (SELECT COUNT(*) FROM parties) AS customers,"
        " (SELECT COUNT(*) FROM skus) AS skus,"
        " (SELECT COUNT(*) FROM ("
        "    SELECT party_id FROM instruments"
        "    WHERE party_id IS NOT NULL AND kind = 'sale'"
        "    GROUP BY party_id HAVING MIN(dated) >= ?"
        "  )) AS new_customers",
        (today_s, today_s, today_s, today_s, month_start),
    ).fetchone()
    low_stock_count = _count(
        conn, f"SELECT COUNT(*) FROM skus WHERE {_low_stock_where(conn)}"
    )

    payload = {
        "business_id": business_id,
        "branch_id": branch_id,
        "date": today_s,
        "business_name": business_name,
        "sales_today_paise": int(snap["sales"] or 0),
        "bills_today": int(snap["bills"] or 0),
        "collected_today_paise": int(snap["collected"] or 0),
        "pending_paise": int(snap["pending"] or 0),
        "pending_party_count": int(snap["pending_n"] or 0),
        "credit_bills_today": int(snap["credit_bills"] or 0),
        "customer_count": int(snap["customers"] or 0),
        "customers_new_this_month": int(snap["new_customers"] or 0),
        "sku_count": int(snap["skus"] or 0),
        "low_stock_count": low_stock_count,
        "sales_series": series_last_days(conn, 7),
        "recent_bills": _recent_bills(conn, 5),
        "low_stock": _low_stock(conn, 5),
        "pending_parties": _pending_parties(conn, 5),
        "cache": "miss",
    }
    return payload


def build_summary(business_id: str, business_name: str,
                  branch_id: str | None = None) -> dict[str, Any]:
    """Tenant-scoped via active shop DB already bound by auth middleware."""
    cache_key = (
        f"dashboard:{business_id}:{branch_id or 'default'}:"
        f"{date.today().isoformat()}"
    )
    cached = cache_redis.get_json(cache_key)
    if cached is not None:
        observability.inc("dashboard_cache_hits")
        return cached
    observability.inc("dashboard_cache_misses")

    with observability.timer("dashboard_query"):
        try:
            conn = db.get_conn()
            payload = _from_conn(conn, business_id, business_name, branch_id)
        except Exception:  # noqa: BLE001 — book not bound
            payload = empty_summary(business_id, business_name, branch_id)

    cache_redis.set_json(cache_key, {**payload, "cache": "hit"}, ttl_seconds=20)
    return payload


def build_sales_trend(business_id: str, days: int = 7,
                      branch_id: str | None = None) -> dict[str, Any]:
    """Real daily sale totals. Never fabricate bars. Only 7d is served."""
    _ = days
    summary = build_summary(business_id, "", branch_id)
    series = summary.get("sales_series") or []
    return {
        "business_id": business_id,
        "branch_id": branch_id,
        "period": "7d",
        "days": 7,
        "series": series,
    }
