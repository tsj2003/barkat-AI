"""The five utterances from the brief. The ear must hear them, or say why not."""
from __future__ import annotations

from app import extract, rule_parser, stamping
from app.db import get_conn


def parse(text: str):
    return rule_parser.parse(text, get_conn())


def test_ramesh_ko_40_bag_380_pe_udhaar():
    sauda, questions = parse("Ramesh ko 40 bag 380 pe udhaar")
    assert sauda.party.status == "resolved"
    assert sauda.party.id == "ramesh-hardware"
    assert len(sauda.lines) == 1
    assert sauda.lines[0].qty == 40.0
    assert sauda.lines[0].rate == 380.0
    assert sauda.pay_mode == "udhaar"
    assert questions == []


def test_gupta_ji_2_box_1500_cash():
    sauda, questions = parse("Gupta ji 2 box 1500 cash")
    assert sauda.party.id == "gupta-traders"
    assert sauda.lines[0].qty == 2.0
    assert sauda.lines[0].rate == 1500.0
    assert sauda.pay_mode == "cash"
    assert questions == []


def test_two_lines_one_bhav_for_the_lot():
    sauda, _ = parse("Ramesh 10 bag aur 5 box 200 pe, udhaar")
    assert [ln.qty for ln in sauda.lines] == [10.0, 5.0]
    assert all(ln.rate == 200.0 for ln in sauda.lines)
    assert sauda.pay_mode == "udhaar"


def test_kal_wala_never_invents_a_rate():
    sauda, _ = parse("usko 20 piece, rate kal wala")
    assert sauda.party.status == "unresolved"
    assert sauda.lines[0].qty == 20.0
    assert sauda.lines[0].rate is None            # not invented, not guessed
    assert sauda.lines[0].wanted_last_rate is True


def test_kal_wala_uses_last_rate_when_shop_knows_it():
    get_conn().execute("UPDATE skus SET last_rate = 210 WHERE id = 'sku-pcs'")
    get_conn().commit()
    draft = extract.hear("usko 20 piece, rate kal wala")
    assert draft.lines[0].rate == 210.0
    assert draft.lines[0].sku.id == "sku-pcs"
    assert not any("kal-wala" in q for q in draft.questions)


def test_return_is_a_first_class_sauda():
    sauda, _ = parse("return 3 bag Ramesh")
    assert sauda.kind == "return"
    assert sauda.party.id == "ramesh-hardware"
    assert sauda.lines[0].qty == 3.0

    draft = extract.hear("return 3 bag Ramesh")   # bag last_rate 380 fills in
    assert draft.questions == []
    out = stamping.stamp(draft.draft_id)
    assert out.khata.entry_type == "credit"       # a return, not a negative hack


def test_spoken_number_words():
    f = rule_parser.parse_number_text
    assert f("dedh sau") == 150
    assert f("paune chaar sau") == 375
    assert f("sava paanch sau") == 525
    assert f("dhaai hazaar") == 2500
    assert f("aadha") == 0.5
