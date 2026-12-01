"""Papa ji HINDI bolega — Chrome Devanagari likhega. Parser ko dono aane
chahiye. Ye test screenshot-wali asli galti se bana hai (party 'पर' ban
gayi thi, item 'उधर' ban gaya tha)."""
from __future__ import annotations

from app import rule_parser
from app.db import get_conn


def test_devanagari_screenshot_sentence_parses():
    s, q = rule_parser.parse("रमेश को 40 बाग 380 पर उधर", get_conn())
    assert s.kind == "sale"
    assert s.party.status == "resolved" and s.party.name.startswith("Ramesh")
    assert s.lines[0].raw_name == "bag"
    assert s.lines[0].qty == 40.0
    assert s.lines[0].rate == 380.0
    assert s.pay_mode == "udhaar"
    assert q == []


def test_devanagari_digits_and_udhaar_spelling():
    s, _ = rule_parser.parse("रमेश को ४० बाग ३८० पर उधार", get_conn())
    assert s.lines[0].qty == 40.0
    assert s.lines[0].rate == 380.0
    assert s.pay_mode == "udhaar"


def test_spoken_rate_pattern_chhe_sau_rupaye_mein():
    s, _ = rule_parser.parse(
        "hello rajesh ko chhe sau rupaye mein ek chiller di", get_conn())
    assert s.kind == "sale"
    assert s.party.name == "Rajesh"            # unresolved — sawaal aayega
    assert s.lines[0].raw_name == "chiller"
    assert s.lines[0].qty == 1.0
    assert s.lines[0].rate == 600.0            # chhe sau = 600, "mein" = rate


def test_word_number_qty_and_ka_rate():
    s, _ = rule_parser.parse("ramesh ko do bag 250 ka cash", get_conn())
    assert s.lines[0].qty == 2.0
    assert s.lines[0].rate == 250.0
    assert s.pay_mode == "cash"


def test_tees_rupaye_ka_switch_hear_stamps_thirty():
    from app import extract, kitab, stamping
    kitab.create_sku("Switch", unit="pcs", aliases=["switch"])
    d = extract.hear("Raj ko tees rupaye ka switch diya")
    assert d.lines[0].raw_name == "switch"
    assert d.lines[0].qty == 1.0
    assert d.lines[0].rate == 30.0
    assert d.totals.grand_total_paise == 3000
    assert not any("matra" in q.lower() for q in d.questions)
    stamping.stamp(d.draft_id)


def test_tees_rupaye_ka_switch_is_one_piece_not_ka_switch():
    """'Raj ko tees rupaye ka switch diya' — qty 1, naam switch, bhav 30.
    Catalog me switch ho to bhi 'ka' item me nahi ghusega."""
    from app import kitab
    kitab.create_sku("Switch", unit="pcs", aliases=["switch"])
    s, q = rule_parser.parse("Raj ko tees rupaye ka switch diya", get_conn())
    assert s.kind == "sale"
    assert s.lines[0].raw_name == "switch"
    assert s.lines[0].qty == 1.0
    assert s.lines[0].rate == 30.0
    assert not any("matra" in x.lower() for x in q)
