"""SELF-LEARN LOOP — chhota, <30s, bina GPU, bina HF login.

Numbers naape jaate hain, haath se nahi likhe jaate: student ko sach me
train kiya jaata hai aur teacher (constitution) se agreement naapa jaata
hai. Bounds imandaar hain — ye test loop ZINDA hon ka saboot hai, quality
ka nahi (quality ka kaam bade rows/base ka hai).
"""
from __future__ import annotations

import pytest

torch = pytest.importorskip("torch", reason="unit trainer torch maangta hai")

from scripts.self_learn import run, scramble                 # noqa: E402


def test_scramble_keeps_meaning_changes_surface():
    assert scramble("ramesh ko 40 chawal 380 pe udhaar") != \
        "ramesh ko 40 chawal 380 pe udhaar"          # surface badla
    assert scramble("bank mein pachas hazaar dale") == \
        "bank mein pachas hazaar dale"               # kuch nahi badla to wahi


def test_self_learn_loop_runs_and_reports_honest_numbers():
    m = run(rows_n=60, epochs=60, seed=7)
    # structure: saare numbers maujood, range me
    for key in ("json_valid_pct", "full_agreement_pct", "kind_acc_pct",
                "cycle_consistency_pct", "teacher_confident"):
        assert key in m, key
    assert 0.0 <= m["json_valid_pct"] <= 100.0
    assert 0.0 <= m["full_agreement_pct"] <= 100.0
    assert m["rows_train"] == 45 and m["rows_held"] == 15   # 75/25 split
    assert m["student_final_loss"] > 0.0
    # loop zinda: student ne kuch to seekha hoga — JSON valid rate zero
    # nahi ho sakta jab tak generator templates parikh (chhota) hai
    assert m["json_valid_pct"] > 0.0, "student ne valid JSON banana seekha hi nahi"


def test_self_learn_is_deterministic():
    a = run(rows_n=40, epochs=30, seed=3)
    b = run(rows_n=40, epochs=30, seed=3)
    assert a == b
