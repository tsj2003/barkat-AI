"""SILVER — constitution teacher ke test. Koi cloud, koi plug nahi."""
from __future__ import annotations

from pathlib import Path

from scripts.build_training_mix import gen_sauda
from scripts.silver_from_teacher import make_book, mine, sauda_of


def _book(tmp_path: Path):
    make_book(tmp_path / "book.db")


def test_teacher_resolves_clean_sauda(tmp_path):
    _book(tmp_path)
    sauda, questions = sauda_of("ramesh ko 40 chawal 380 pe udhaar")
    assert sauda is not None and questions == []
    assert sauda["kind"] == "sale"
    assert sauda["party_raw"].lower().startswith("ramesh")
    assert sauda["lines"][0]["qty"] == 40.0
    assert sauda["lines"][0]["rate"] == 380.0
    assert sauda["pay_mode"] == "udhaar"


def test_teacher_accepts_cash_walkin_without_ledger(tmp_path):
    _book(tmp_path)
    sauda, questions = sauda_of("zoroastar ko 5 chawal 100 cash")
    assert sauda is not None and questions == []
    assert sauda["party_raw"].lower().startswith("zoro")


def test_teacher_refuses_unknown_udhaar_party(tmp_path):
    _book(tmp_path)
    sauda, questions = sauda_of("zoroastar ko 5 chawal 100 pe udhaar")
    assert sauda is None and questions


def test_teacher_never_invents_rate(tmp_path):
    _book(tmp_path)
    sauda, questions = sauda_of("ramesh ko 40 chawal udhaar")   # bhav gaya
    assert sauda is None
    assert any("bhav" in q for q in questions)


def test_mine_splits_silver_and_disagreements(tmp_path):
    _book(tmp_path)
    texts = [r["text"] for r in gen_sauda(30, seed=5)]
    texts.append("zoroastar ko 3 chawal 100 pe udhaar")          # pakka disagree
    silver, disagree = mine(texts)
    assert len(silver) + len(disagree) == len(texts)
    assert all(r["source"] == "teacher_silver" for r in silver)
    assert all(r["task"] == "sauda" for r in silver)
    assert disagree[-1]["text"].startswith("zoroastar")
    assert any("kaun" in " ".join(d["questions"]).lower()
               or "party" in " ".join(d["questions"]).lower()
               for d in disagree)


def test_plug_stays_off_after_mining(tmp_path, monkeypatch):
    """Koi bhi haath laga ho — teacher constitution hai, rented plug nahi."""
    from app import settings
    _book(tmp_path)
    monkeypatch.setattr(settings, "extractor_llm", "openrouter")
    mine(["ramesh ko 2 chawal 100 cash"])
    assert settings.extractor_llm == "none"     # mine() ne zabardasti band kiya
