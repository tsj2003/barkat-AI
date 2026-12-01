"""STT noise / bhajan preamble — party jhooth mat banao; sauda padho."""
from __future__ import annotations

from app import extract


NOISY = (
    "Rakho sharanai Guru Ramdas rakho sharanai "
    "Do bread ke packet tees rupaye ke baad mein diye tees rupaye mein"
)


def test_chant_noise_not_party_bread_sale():
    d = extract.hear(NOISY)
    assert d.kind == "sale"
    raw = (d.party.raw or "").lower()
    assert raw not in ("rakho", "sharanai", "guru", "ramdas")
    assert not raw or "bread" not in raw
    assert d.lines, "items milne chahiye"
    ln = d.lines[0]
    assert "bread" in (ln.raw_name or "").lower()
    assert ln.qty == 2.0
    assert ln.rate == 30.0


def test_ramesh_still_party_before_qty():
    d = extract.hear("Ramesh 2 bag 100 pe cash")
    assert "ramesh" in (d.party.raw or "").lower() \
        or "ramesh" in (d.party.name or "").lower()


def test_eveready_torch_raghav_bhai_ko():
    """'Chhe ever ready ki torch Raghav bhai ko diya 90 rupaye ek'."""
    d = extract.hear(
        "Chhe ever ready ki torch Raghav bhai ko diya 90 rupaye ek")
    assert "raghav" in (d.party.raw or "").lower()
    assert "bhai" not in (d.party.raw or "").lower() or "raghav" in (
        d.party.raw or "").lower()
    assert d.lines
    ln = d.lines[0]
    name = (ln.raw_name or "").lower()
    assert "torch" in name
    assert "eveready" in name or ("ever" in name and "ready" in name)
    assert ln.qty == 6.0
    assert ln.rate == 90.0
