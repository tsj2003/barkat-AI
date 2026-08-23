"""दिब्बीया — the first Layer 2 organ. Night cash drawer.

Counter rule: counted cash must be explained by stamped cash bills, same
night, on the record. Shortage/excess is written down, never netted against
sales. One close per date — a second POST hands back the same close and
never rewrites history.
"""
from __future__ import annotations

import json
from datetime import date

from app import db, gst, stamping
from app.models import DayCloseOut, DibiyaOut


def _buckets(conn, d: str) -> tuple[dict[str, int], int]:
    """Drawer math lives with the stamp: contra swaps drawers, receipts fill,
    purchases/payments drain. See stamping.day_buckets."""
    return stamping.day_buckets(conn, d)


def status(d: str | None = None) -> DibiyaOut:
    d = d or date.today().isoformat()
    conn = db.get_conn()
    buckets, count = _buckets(conn, d)
    last = conn.execute(
        "SELECT * FROM day_closes ORDER BY dated DESC LIMIT 1"
    ).fetchone()
    return DibiyaOut(
        date=d,
        cash_paise=buckets["cash"],
        udhaar_paise=buckets["udhaar"],
        bank_paise=buckets["bank"],
        count=count,
        last_close=DayCloseOut(
            dated=last["dated"],
            cash_stamped_paise=last["cash_stamped_paise"],
            counted_cash_paise=last["counted_cash_paise"],
            difference_paise=last["difference_paise"],
            note=last["note"],
            already_closed=True,
        ) if last else None,
        closed_today=bool(last and last["dated"] == d),
    )


def close(counted_rupees: float, note: str = "") -> DayCloseOut:
    """One close per date. Repeat POST returns the stored close untouched."""
    d = date.today().isoformat()
    counted = gst.to_paise(counted_rupees)
    with db.tx() as c:
        existing = c.execute(
            "SELECT * FROM day_closes WHERE dated = ?", (d,)
        ).fetchone()
        if existing is not None:                    # ek din, ek close
            return DayCloseOut(
                dated=existing["dated"],
                cash_stamped_paise=existing["cash_stamped_paise"],
                counted_cash_paise=existing["counted_cash_paise"],
                difference_paise=existing["difference_paise"],
                note=existing["note"],
                already_closed=True,
            )
        buckets, count = _buckets(c, d)
        book = buckets["cash"]
        diff = counted - book
        cur = c.execute(
            "INSERT INTO day_closes (dated, cash_stamped_paise,"
            " counted_cash_paise, difference_paise, note)"
            " VALUES (?, ?, ?, ?, ?)",
            (d, book, counted, diff, note),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('day_closed', 'day_close', ?, ?)",
            (cur.lastrowid, json.dumps({
                "dated": d, "cash_stamped_paise": book,
                "counted_cash_paise": counted, "difference_paise": diff,
                "bills": count,
            })),
        )
        return DayCloseOut(dated=d, cash_stamped_paise=book,
                           counted_cash_paise=counted,
                           difference_paise=diff, note=note)
