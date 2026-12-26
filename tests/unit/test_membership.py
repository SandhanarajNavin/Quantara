from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from quantara.data.membership import (
    Replacement,
    build_spells,
    current_members_only,
    load_spells,
    members_on,
    point_in_time,
)


def test_build_spells_walks_changes_backwards():
    current = {"A", "C"}
    changes = [Replacement(date(2020, 1, 1), "B", "C"), Replacement(date(2022, 1, 1), "A2", "A")]
    # before 2022-01-01 A2 (not A) was a member, before 2020-01-01 B (not C)
    sp = build_spells(current, changes)
    assert members_on(sp, date(2019, 12, 31)) == {"A2", "B"}
    assert members_on(sp, date(2020, 1, 1)) == {"A2", "C"}
    assert members_on(sp, date(2021, 12, 31)) == {"A2", "C"}
    assert members_on(sp, date(2022, 1, 1)) == {"A", "C"}


def test_inconsistent_history_is_rejected():
    # D is said to join but is not a current member
    with pytest.raises(ValueError, match="not a member"):
        build_spells({"A"}, [Replacement(date(2020, 1, 1), "B", "D")])
    # B is said to leave but is still a current member
    with pytest.raises(ValueError, match="member afterwards"):
        build_spells({"A", "B"}, [Replacement(date(2020, 1, 1), "B", "A")])


def test_point_in_time_filter_uses_dates():
    sp = build_spells({"A"}, [Replacement(date(2020, 1, 1), "B", "A")])
    df = pl.DataFrame(
        {
            "date": [date(2019, 12, 31), date(2020, 1, 1)] * 2,
            "symbol": ["A", "A", "B", "B"],
            "x": [1, 2, 3, 4],
        }
    )
    out = point_in_time(df, sp).sort("date", "symbol")
    assert out.select("date", "symbol").rows() == [
        (date(2019, 12, 31), "B"),
        (date(2020, 1, 1), "A"),
    ]
    assert current_members_only(df, sp, date(2021, 1, 1))["symbol"].unique().to_list() == ["A"]


def test_real_history_always_has_50_members_and_known_facts():
    sp = load_spells()
    day = date(2016, 1, 4)
    while day <= date(2026, 12, 24):
        assert len(members_on(sp, day)) == 50, day
        day = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
    assert "CAIRN" in members_on(sp, date(2016, 1, 4))
    assert "TRENT" not in members_on(sp, date(2024, 9, 29))
    assert "TRENT" in members_on(sp, date(2024, 9, 30))
    assert "WIPRO" in members_on(sp, date(2026, 9, 29))
    assert "WIPRO" not in members_on(sp, date(2026, 9, 30))
    assert "BSE" in members_on(sp, date(2026, 12, 24))
