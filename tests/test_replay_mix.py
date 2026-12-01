"""REPLAY MIXER — gold aane par 70/20/10, aaj 0/70/30. Deterministic."""
from __future__ import annotations

import json

import pytest

from scripts.mix_replay import WITHOUT_GOLD, WITH_GOLD, mix


def _rows(tag: str, n: int) -> list[dict]:
    return [{"task": "sauda", "source": tag, "text": f"{tag} {i}"}
            for i in range(n)]


def test_with_gold_weights_respected():
    pools = {"gold": _rows("gold", 700), "silver": _rows("silver", 200),
             "skill": _rows("skill", 100)}
    rows, got, starved = mix(pools, WITH_GOLD, max_n=1000, seed=1)
    assert not starved
    assert got["gold"] == 700 and got["silver"] == 200 and got["skill"] == 100
    assert len(rows) == 1000


def test_without_gold_when_pool_absent():
    pools = {"gold": [], "silver": _rows("silver", 700),
             "skill": _rows("skill", 300)}
    rows, got, starved = mix(pools, WITHOUT_GOLD, max_n=1000, seed=1)
    assert got["gold"] == 0
    assert got["silver"] == 700 and got["skill"] == 300


def test_starved_pool_redistributes_honestly():
    pools = {"gold": [], "silver": _rows("silver", 5),     # chhota pool
             "skill": _rows("skill", 1000)}
    rows, got, starved = mix(pools, WITHOUT_GOLD, max_n=1000, seed=1)
    assert "silver" in starved                 # chupchaap jhooth nahi
    assert got["silver"] == 5
    assert got["skill"] == 995
    assert len(rows) == 1000


def test_deterministic_same_seed():
    pools = {"gold": [], "silver": _rows("silver", 100),
             "skill": _rows("skill", 400)}
    a, _, _ = mix(dict(pools), WITHOUT_GOLD, 300, seed=42)
    b, _, _ = mix(dict(pools), WITHOUT_GOLD, 300, seed=42)
    assert a == b


def test_empty_pools_refuse_to_lie():
    with pytest.raises(SystemExit):
        mix({"gold": [], "silver": [], "skill": []}, WITHOUT_GOLD, 10, 0)


def test_rows_are_valid_json_roundtrip():
    pools = {"gold": [], "silver": _rows("silver", 10),
             "skill": _rows("skill", 20)}
    rows, _, _ = mix(pools, WITHOUT_GOLD, 30, seed=0)
    for r in rows:
        assert json.loads(json.dumps(r))["source"] in ("silver", "skill")
