"""Paisa ke bol — receipt, payment, purchase, contra. Galat stamp se
poochhna behtar hai; isliye har kind ka apna shabd hota hai."""
from __future__ import annotations

from app import extract
from app.db import get_conn
from app.rule_parser import parse


def _parse(text: str):
    return parse(text, get_conn())


def test_ramesh_ne_5000_diye_is_a_receipt():
    sauda, q = _parse("Ramesh ne 5000 diye")
    assert sauda.kind == "receipt"
    assert sauda.amount == 5000.0
    assert sauda.party.id == "ramesh-hardware"
    assert sauda.pay_mode == "cash"                 # default: nakad samajho
    assert not any("rakam" in x.lower() for x in q)


def test_gupta_se_10_hazaar_aaye_upi_is_a_bank_receipt():
    sauda, _ = _parse("Gupta se 10 hazaar aaye UPI")
    assert sauda.kind == "receipt"
    assert sauda.amount == 10000.0
    assert sauda.party.id == "gupta-traders"
    assert sauda.pay_mode == "bank"


def test_transport_ko_800_diye_cash_is_a_payment():
    sauda, q = _parse("transport ko 800 diye cash")
    assert sauda.kind == "payment"
    assert sauda.amount == 800.0
    assert sauda.party.status == "unresolved"       # expense: +naya banao
    assert sauda.pay_mode == "cash"
    assert any("Transport" in x for x in q)


def test_mill_se_100_bag_350_pe_udhaar_is_a_purchase():
    sauda, _ = _parse("mill se 100 bag 350 pe udhaar")
    assert sauda.kind == "purchase"
    assert sauda.lines[0].raw_name == "bag"
    assert sauda.lines[0].qty == 100.0
    assert sauda.lines[0].rate == 350.0
    assert sauda.pay_mode == "udhaar"
    assert sauda.party.raw == "mill"                # supplier, unknown yet


def test_mill_ko_10_bag_vapas_is_a_purchase_return():
    sauda, _ = _parse("mill ko 10 bag vapas")
    assert sauda.kind == "purchase_return"
    assert sauda.lines[0].qty == 10.0


def test_pachas_hazaar_bank_mein_dale_is_contra_deposit():
    sauda, q = _parse("pachas hazaar bank mein dale")
    assert sauda.kind == "contra"
    assert sauda.amount == 50000.0
    assert sauda.pay_mode == "cash"                 # cash drawer pays
    assert sauda.party.status == "unresolved" and not sauda.party.raw
    assert not any("kaun" in x.lower() for x in q)  # no party question
    assert q == []                                  # amount heard -> no questions


def test_bees_hazaar_bank_se_nikaale_is_contra_withdrawal():
    sauda, _ = _parse("bees hazaar bank se nikaale")
    assert sauda.kind == "contra"
    assert sauda.amount == 20000.0
    assert sauda.pay_mode == "bank"                 # bank drawer pays


def test_sales_utterances_are_never_money_moves():
    for text in ("Ramesh ko 40 bag 380 pe udhaar",
                 "Gupta ji 2 box 1500 cash",
                 "return 3 bag Ramesh"):
        sauda, _ = _parse(text)
        assert sauda.kind in ("sale", "return"), text
        assert sauda.amount is None


def test_receipt_without_amount_asks():
    d = extract.hear("Ramesh ne diye cash")
    assert d.kind == "receipt"
    assert any("rakam" in q.lower() for q in d.questions)
