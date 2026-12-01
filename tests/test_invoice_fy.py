"""Invoice series follows shop.fy_start_month, not the calendar year alone."""
from __future__ import annotations

from datetime import date

from app import extract, stamping
from app.db import get_conn


def test_fy_of_april_start():
    assert stamping.fy_of(date(2026, 4, 1), 4) == 2026
    assert stamping.fy_of(date(2026, 9, 3), 4) == 2026
    assert stamping.fy_of(date(2027, 3, 31), 4) == 2026
    assert stamping.fy_of(date(2027, 4, 1), 4) == 2027
    assert stamping.fy_of(date(2026, 1, 15), 1) == 2026
    assert stamping.fy_of(date(2026, 12, 31), 1) == 2026


def test_stamp_uses_shop_fy_not_calendar_in_march(monkeypatch):
    get_conn().execute("UPDATE shop SET fy_start_month = 4 WHERE id = 1")
    get_conn().commit()

    class Mar(date):
        @classmethod
        def today(cls):
            return cls(2027, 3, 15)

    monkeypatch.setattr(stamping, "date", Mar)
    d = extract.hear("Ramesh ko 1 bag 100 pe cash")
    s = stamping.stamp(d.draft_id)
    assert s.number.endswith("-2026")
    row = get_conn().execute(
        "SELECT fy_year FROM instruments WHERE number = ?", (s.number,)
    ).fetchone()
    assert row["fy_year"] == 2026


def test_new_fy_restarts_sequence(monkeypatch):
    d1 = extract.hear("Ramesh ko 1 bag 100 pe cash")
    s1 = stamping.stamp(d1.draft_id)
    this_fy = stamping.fy_of(date.today(), 4)
    assert s1.number == f"A1-{this_fy}"

    class Apr(date):
        @classmethod
        def today(cls):
            return cls(this_fy + 1, 4, 1)

    monkeypatch.setattr(stamping, "date", Apr)
    d2 = extract.hear("Ramesh ko 1 bag 100 pe cash")
    s2 = stamping.stamp(d2.draft_id)
    assert s2.number == f"A1-{this_fy + 1}"
    assert s2.number.startswith("A1-")
