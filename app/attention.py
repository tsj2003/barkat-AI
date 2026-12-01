"""Aaj dhyan dene layak — deterministic exception engine.

READ + EXPLAIN only. No silent action. No LLM scoring.
Derived on demand from instruments / khata / stock_moves / drafts / events.
No second analytics ledger. No migration for v1 (state is already in SQLite truth).

Severity is rule-based and testable (THRESHOLDS below) — not "AI 87%".
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from app import db, explain, gst, khata, stock as stockmod

# ---- explicit product rules (centralized, not sprinkled) -----------------
THRESHOLDS = {
    "overdue_min_days": 8,          # past 0–7 bucket → attention
    "overdue_high_days": 31,        # 31+ → HIGH
    "velocity_days": 14,            # sale window for cover calc
    "low_cover_days": 3.0,          # qty / daily_sale < this → stock risk
    "min_sale_moves_for_velocity": 2,
    "purchase_rate_up_pct": 5.0,    # last purchase vs previous
    "sale_rate_down_pct": 10.0,     # latest sale vs median of prior
    "min_prior_sales_for_rate": 3,
    "void_today_warn": 2,
    "void_today_high": 3,
    "overdraw_today_warn": 1,
    "overdraw_today_high": 3,
    "max_items": 8,                 # phone feed, not a report dump
}

SEVERITY_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def _today() -> date:
    return date.today()


def _iso(d: date) -> str:
    return d.isoformat()


def _days_ago(n: int) -> str:
    return _iso(_today() - timedelta(days=n))


def _parse_day(ts: str) -> str:
    """events/drafts ts → YYYY-MM-DD."""
    raw = (ts or "").strip()
    if len(raw) >= 10 and raw[4] == "-":
        return raw[:10]
    try:
        return datetime.fromisoformat(raw.replace(" ", "T")).date().isoformat()
    except ValueError:
        return ""


def _ex(
    *,
    type_: str,
    severity: str,
    title: str,
    reason: str,
    entity_type: str = "",
    entity_id: str = "",
    entity_name: str = "",
    metrics: dict | None = None,
    evidence: list[dict] | None = None,
    next_hint: str = "",
) -> dict[str, Any]:
    return {
        "type": type_,
        "severity": severity if severity in SEVERITY_RANK else "LOW",
        "detected_at": datetime.now().isoformat(timespec="seconds"),
        "entity_type": entity_type,
        "entity_id": entity_id,
        "entity_name": entity_name,
        "title": title,
        "reason": reason,
        "metrics": metrics or {},
        "evidence": evidence or [],
        "next_hint": next_hint,
        "status": "open",
    }


# ------------------------------------------------------------------ overdue


def _oldest_open_days(conn, party_id: str) -> tuple[int, str, int]:
    """(age_days, bill_number, open_paise) for oldest unpaid udhaar sale."""
    rows = conn.execute(
        "SELECT i.id, i.number, i.dated, i.grand_total_paise,"
        " COALESCE((SELECT SUM(s.amount_paise) FROM settlements s"
        "           WHERE s.sale_instrument_id = i.id), 0) AS settled"
        " FROM instruments i"
        " WHERE i.party_id = ? AND i.kind = 'sale' AND i.pay_mode = 'udhaar'"
        " ORDER BY i.dated ASC, i.id ASC",
        (party_id,),
    ).fetchall()
    # returns eat oldest — reuse khata FIFO idea lightly
    credits = 0
    for r in conn.execute(
        "SELECT grand_total_paise FROM instruments"
        " WHERE party_id = ? AND kind = 'return' ORDER BY dated, id",
        (party_id,),
    ):
        credits += r["grand_total_paise"]
    for r in rows:
        open_amt = r["grand_total_paise"] - r["settled"]
        if open_amt <= 0:
            continue
        pay = min(credits, open_amt)
        open_amt -= pay
        credits -= pay
        if open_amt > 0:
            age = (_today() - date.fromisoformat(r["dated"])).days
            return age, r["number"], open_amt
    return 0, "", 0


def detect_overdue(conn) -> list[dict]:
    out = []
    min_d = THRESHOLDS["overdue_min_days"]
    high_d = THRESHOLDS["overdue_high_days"]
    for p in khata.summary().parties:
        if p.outstanding_udhaar_paise <= 0:
            continue
        age, bill, open_amt = _oldest_open_days(conn, p.party_id)
        if age < min_d:
            continue
        sev = "HIGH" if age >= high_d else "MEDIUM"
        aging_bits = [f"{k} {gst.format_rs(v)}"
                      for k, v in (p.aging or {}).items() if v]
        evidence = [
            {"text": f"open udhaar {gst.format_rs(p.outstanding_udhaar_paise)}"},
            {"text": f"oldest open bill {bill or '?'} · {age} din"},
        ]
        if aging_bits:
            evidence.append({"text": "aging: " + " · ".join(aging_bits)})
        # attach explain facts (short)
        try:
            bal = explain.party_balance(p.party_id)
            for f in (bal.get("facts") or [])[-4:]:
                evidence.append({"text": f.get("text") or ""})
        except Exception:  # noqa: BLE001
            pass
        out.append(_ex(
            type_="OVERDUE",
            severity=sev,
            title=f"{p.name} — {gst.format_rs(p.outstanding_udhaar_paise)} baaki",
            reason=f"oldest open bill {age} din purana"
                   + (f" ({bill})" if bill else ""),
            entity_type="party",
            entity_id=p.party_id,
            entity_name=p.name,
            metrics={
                "outstanding_paise": p.outstanding_udhaar_paise,
                "oldest_days": age,
                "oldest_bill": bill,
                "oldest_open_paise": open_amt,
            },
            evidence=[e for e in evidence if e.get("text")],
            next_hint="Khata room se hisaab / WhatsApp bhejo. Payment HAAN se.",
        ))
    return out


# ------------------------------------------------------------------ stock


def _sale_qty_window(conn, sku_id: str, since: str) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(-qty), 0) AS sold FROM stock_moves"
        " WHERE sku_id = ? AND reason = 'sale' AND qty < 0"
        " AND substr(ts, 1, 10) >= ?",
        (sku_id, since),
    ).fetchone()
    return float(row["sold"] or 0)


def _inward_qty_window(conn, sku_id: str, since: str) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(qty), 0) AS got FROM stock_moves"
        " WHERE sku_id = ? AND qty > 0"
        " AND reason IN ('purchase', 'speak', 'ocr', 'opening')"
        " AND substr(ts, 1, 10) >= ?",
        (sku_id, since),
    ).fetchone()
    return float(row["got"] or 0)


def detect_stock(conn) -> list[dict]:
    out = []
    days = THRESHOLDS["velocity_days"]
    since = _days_ago(days)
    cover_need = THRESHOLDS["low_cover_days"]
    min_moves = THRESHOLDS["min_sale_moves_for_velocity"]
    for s in conn.execute(
        "SELECT id, name, unit, qty, reorder_qty, track FROM skus ORDER BY name"
    ):
        sid = s["id"]
        qty = float(s["qty"] or 0)
        reorder = float(s["reorder_qty"] or 0)
        watched = stockmod.is_qty_watched(conn, sid)
        sold = _sale_qty_window(conn, sid, since)
        inward = _inward_qty_window(conn, sid, since)
        n_sale_moves = conn.execute(
            "SELECT COUNT(*) FROM stock_moves WHERE sku_id = ?"
            " AND reason = 'sale' AND qty < 0 AND substr(ts, 1, 10) >= ?",
            (sid, since),
        ).fetchone()[0]

        # need either reorder hit OR (watched + velocity signal)
        daily = sold / float(days) if sold > 0 else 0.0
        cover = (qty / daily) if daily > 0 else None

        hit_reorder = reorder > 0 and qty <= reorder
        hit_velocity = (
            watched
            and n_sale_moves >= min_moves
            and daily > 0
            and cover is not None
            and cover < cover_need
        )
        hit_zero = watched and qty <= 0 and sold > 0
        if not (hit_reorder or hit_velocity or hit_zero):
            continue

        if hit_zero or (cover is not None and cover < 1.0):
            sev = "HIGH"
        elif hit_velocity or (hit_reorder and sold > 0):
            sev = "MEDIUM"
        else:
            sev = "LOW"

        unit = s["unit"] or "pcs"
        title = f"{s['name']} — stock {qty:g} {unit}"
        reason_bits = []
        if hit_zero:
            reason_bits.append("stock 0 / negative, lekin recent sale hui")
        if cover is not None:
            reason_bits.append(
                f"last {days} din {sold:g} beche → ~{cover:.1f} din ka cover")
        if hit_reorder:
            reason_bits.append(f"reorder min {reorder:g}")
        evidence = [
            {"text": f"qty ab {qty:g} {unit}"},
            {"text": f"last {days} din sale {sold:g} · inward {inward:g}"},
        ]
        if reorder > 0:
            evidence.append({"text": f"reorder_qty {reorder:g}"})
        try:
            trail = explain.stock_qty(sid)
            for f in (trail.get("facts") or [])[-4:]:
                evidence.append({"text": f.get("text") or ""})
        except Exception:  # noqa: BLE001
            pass
        suggest = "Purchase draft bana du? Munim: 'purchase draft' / button. HAAN alag."
        if daily > 0:
            need = max(int(daily * 14 + 0.999), 1)
            suggest = (
                f"~{need} {unit} (14 din cover) mangwa sakte ho. "
                "Purchase draft bana du? ('purchase draft' / button). HAAN alag."
            )
        elif reorder > 0 and qty <= reorder:
            need = max(int(reorder - qty + 0.999), 1)
            suggest = (
                f"~{need} {unit} reorder tak. "
                "Purchase draft bana du? ('purchase draft' / button). HAAN alag."
            )
        out.append(_ex(
            type_="LOW_STOCK",
            severity=sev,
            title=title,
            reason=" · ".join(reason_bits) or "stock attention",
            entity_type="sku",
            entity_id=sid,
            entity_name=s["name"],
            metrics={
                "qty": qty, "reorder_qty": reorder, "sold_window": sold,
                "inward_window": inward, "cover_days": cover,
                "window_days": days,
            },
            evidence=[e for e in evidence if e.get("text")],
            next_hint=suggest,
        ))
    return out


# ------------------------------------------------------------------ rates


def _purchase_rates(conn, sku_id: str) -> list[tuple[str, float, str]]:
    """[(dated, rate, number), ...] oldest→newest from purchase instruments."""
    rows = conn.execute(
        "SELECT number, dated, lines_json FROM instruments"
        " WHERE kind = 'purchase' ORDER BY dated ASC, id ASC"
    ).fetchall()
    found = []
    for r in rows:
        try:
            lines = json.loads(r["lines_json"] or "[]")
        except json.JSONDecodeError:
            continue
        for ln in lines:
            sku = ln.get("sku") or {}
            if sku.get("id") != sku_id:
                continue
            rate = ln.get("rate")
            if rate is None:
                continue
            found.append((r["dated"], float(rate), r["number"]))
    return found


def _sale_rates(conn, sku_id: str) -> list[tuple[str, float, str]]:
    rows = conn.execute(
        "SELECT number, dated, lines_json FROM instruments"
        " WHERE kind = 'sale' ORDER BY dated ASC, id ASC"
    ).fetchall()
    found = []
    for r in rows:
        try:
            lines = json.loads(r["lines_json"] or "[]")
        except json.JSONDecodeError:
            continue
        for ln in lines:
            sku = ln.get("sku") or {}
            if sku.get("id") != sku_id:
                continue
            rate = ln.get("rate")
            if rate is None:
                continue
            found.append((r["dated"], float(rate), r["number"]))
    return found


def _median(vals: list[float]) -> float:
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2:
        return s[mid]
    return (s[mid - 1] + s[mid]) / 2.0


def detect_rates(conn) -> list[dict]:
    out = []
    up_pct = THRESHOLDS["purchase_rate_up_pct"]
    down_pct = THRESHOLDS["sale_rate_down_pct"]
    min_prior = THRESHOLDS["min_prior_sales_for_rate"]
    for s in conn.execute("SELECT id, name FROM skus"):
        sid, name = s["id"], s["name"]
        purchases = _purchase_rates(conn, sid)
        if len(purchases) >= 2:
            prev = purchases[-2]
            last = purchases[-1]
            if prev[1] > 0:
                pct = (last[1] - prev[1]) / prev[1] * 100.0
                if pct >= up_pct:
                    out.append(_ex(
                        type_="PURCHASE_RATE_UP",
                        severity="MEDIUM",
                        title=f"{name} — kharid rate +{pct:.1f}%",
                        reason=(
                            f"₹{prev[1]:g} ({prev[2]}) → ₹{last[1]:g} ({last[2]})"
                        ),
                        entity_type="sku",
                        entity_id=sid,
                        entity_name=name,
                        metrics={
                            "prev_rate": prev[1], "last_rate": last[1],
                            "pct": round(pct, 2),
                            "prev_bill": prev[2], "last_bill": last[2],
                        },
                        evidence=[
                            {"text": f"pehle {prev[2]} @ ₹{prev[1]:g} ({prev[0]})"},
                            {"text": f"ab {last[2]} @ ₹{last[1]:g} ({last[0]})"},
                            {"text": f"badhao {pct:.1f}% (threshold {up_pct:g}%)"},
                        ],
                        next_hint="Supplier se rate confirm. Purchase HAAN pehle.",
                    ))
        sales = _sale_rates(conn, sid)
        if len(sales) >= min_prior + 1:
            prior = [r for _, r, _ in sales[:-1]][-10:]
            last = sales[-1]
            med = _median(prior)
            if med > 0:
                pct = (last[1] - med) / med * 100.0
                if pct <= -down_pct:
                    out.append(_ex(
                        type_="SALE_RATE_DOWN",
                        severity="MEDIUM",
                        title=f"{name} — sale rate {pct:.1f}% neeche",
                        reason=(
                            f"aakhri ₹{last[1]:g}; pehle ~median ₹{med:g}"
                        ),
                        entity_type="sku",
                        entity_id=sid,
                        entity_name=name,
                        metrics={
                            "last_rate": last[1], "median_prior": med,
                            "pct": round(pct, 2), "last_bill": last[2],
                        },
                        evidence=[
                            {"text": f"aakhri {last[2]} @ ₹{last[1]:g}"},
                            {"text": f"pehle {len(prior)} sales median ₹{med:g}"},
                            {"text": f"gira {abs(pct):.1f}% (threshold {down_pct:g}%)"},
                        ],
                        next_hint="Bhav check — galat rate / chhoot? Bill pehle se stamped ho to credit note alag.",
                    ))
    return out


# ------------------------------------------------------------------ overdraw / void


def detect_overdraw(conn) -> list[dict]:
    """Drafts today that asked 'Phir bhi becho' — stock kam signal, not blame."""
    today = _iso(_today())
    rows = conn.execute(
        "SELECT id, questions_json, sauda_json, status, utterance_id"
        " FROM drafts"
    ).fetchall()
    by_sku: dict[str, list] = {}
    allow_stamped = 0
    for r in rows:
        ut = conn.execute(
            "SELECT ts FROM utterances WHERE id = ?", (r["utterance_id"],)
        ).fetchone()
        day = _parse_day(ut["ts"] if ut else "")
        if day != today:
            continue
        try:
            qs = json.loads(r["questions_json"] or "[]")
        except json.JSONDecodeError:
            qs = []
        hit = any("Phir bhi becho" in str(q) for q in qs)
        try:
            sauda = json.loads(r["sauda_json"] or "{}")
        except json.JSONDecodeError:
            sauda = {}
        if sauda.get("allow_overdraw") and r["status"] == "stamped":
            allow_stamped += 1
        if not hit:
            continue
        for ln in sauda.get("lines") or []:
            name = (ln.get("raw_name") or "item").strip() or "item"
            by_sku.setdefault(name, []).append(r["id"])
    out = []
    total = sum(len(v) for v in by_sku.values())
    if total < THRESHOLDS["overdraw_today_warn"] and allow_stamped == 0:
        return out
    sev = "HIGH" if total >= THRESHOLDS["overdraw_today_high"] else "MEDIUM"
    if total:
        evidence = [
            {"text": f"aaj {total} baar stock-kam sawaal aaya (Phir bhi becho)"}
        ]
        for name, ids in sorted(by_sku.items(), key=lambda kv: -len(kv[1])):
            evidence.append({"text": f"'{name}' · {len(ids)} draft(s)"})
        out.append(_ex(
            type_="OVERDRAW_ATTEMPT",
            severity=sev,
            title=f"Stock kam — aaj {total} baar poocha",
            reason="sale draft me stock available se zyada qty; ye shortage / galat SKU / unrecorded inward ho sakta",
            entity_type="day",
            entity_id=today,
            entity_name="overdraw",
            metrics={"attempts": total, "by_item": {k: len(v) for k, v in by_sku.items()},
                     "allow_overdraw_stamped": allow_stamped},
            evidence=evidence,
            next_hint="Stock room me gin lo / inward HAAN. 'phir bhi becho' sirf jaan-bujh ke.",
        ))
    elif allow_stamped:
        out.append(_ex(
            type_="OVERDRAW_ALLOWED",
            severity="LOW",
            title=f"Aaj {allow_stamped} bill allow_overdraw se chhapey",
            reason="owner ne HAAN diya stock kam hone ke baad — record rakho",
            entity_type="day",
            entity_id=today,
            metrics={"allow_overdraw_stamped": allow_stamped},
            evidence=[{"text": f"stamped with allow_overdraw × {allow_stamped}"}],
            next_hint="Godown count vs book match karo.",
        ))
    return out


def detect_voids(conn) -> list[dict]:
    today = _iso(_today())
    rows = conn.execute(
        "SELECT id, ts, subject_id, payload_json FROM events WHERE kind = 'voided'"
    ).fetchall()
    today_voids = [r for r in rows if _parse_day(r["ts"]) == today]
    n = len(today_voids)
    if n < THRESHOLDS["void_today_warn"]:
        return []
    sev = "MEDIUM" if n >= THRESHOLDS["void_today_high"] else "LOW"
    evidence = [{"text": f"aaj {n} draft void (NAHI) — stamped bill cancel nahi"}]
    for r in today_voids[:6]:
        evidence.append({"text": f"draft #{r['subject_id']} @ {r['ts']}"})
    return [_ex(
        type_="VOIDS_TODAY",
        severity=sev,
        title=f"Aaj {n} cancellations (NAHI)",
        reason="open drafts discard hue — blame nahi; pattern dekho",
        entity_type="day",
        entity_id=today,
        metrics={"void_count": n},
        evidence=evidence,
        next_hint="Agar same item baar-baar void ho to alias / rate clear karo.",
    )]


# ------------------------------------------------------------------ purchase action (LOW_STOCK only)


def _purchase_history_for_sku(conn, sku_id: str) -> list[dict]:
    """Newest-first purchase lines for this SKU from instruments (real bills)."""
    rows = conn.execute(
        "SELECT i.number, i.dated, i.party_id, i.lines_json, p.name AS party_name"
        " FROM instruments i"
        " LEFT JOIN parties p ON p.id = i.party_id"
        " WHERE i.kind = 'purchase'"
        " ORDER BY i.dated DESC, i.id DESC"
    ).fetchall()
    found: list[dict] = []
    for r in rows:
        try:
            lines = json.loads(r["lines_json"] or "[]")
        except json.JSONDecodeError:
            continue
        for ln in lines:
            sku = ln.get("sku") or {}
            if sku.get("id") != sku_id:
                continue
            rate = ln.get("rate")
            qty = ln.get("qty")
            found.append({
                "number": r["number"],
                "dated": r["dated"],
                "party_id": r["party_id"] or "",
                "party_name": r["party_name"] or "",
                "rate": float(rate) if rate is not None else None,
                "qty": float(qty) if qty is not None else None,
            })
    return found


def suggest_purchase_qty(item: dict) -> tuple[float | None, str]:
    """Deterministic qty from LOW_STOCK metrics. No forecast ML.

    Returns (qty_or_None, basis). None ⇒ owner must say kitne.
    """
    m = item.get("metrics") or {}
    sold = float(m.get("sold_window") or 0)
    days = float(m.get("window_days") or THRESHOLDS["velocity_days"])
    qty = float(m.get("qty") or 0)
    reorder = float(m.get("reorder_qty") or 0)
    if sold > 0 and days > 0:
        daily = sold / days
        need = max(int(daily * 14 + 0.999), 1)
        return float(need), "velocity_14d"
    if reorder > 0 and qty <= reorder:
        need = max(int(reorder - qty + 0.999), 1)
        return float(need), "reorder_gap"
    return None, "ask"


def action_preview(item: dict) -> dict | None:
    """READ-ONLY suggestion payload for LOW_STOCK — no draft yet."""
    if (item or {}).get("type") != "LOW_STOCK":
        return None
    conn = db.get_conn()
    sid = item.get("entity_id") or ""
    hist = _purchase_history_for_sku(conn, sid) if sid else []
    qty_s, qty_basis = suggest_purchase_qty(item)
    suppliers: list[dict] = []
    seen: set[str] = set()
    for h in hist:
        pid = h.get("party_id") or ""
        if not pid or pid in seen:
            continue
        seen.add(pid)
        suppliers.append({"id": pid, "name": h.get("party_name") or pid})
    last = hist[0] if hist else None
    if len(suppliers) == 1:
        supplier_basis = "single_history"
    elif len(suppliers) > 1:
        supplier_basis = "multiple"
    else:
        supplier_basis = "none"
    return {
        "type": "prepare_purchase",
        "label": "Purchase draft bana du?",
        "sku_id": sid,
        "sku_name": item.get("entity_name") or "",
        "suggested_qty": qty_s,
        "qty_basis": qty_basis,
        "last_purchase_rate": (last or {}).get("rate"),
        "last_purchase_bill": (last or {}).get("number") or "",
        "last_purchase_dated": (last or {}).get("dated") or "",
        "suppliers": suppliers,
        "supplier_basis": supplier_basis,
        "next_hint": item.get("next_hint") or "",
    }


def _pick_low_stock(*, index: int | None = None,
                    sku_id: str | None = None) -> dict | None:
    feed = detect(limit=50)
    lows = [x for x in (feed.get("items") or []) if x.get("type") == "LOW_STOCK"]
    if sku_id:
        for it in lows:
            if it.get("entity_id") == sku_id:
                return it
        return None
    if index is None:
        index = 0
    # index is into full attention feed (same as kyun N), not lows-only
    items = feed.get("items") or []
    if 0 <= index < len(items) and items[index].get("type") == "LOW_STOCK":
        return items[index]
    # also allow index into lows list when caller passes lows_index via sku miss
    if 0 <= index < len(lows):
        return lows[index]
    return None


def prepare_purchase(
    *,
    index: int | None = None,
    sku_id: str | None = None,
    qty: float | None = None,
    party_id: str | None = None,
    pay_mode: str = "udhaar",
    actor: str = "",
) -> dict:
    """LOW_STOCK → REAL purchase draft via existing extract pipeline.

    Does NOT stamp. HAAN remains on /api/drafts/{id}/stamp.
    Never invents supplier or sale last_rate. Historical kharid rate is
    labeled in notes when used.
    """
    from app import extract, audit
    from app.models import PartyCandidate, PartyRef, Sauda, SaudaLine

    item = _pick_low_stock(index=index, sku_id=sku_id)
    if item is None:
        return {
            "answer": "LOW_STOCK item nahi mila. Pehle 'aaj kya dhyan?' / kyun.",
            "source": "attention",
            "kind": "purchase_need",
            "draft": None,
            "action": None,
        }
    preview = action_preview(item) or {}
    conn = db.get_conn()
    sid = item["entity_id"]
    srow = conn.execute(
        "SELECT id, name, unit FROM skus WHERE id = ?", (sid,)
    ).fetchone()
    if srow is None:
        return {
            "answer": "SKU kitab me nahi — purchase nahi bana.",
            "source": "attention", "kind": "purchase_need", "draft": None,
            "action": preview,
        }
    name = srow["name"]
    unit = srow["unit"] or "pcs"

    # qty: owner override > deterministic suggest > ask via draft question
    use_qty = qty
    qty_basis = "owner"
    if use_qty is None:
        use_qty, qty_basis = suggest_purchase_qty(item)
    if use_qty is not None and use_qty <= 0:
        use_qty = None
        qty_basis = "ask"

    # rate: last PURCHASE only — never sale last_rate
    hist = _purchase_history_for_sku(conn, sid)
    last = hist[0] if hist else None
    rate = last["rate"] if last and last.get("rate") is not None else None
    notes_bits = [
        f"attention LOW_STOCK → purchase prep ({name})",
    ]
    if rate is not None and last:
        notes_bits.append(
            f"pehle kharid ₹{rate:g} ({last.get('number') or '?'} · "
            f"{last.get('dated') or '?'}) — historical, aaj ka live quote nahi"
        )
    else:
        notes_bits.append("kharid bhav history nahi — owner bhav de")

    # supplier
    suppliers = preview.get("suppliers") or []
    party = PartyRef(status="unresolved", name="(supplier?)", raw="")
    if party_id:
        prow = conn.execute(
            "SELECT id, name, place, gstin, state_code FROM parties WHERE id = ?",
            (party_id,),
        ).fetchone()
        if prow is None:
            return {
                "answer": f"party '{party_id}' kitab me nahi.",
                "source": "attention", "kind": "purchase_need",
                "draft": None, "action": preview,
            }
        party = PartyRef(
            raw=prow["name"], id=prow["id"], name=prow["name"],
            place=prow["place"] or "", gstin=prow["gstin"] or "",
            state_code=prow["state_code"] or "07", status="resolved",
        )
    elif len(suppliers) == 1:
        s0 = suppliers[0]
        prow = conn.execute(
            "SELECT id, name, place, gstin, state_code FROM parties WHERE id = ?",
            (s0["id"],),
        ).fetchone()
        if prow:
            party = PartyRef(
                raw=prow["name"], id=prow["id"], name=prow["name"],
                place=prow["place"] or "", gstin=prow["gstin"] or "",
                state_code=prow["state_code"] or "07", status="resolved",
            )
            notes_bits.append(f"supplier pehle wala: {prow['name']}")
    elif len(suppliers) > 1:
        party = PartyRef(
            raw="supplier",
            name="(supplier?)",
            status="ambiguous",
            candidates=[
                PartyCandidate(id=s["id"], name=s["name"]) for s in suppliers
            ],
        )
        notes_bits.append(
            "kai suppliers — chuno: "
            + " / ".join(s["name"] for s in suppliers)
        )
    else:
        notes_bits.append("supplier history nahi — party chuno")

    pm = pay_mode if pay_mode in ("cash", "udhaar", "bank") else "udhaar"
    line_qty = float(use_qty) if use_qty is not None else 0.0
    sauda = Sauda(
        kind="purchase",
        party=party,
        lines=[SaudaLine(
            raw_name=name,
            qty=line_qty,
            unit=unit,
            rate=float(rate) if rate is not None else None,
            rate_source="spoken" if rate is not None else None,
        )],
        pay_mode=pm,  # type: ignore[arg-type]
        notes="; ".join(notes_bits),
        confidence=0.85,
    )
    spoken = (
        f"[attention] {name} khareed"
        + (f" {line_qty:g} {unit}" if line_qty > 0 else "")
        + (f" @ ₹{rate:g} (historical kharid)" if rate is not None else "")
        + (f" {party.name} se" if party.status == "resolved" else "")
        + f" {pm}"
    )
    draft = extract.draft_from_sauda(sauda, spoken)
    try:
        audit.record(
            actor or "", "attention.prepare_purchase", "draft",
            str(draft.draft_id),
            meta={
                "sku_id": sid, "qty": line_qty, "qty_basis": qty_basis,
                "rate": rate, "party_id": party.id or "",
                "pay_mode": pm,
            },
        )
    except Exception:  # noqa: BLE001
        pass

    ask_bits = []
    if qty_basis == "ask" or line_qty <= 0:
        ask_bits.append(f"kitne {unit} mangwana hai?")
    if party.status == "ambiguous":
        ask_bits.append(
            "kaunsa supplier? — "
            + " / ".join(c.name for c in party.candidates)
        )
    elif party.status != "resolved":
        ask_bits.append("kis supplier se?")
    if rate is None:
        ask_bits.append("kharid bhav?")

    answer_lines = [
        f"Purchase draft #{draft.draft_id} ready — {name}.",
        f"Qty: {line_qty:g} {unit}" if line_qty > 0
        else f"Qty: (batao — {unit})",
    ]
    if rate is not None:
        answer_lines.append(
            f"Rate: ₹{rate:g} (pehle kharid — historical, live quote nahi)")
    else:
        answer_lines.append("Rate: abhi nahi — pad pe likho")
    if party.status == "resolved":
        answer_lines.append(f"Supplier: {party.name}")
    answer_lines.append("Pad pe check / edit. HAAN = kharid commit. NAHI = kachra.")
    if ask_bits:
        answer_lines.append("Pehle: " + " · ".join(ask_bits))
    if draft.questions:
        answer_lines.append("Sawaal: " + "; ".join(draft.questions[:4]))

    return {
        "answer": "\n".join(answer_lines),
        "source": "attention",
        "kind": "purchase_draft",
        "draft": draft.model_dump(),
        "draft_id": draft.draft_id,
        "action": preview,
        "qty_basis": qty_basis,
        "questions": list(draft.questions),
    }


_PURCHASE_ACT = (
    "purchase draft", "khareed draft", "kharid draft", "manga draft",
    "purchase bana", "khareed bana", "kharid bana", "manga bana",
    "bana de purchase", "bana do purchase",
    "order draft", "purchase karo", "khareed karo",
    "mangwa draft", "mangwao draft",
)


def try_purchase_action(text: str) -> dict | None:
    """Munim: 'purchase draft' / 'purchase draft 1' / '1 ka purchase'."""
    import re
    q = (text or "").strip().lower()
    if not q:
        return None
    # index: "purchase draft 2", "2 ka purchase", "kyun 1 purchase"
    idx = None
    m = re.search(r"(?:purchase|khareed|kharid|manga)\s+draft\s+(\d+)", q)
    if m:
        idx = int(m.group(1)) - 1
    if idx is None:
        m = re.search(r"^(\d+)\s*(?:ka|ki)?\s*(?:purchase|khareed|kharid|manga)", q)
        if m:
            idx = int(m.group(1)) - 1
    if idx is None:
        m = re.search(r"(?:purchase|khareed|kharid|manga)\s+(\d+)\b", q)
        if m and any(h in q for h in _PURCHASE_ACT):
            idx = int(m.group(1)) - 1
    if not any(h in q for h in _PURCHASE_ACT) and idx is None:
        if not re.search(r"\b(purchase|khareed|kharid|manga)\b", q):
            return None
        if "draft" not in q and "bana" not in q and "karo" not in q:
            return None
    # find LOW_STOCK — if index given use feed index; else first LOW_STOCK
    if idx is not None:
        return prepare_purchase(index=max(0, idx))
    feed = detect(limit=50)
    for i, it in enumerate(feed.get("items") or []):
        if it.get("type") == "LOW_STOCK":
            return prepare_purchase(index=i)
    return {
        "answer": "abhi koi LOW_STOCK nahi — pehle 'aaj kya dhyan?' dekho.",
        "source": "attention", "kind": "purchase_need", "draft": None,
    }


# ------------------------------------------------------------------ public


def detect(limit: int | None = None) -> dict:
    """All open exceptions, ranked. Empty shop → empty list + honest answer."""
    conn = db.get_conn()
    items: list[dict] = []
    items.extend(detect_overdue(conn))
    items.extend(detect_stock(conn))
    items.extend(detect_rates(conn))
    items.extend(detect_overdraw(conn))
    items.extend(detect_voids(conn))
    items.sort(key=lambda x: (
        SEVERITY_RANK.get(x["severity"], 9),
        -(x.get("metrics") or {}).get("outstanding_paise", 0)
        if x["type"] == "OVERDUE" else 0,
        x.get("title") or "",
    ))
    cap = limit if limit is not None else THRESHOLDS["max_items"]
    shown = items[: max(1, cap)] if items else []
    if not items:
        answer = "Aaj koi dhyan-dene-layak baat nahi mili (kitab se). Khali dukaan ya sab theek."
    else:
        lines = [f"Aaj {len(items)} cheez dhyan dene layak"
                 + (f" (dikha {len(shown)})" if len(items) > len(shown) else "")
                 + ":"]
        for i, ex in enumerate(shown, 1):
            mark = {"HIGH": "🔴", "MEDIUM": "🟠", "LOW": "🟡"}.get(
                ex["severity"], "·")
            lines.append(f"{mark} {ex['title']} — {ex['reason']}")
        lines.append("Kyun? → item tap / 'kyun 1'. Purchase: 'purchase draft'.")
        answer = "\n".join(lines)
    return {
        "answer": answer,
        "source": "attention",
        "kind": "attention",
        "count": len(items),
        "items": shown,
        "thresholds": dict(THRESHOLDS),
    }


def detail(index: int = 0, item_id: str | None = None) -> dict:
    """Kyun? — one exception with full evidence."""
    feed = detect(limit=50)
    items = feed.get("items") or []
    pick = None
    if item_id:
        for it in items:
            key = f"{it.get('type')}:{it.get('entity_id')}"
            if key == item_id or it.get("entity_id") == item_id:
                pick = it
                break
    if pick is None and 0 <= index < len(items):
        pick = items[index]
    if pick is None:
        return {
            "answer": "wo item nahi mila. Pehle 'aaj kya dhyan?' poochho.",
            "source": "attention", "kind": "attention_detail", "item": None,
        }
    ev = "\n".join(f"· {e.get('text')}" for e in (pick.get("evidence") or [])
                   if e.get("text"))
    nxt = pick.get("next_hint") or ""
    answer = (
        f"{pick['title']}\n"
        f"Kyun: {pick['reason']}\n"
        f"Severity: {pick['severity']}\n"
        f"Evidence:\n{ev or '· (kam data)'}"
    )
    if nxt:
        answer += f"\nAgla qadam (HAAN alag): {nxt}"
    answer += "\n(kitab se — cloud nahi)"
    act = action_preview(pick)
    try:
        feed_index = items.index(pick)
    except ValueError:
        feed_index = index
    return {
        "answer": answer,
        "source": "attention",
        "kind": "attention_detail",
        "item": pick,
        "action": act,
        "feed_index": feed_index,
    }


_ATTENTION_ASK = (
    "aaj kya", "dhyan", "dikkat", "attention", "alert", "alerts",
    "kya chal raha", "kya dekhna", "exception", "exceptions",
    "aaj dikkat", "kya matter", "aaj dekh",
)


def try_attention(text: str) -> dict | None:
    import re
    q = (text or "").strip().lower()
    if not q:
        return None
    m = re.fullmatch(r"(?:kyun|kyu|why|samjhao)\s*(\d+)?\s*\??", q)
    if m:
        idx = int(m.group(1) or "1") - 1
        return detail(index=max(0, idx))
    if any(h in q for h in _ATTENTION_ASK):
        return detect()
    return None
