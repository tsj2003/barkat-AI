"""GOLD hinglish bills — tests/gold/hinglish_bills.jsonl ka har case
parser par chalta hai. Naya friction = naya line is file me."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import rule_parser
from app.db import get_conn

GOLD_PATH = Path(__file__).resolve().parent / "gold" / "hinglish_bills.jsonl"
CASES = [json.loads(l) for l in GOLD_PATH.read_text(encoding="utf-8")
         .splitlines() if l.strip()]


def _check(d, exp):
    if "kind" in exp:
        assert d.kind == exp["kind"], f"kind {d.kind} != {exp['kind']}"
    if "party" in exp:
        got = (d.party.raw or d.party.name or "").lower()
        assert exp["party"] in got, f"party {got} != {exp['party']}"
    if "party_raw_in" in exp:
        got = (d.party.raw or "").lower()
        assert any(x in got for x in exp["party_raw_in"]), got
    if exp.get("kind") in ("sale", "return", "purchase",
                           "purchase_return"):
        assert d.lines, "zero-line goods draft MANA hai"
        ln = d.lines[0]
        if "item" in exp:
            assert exp["item"] in ln.raw_name.lower(), ln.raw_name
        if "qty" in exp:
            assert ln.qty == float(exp["qty"])
        if "rate" in exp:
            assert ln.rate == float(exp["rate"])
        if "pay" in exp:
            assert d.pay_mode == exp["pay"]
    if "amount" in exp:
        assert d.amount == float(exp["amount"])


@pytest.mark.parametrize("case", CASES, ids=[c["text"][:30] for c in CASES])
def test_gold_case(case):
    d, _ = rule_parser.parse(case["text"], get_conn())
    _check(d, case["expect"])


def test_mein_is_never_an_item():
    """'Dharmendra ko ₹90 Mein DTH supply Di' — 'mein' saaman NAHI."""
    d, _ = rule_parser.parse("Dharmendra ko ₹90 Mein DTH supply Di",
                             get_conn())
    for ln in d.lines:
        assert ln.raw_name.lower() not in ("mein", "me", "di", "supply",
                                           "ek", "do"), ln.raw_name
    assert d.lines[0].raw_name.lower() == "dth"


def test_di_is_sale_not_payment_when_item_present():
    d, _ = rule_parser.parse("Harjot ko 600 mein DTH di", get_conn())
    assert d.kind == "sale"
    assert d.kind != "payment"
