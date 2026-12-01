"""Books of the dukaan — is mahine kya becha, kya lena, stock kam.

Not Tally. Not GSTR filing. Numbers the owner can read in 3 seconds.
"""
from __future__ import annotations

from datetime import date

from app import db, gst, khata, kitab


def dashboard(month: str | None = None) -> dict:
    pulse = khata.month_pulse(month)
    overdue = [
        {"party_id": p.party_id, "name": p.name, "place": p.place,
         "outstanding_paise": p.outstanding_udhaar_paise, "aging": p.aging}
        for p in khata.summary().parties if p.outstanding_udhaar_paise > 0
    ]
    return {
        "month": pulse.month,
        "becha_paise": pulse.becha_paise,
        "khareeda_paise": pulse.khareeda_paise,
        "aaya_paise": pulse.aaya_paise,
        "diya_paise": pulse.diya_paise,
        "lena_paise": pulse.lena_paise,
        "overdue": overdue,
        "low_stock": low_stock(),
    }


def low_stock() -> list[dict]:
    """reorder_qty > 0 aur qty usse kam/barabar."""
    out = []
    for s in kitab.list_skus():
        reorder = float(s.get("reorder_qty") or 0)
        qty = float(s.get("qty") or 0)
        if reorder > 0 and qty <= reorder:
            out.append({"id": s["id"], "name": s["name"], "qty": qty,
                        "reorder_qty": reorder, "unit": s["unit"]})
    return out


def fmt_paise(p: int) -> str:
    return gst.format_rs(p)
