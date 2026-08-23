"""hear(): the sauda pipeline.

1. rule_parser (ours) runs on EVERY utterance. Confident rules = zero network.
2. If gaps remain AND an LLM plug is on, it may fill ONLY the gaps; its
   output re-enters through our matcher and our money math. It proposes
   text, never totals.
3. Whatever is still unresolved becomes a question. Questions block stamping.
"""
from __future__ import annotations

import json

from app import db, gst, kitab, matcher, rule_parser, shop
from app.extractors import llm
from app.models import (
    MONEY_KINDS,
    DraftLine,
    DraftOut,
    EditBody,
    PartyRef,
    Sauda,
    SaudaLine,
    Totals,
)


def catalog_brief(conn) -> dict:
    """The ONLY shop context that ever crosses the wire to a plug."""
    party_aliases: dict[str, list[str]] = {}
    sku_aliases: dict[str, list[str]] = {}
    for r in conn.execute(
        "SELECT entity_id, alias_norm FROM aliases WHERE kind='party'"
    ):
        party_aliases.setdefault(r["entity_id"], []).append(r["alias_norm"])
    for r in conn.execute(
        "SELECT entity_id, alias_norm FROM aliases WHERE kind='sku'"
    ):
        sku_aliases.setdefault(r["entity_id"], []).append(r["alias_norm"])
    return {
        "parties": [
            {"name": r["name"], "aliases": party_aliases.get(r["id"], [])}
            for r in conn.execute("SELECT id, name FROM parties")
        ],
        "skus": [
            {"name": r["name"], "unit": r["unit"],
             "aliases": sku_aliases.get(r["id"], [])}
            for r in conn.execute("SELECT id, name, unit FROM skus")
        ],
    }


def _questions_for(sauda: Sauda) -> list[str]:
    """Fresh from sauda state: party, qty, bhav, rakam. last_rate fills
    silently; only a truly unknown rate asks — and 'kal wala' says so."""
    conn = db.get_conn()
    q: list[str] = []
    p = sauda.party
    if sauda.kind == "contra":
        pass                            # contra needs no party at all
    elif p.status == "ambiguous":
        names = " / ".join(c.name for c in p.candidates)
        q.append(f"Kaunsa '{p.raw}'? — {names}")
    elif p.status == "unresolved":
        label = (p.raw.title() if p.raw else "") or p.name or "party"
        q.append(f"'{label}' ye kaun? Party chuno ya nayi banao.")
    if sauda.kind in MONEY_KINDS:
        if not sauda.amount or sauda.amount <= 0:
            q.append("Kitni rakam? Bolo ya likho.")
        return q                        # no items, no bhav on money moves
    if sauda.kind in ("purchase", "purchase_return") and not sauda.lines:
        what = "kya khareeda? Saman batao" if sauda.kind == "purchase" \
            else "kya vapas karna hai? Saman batao"
        q.append(f"Saman ka naam nahi mila — {what}.")
    for ln in sauda.lines:
        if ln.qty <= 0:
            q.append(f"'{ln.raw_name}' ki matra (qty)?")
        if ln.rate is None:
            sku = matcher.match_sku(ln.raw_name, conn)
            last = None
            if sku.id:
                row = conn.execute(
                    "SELECT last_rate FROM skus WHERE id = ?", (sku.id,)
                ).fetchone()
                last = row["last_rate"] if row else None
            if last:
                ln.rate = float(last)
                ln.rate_source = "last_rate"
            elif ln.wanted_last_rate:
                q.append(f"'{ln.raw_name}' ka kal-wala bhav nahi mila. Naya bhav?")
            else:
                q.append(f"'{ln.raw_name}' ka bhav?")
    return q


def compose(draft_id: int, utt_id: int, spoken: str, sauda: Sauda,
            extractor: str) -> DraftOut:
    """Match skus, compute ALL money in Python, assemble the draft card."""
    conn = db.get_conn()
    shop_code = shop.state_code(conn)
    questions = _questions_for(sauda)
    lines: list[DraftLine] = []
    for ln in sauda.lines:
        sku = matcher.match_sku(ln.raw_name, conn)
        if sku.status == "unlisted":
            questions.append(f"'{ln.raw_name}' list me nahi. Phir bhi ginu?")
        dline = DraftLine(raw_name=ln.raw_name, sku=sku, qty=ln.qty, rate=ln.rate)
        if ln.rate is not None and ln.qty > 0:
            taxable = gst.line_taxable_paise(ln.qty, ln.rate)
            cgst, sgst, _igst = gst.split_gst(
                taxable, sku.gst_rate, sauda.party.state_code or "07",
                shop_code)
            dline.taxable_paise = taxable
            dline.gst_amount_paise = cgst + sgst + _igst
            dline.line_total_paise = taxable + cgst + sgst + _igst
        lines.append(dline)
    rated = [(d.taxable_paise, d.sku.gst_rate) for d in lines if d.rate is not None]
    totals = gst.totals_for(rated, sauda.party.state_code or "07", shop_code)
    amount_paise = 0
    if sauda.kind in MONEY_KINDS:
        # money moves: no GST math, the rakam IS the total
        amount_paise = gst.to_paise(sauda.amount) if sauda.amount else 0
        totals = Totals(grand_total_paise=amount_paise)
    return DraftOut(
        draft_id=draft_id, utterance_id=utt_id, spoken=spoken,
        extractor="llm" if extractor == "llm" else "rules",
        kind=sauda.kind, party=sauda.party, lines=lines,
        pay_mode=sauda.pay_mode, amount_paise=amount_paise,
        promised_when=sauda.promised_when,
        notes=sauda.notes, totals=totals, questions=questions,
        confidence=sauda.confidence,
    )


def _merge(sauda: Sauda, prop: dict | None, conn) -> None:
    """Plug fills gaps only; rules keep everything they resolved."""
    if not prop:
        return
    if sauda.party.status != "resolved":
        praw = str(prop.get("party_raw") or "").strip()
        if praw:
            ref = matcher.match_party(praw, conn)
            if ref.status == "resolved":
                ref.raw = sauda.party.raw or praw
                sauda.party = ref
    plines = prop.get("lines") or []
    if not sauda.lines and plines:
        for pl in plines:
            sauda.lines.append(SaudaLine(
                raw_name=str(pl.get("raw_name") or "").strip(),
                qty=_as_float(pl.get("qty"), 0.0),
                rate=_opt_float(pl.get("rate")),
            ))
    elif sauda.lines and len(plines) == len(sauda.lines):
        for ln, pl in zip(sauda.lines, plines):
            if ln.qty <= 0:
                ln.qty = max(ln.qty, _as_float(pl.get("qty"), ln.qty))
            if ln.rate is None:
                ln.rate = _opt_float(pl.get("rate"))
                if ln.rate is not None:
                    ln.rate_source = "spoken"


def _as_float(x, default: float) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _opt_float(x) -> float | None:
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def hear(text: str, lang_hint: str = "hi-en") -> DraftOut:
    text = text.strip()
    conn = db.get_conn()
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO utterances (raw_text, lang_hint) VALUES (?, ?)",
            (text, lang_hint),
        )
        utt_id = cur.lastrowid
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('heard', 'utterance', ?, ?)",
            (utt_id, json.dumps({"text": text}, ensure_ascii=False)),
        )

    # OUR ear first. Always.
    sauda, parse_questions = rule_parser.parse(text, conn)
    extractor = "rules"
    tokens_in = tokens_out = None

    needs_help = bool(parse_questions) or not sauda.lines or any(
        ln.rate is None for ln in sauda.lines
    )
    if needs_help and llm.available():
        try:
            prop, tin, tout = llm.propose_sauda(text, catalog_brief(conn))
            if prop is not None:
                _merge(sauda, prop, conn)
                extractor = "llm"
                tokens_in, tokens_out = tin, tout
        except Exception:  # noqa: BLE001 — cloud hiccups never become counter UI
            extractor = "rules"

    out = compose(0, utt_id, text, sauda, extractor)
    with db.tx() as c:
        if tokens_in is not None:
            c.execute(
                "UPDATE utterances SET tokens_in = ?, tokens_out = ? WHERE id = ?",
                (tokens_in, tokens_out, utt_id),
            )
        cur = c.execute(
            "INSERT INTO drafts (utterance_id, sauda_json, confidence,"
            " questions_json, extractor, status)"
            " VALUES (?, ?, ?, ?, ?, 'open')",
            (utt_id, sauda.model_dump_json(), out.confidence,
             json.dumps(out.questions, ensure_ascii=False), out.extractor),
        )
        draft_id = cur.lastrowid
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('drafted', 'draft', ?, ?)",
            (draft_id, json.dumps({"extractor": out.extractor})),
        )
        if out.questions:
            c.execute(
                "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
                " VALUES ('questioned', 'draft', ?, ?)",
                (draft_id, json.dumps({"questions": out.questions},
                                      ensure_ascii=False)),
            )
    out.draft_id = draft_id
    return out


# ------------------------------------------------------------------ edit


def _slug(name: str, c) -> str:
    return matcher.next_slug(c, name, "parties")


class DraftError(Exception):
    pass


def load_open_draft(draft_id: int) -> tuple[Sauda, dict]:
    row = db.get_conn().execute(
        "SELECT * FROM drafts WHERE id = ?", (draft_id,)
    ).fetchone()
    if row is None:
        raise DraftError(f"draft {draft_id} nahi mila")
    if row["status"] != "open":
        raise DraftError(f"ye draft pehle hi {row['status']} ho chuka hai")
    return Sauda.model_validate_json(row["sauda_json"]), dict(row)


def edit_draft(draft_id: int, body: EditBody) -> DraftOut:
    """The owner's fingers are truth. Re-match changed names, recompute all
    money in Python, and teach the graph whenever a name was overridden."""
    sauda, row = load_open_draft(draft_id)

    with db.tx() as c:
        if body.party_pick_id:
            prow = c.execute(
                "SELECT * FROM parties WHERE id = ?", (body.party_pick_id,)
            ).fetchone()
            if prow is None:
                raise DraftError("wo party abhi ledger me nahi hai")
            raw_for_alias = body.party_raw or sauda.party.raw
            sauda.party = PartyRef(
                raw=sauda.party.raw or body.party_raw or "",
                id=prow["id"], name=prow["name"], place=prow["place"],
                gstin=prow["gstin"], state_code=prow["state_code"] or "07",
                status="resolved", candidates=[],
            )
            if raw_for_alias:  # the moat: this mouth now means this ledger
                matcher.learn_alias("party", prow["id"], raw_for_alias, c)
        elif body.party_raw:
            ref = matcher.match_party(body.party_raw, c)
            if body.create_party and ref.status != "resolved":
                # a new ledger ONLY on purpose, and only when no match exists
                pid = _slug(body.party_raw, c)
                pname = body.party_raw.strip().title()
                c.execute(
                    "INSERT INTO parties (id, name) VALUES (?, ?)", (pid, pname)
                )
                matcher.learn_alias("party", pid, body.party_raw, c)
                sauda.party = PartyRef(raw=body.party_raw, id=pid, name=pname,
                                       status="resolved")
            elif ref.status == "resolved":
                ref.raw = body.party_raw
                sauda.party = ref
            else:
                sauda.party.raw = body.party_raw  # question stands till pick/create
        if body.kind is not None:
            sauda.kind = body.kind
        if body.pay_mode is not None:
            sauda.pay_mode = body.pay_mode
        if body.amount is not None:
            sauda.amount = max(body.amount, 0.0)
        if body.notes is not None:
            sauda.notes = body.notes
        for le in body.lines:
            if 0 <= le.index < len(sauda.lines):
                ln = sauda.lines[le.index]
                if le.name:
                    ln.raw_name = le.name
                if le.make_item and ln.raw_name.strip():
                    # "+ naya banao": a new item ONLY on explicit owner say-so
                    kitab.create_sku(ln.raw_name, conn=c)
                if le.qty is not None:
                    ln.qty = le.qty
                if le.rate is not None:
                    ln.rate, ln.rate_source = le.rate, "spoken"

    spoken = db.get_conn().execute(
        "SELECT raw_text FROM utterances WHERE id = ?", (row["utterance_id"],)
    ).fetchone()["raw_text"]
    out = compose(draft_id, row["utterance_id"], spoken, sauda, row["extractor"])
    with db.tx() as c:
        c.execute(
            "UPDATE drafts SET sauda_json = ?, confidence = ?, questions_json = ?"
            " WHERE id = ?",
            (sauda.model_dump_json(), out.confidence,
             json.dumps(out.questions, ensure_ascii=False), draft_id),
        )
        c.execute(
            "INSERT INTO events (kind, subject_type, subject_id, payload_json)"
            " VALUES ('edited', 'draft', ?, ?)",
            (draft_id, json.dumps({"patches": body.model_dump(exclude_none=True)},
                                  ensure_ascii=False)),
        )
    return out
