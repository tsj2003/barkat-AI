"""Training-khaad ki jaanch — bina network ke. Generator deterministic
hai; converters chhote fixture strings par test hote hain."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.build_training_mix import (PlugSauda, PLUG_KINDS,
                                        convert_comi_ner, convert_hinglish_top,
                                        convert_massive, gen_sauda)
import pytest


# ------------------------------------------------------------- generator --

def test_generator_is_deterministic_and_valid():
    a = gen_sauda(200, seed=7)
    b = gen_sauda(200, seed=7)
    assert a == b                                   # same seed, same data
    for rec in a:
        PlugSauda.model_validate(rec["sauda"])      # fail -> test fails
        assert rec["text"].strip()


def test_generator_covers_every_kind_and_pay_mode():
    rows = gen_sauda(600, seed=1)
    kinds = {r["sauda"]["kind"] for r in rows}
    assert kinds == set(PLUG_KINDS)
    modes = {r["sauda"]["pay_mode"] for r in rows}
    assert modes == {"cash", "udhaar", "bank"}


def test_generator_contract_details():
    rows = gen_sauda(600, seed=3)
    for r in rows:
        s = r["sauda"]
        if s["kind"] in ("receipt", "payment", "contra"):
            # paisa wale saude me lines nahi hoti — amount owner ke unglion
            # se aata hai, model kabhi soch-kar rate nahi banata
            assert s["lines"] == []
        else:
            assert s["lines"], f"{s['kind']} me line honi chahiye"
            for ln in s["lines"]:
                assert set(ln) == {"raw_name", "qty", "rate"}
                assert ln["rate"] is None or ln["rate"] > 0
                assert ln["qty"] > 0
        if s["kind"] == "contra":
            assert s["party_raw"] == ""             # contra ka party nahi
    # Hindi shabdon wali qty bhi aani chahiye (munim dono sunta hai)
    texts = " ".join(r["text"] for r in rows)
    assert "pachas" in texts or "bees" in texts or "paanch" in texts


def test_generator_needs_vocab_file(tmp_path, monkeypatch):
    from scripts import build_training_mix as btm
    monkeypatch.setattr(btm, "VOCAB_PATH", tmp_path / "nahi.json")
    with pytest.raises(RuntimeError):
        gen_sauda(1, seed=0)                        # chupke hardcode NAHI


def test_generator_text_and_sauda_agree():
    """SABSE PAKKA jaanch: jo number text me bola, wahi sauda me hai.
    (Ek dafe randint do baar chal gaya tha — '22 namak' vs qty 18. Ye
    test us zeher ko pakadta hai.)"""
    from scripts.build_training_mix import VOCAB_PATH
    vocab = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
    rows = gen_sauda(1500, seed=11)
    for r in rows:
        text = r["text"].lower()
        s = r["sauda"]
        for ln in s["lines"]:
            qty = ln["qty"]

            def qty_in_text(q=qty, t=text):
                if f" {int(q)} " in f" {t} ":
                    return True
                # Hindi shabd branch: jis shabd ka matlab yeh number ho
                return any(int(n) == int(q) and f" {w} " in f" {t} "
                           for w, n in vocab["qty_words"].items())

            assert qty_in_text(), f"qty {qty} text me nahi: {r['text']}"
            if ln["rate"] is not None:
                assert f" {int(ln['rate'])} " in f" {text} ", \
                    f"rate {ln['rate']} text me nahi: {r['text']}"
        # party text me honi chahiye (contra me party nahi hota)
        if s["party_raw"]:
            assert s["party_raw"].lower() in text, \
                f"party '{s['party_raw']}' text me nahi: {r['text']}"


# ------------------------------------------------------------ converters --

def test_convert_massive_quality_gate_and_slots():
    raw = "\n".join([
        json.dumps({
            "utt": "शुक्रवार को सुबह नौ बजे मुझे जगा दो",
            "intent": "alarm_set",
            "annot_utt": "[date : शुक्रवार] को सुबह [time : नौ बजे] मुझे जगा दो",
            "judgments": [{"intent_score": 1, "slots_score": 1},
                          {"intent_score": 1, "slots_score": 1}],
        }),
        json.dumps({                      # kharab quality -> chhod diya
            "utt": "galat", "intent": "x", "annot_utt": "",
            "judgments": [{"intent_score": 0, "slots_score": 0},
                          {"intent_score": 0, "slots_score": 0}],
        }),
    ]) + "\n"
    p = Path(tmp := __import__("tempfile").mkdtemp()) / "hi.jsonl"
    p.write_text(raw, encoding="utf-8")
    rows = convert_massive(p)
    assert len(rows) == 1
    assert rows[0]["task"] == "slotfill"
    assert rows[0]["intent"] == "alarm_set"
    assert rows[0]["slots"]["date"] == ["शुक्रवार"]
    assert rows[0]["slots"]["time"] == ["नौ बजे"]


def test_convert_hinglish_top_skips_empty_parse():
    p = Path(__import__("tempfile").mkdtemp()) / "h.tsv"
    p.write_text(
        "en_query\tcs_query\ten_parse\tcs_parse\tdomain\n"
        "set alarm\talarm lagao\t[IN:CREATE_ALARM set [SL:ALARM_NAME alarm ] ]\t"
        "[IN:CREATE_ALARM alarm [SL:ALARM_NAME lagao ] ]\talarm\n"
        "khaali\tkhaali\t\t\talarm\n",
        encoding="utf-8")
    rows = convert_hinglish_top([p])
    assert len(rows) == 1
    assert rows[0]["text"] == "alarm lagao"
    assert rows[0]["parse"].startswith("[IN:CREATE_ALARM")


def test_convert_comi_ner_majority_vote():
    p = Path(__import__("tempfile").mkdtemp()) / "n.csv"
    p.write_text(
        'Sentences,Annotated by: Annotator 1,Annotated by: Annotator 2,'
        'Annotated by: Annotator 3\n'
        '"ramesh sharma ko bolo","[{\'word\': \'ramesh\', \'entity\': '
        '\'PERSON\'}, {\'word\': \'sharma\', \'entity\': \'PERSON\'}, '
        '{\'word\': \'ko\', \'entity\': \'X\'}, {\'word\': \'bolo\', '
        '\'entity\': \'X\'}]","[{\'word\': \'ramesh\', \'entity\': '
        '\'PERSON\'}, {\'word\': \'sharma\', \'entity\': \'X\'}, '
        '{\'word\': \'ko\', \'entity\': \'X\'}, {\'word\': \'bolo\', '
        '\'entity\': \'X\'}]","[{\'word\': \'ramesh\', \'entity\': '
        '\'PERSON\'}, {\'word\': \'sharma\', \'entity\': \'PERSON\'}, '
        '{\'word\': \'ko\', \'entity\': \'X\'}, {\'word\': \'bolo\', '
        '\'entity\': \'X\'}]"\n',
        encoding="utf-8")
    rows = convert_comi_ner([p])
    assert len(rows) == 1
    assert rows[0]["entities"] == [{"text": "ramesh sharma",
                                    "type": "PERSON"}]
