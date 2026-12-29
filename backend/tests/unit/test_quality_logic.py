"""Quality rules (QC-01): when a check can be passed, and where a set of cubes stands."""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytest

from mesiri.domains.quality import logic, reminders

CAST = datetime.date(2026, 12, 1)


def _points(*answers):
    return [{"text": f"p{i}", "answer": a} for i, a in enumerate(answers)]


@pytest.mark.parametrize(("answers", "state", "why"), [
    (("ok", None), "open", "1 still to check"),
    (("ok", "not_ok", None), "not_ok", "1 not OK"),
    (("ok", "na"), "ready", None),
    ((), "open", "Add a point"),
])
def test_a_check_passes_only_when_every_point_is_ok_or_does_not_apply(answers, state, why):
    points = _points(*answers)
    assert logic.state(points, passed=False) == state
    said = logic.why_not_pass(points)
    assert (said is None) if why is None else said.startswith(why)


def test_ready_checklists_are_short_and_leave_room_for_more():
    for key, (title, points) in logic.CHECKLISTS.items():
        assert title and 4 <= len(points) <= 8, key
        assert len(set(points)) == len(points) and all(len(p) <= 60 for p in points), key


@pytest.mark.parametrize(("s7", "s28", "days", "state", "age"), [
    (None, None, 3, "waiting", 7),
    (None, None, 7, "due", 7),
    (None, None, 28, "due", 28),          # a missed 7-day test cannot be done any more
    (Decimal("18"), None, 10, "waiting", 28),
    (Decimal("16.24"), None, 10, "early_low", 28),   # under 65% of 25
    (Decimal("16.25"), None, 10, "waiting", 28),
    (Decimal("12"), None, 28, "due", 28),
    (None, Decimal("25"), 30, "passed", None),
    (Decimal("20"), Decimal("24.99"), 30, "low", None),
])
def test_where_a_set_of_cubes_stands(s7, s28, days, state, age):
    got = logic.cube_state(25, CAST, s7, s28, CAST + datetime.timedelta(days=days))
    assert (got["state"], got["due_age"]) == (state, age)


def test_the_reminder_says_what_where_and_since_when():
    cube = {"age": 7, "due_on": CAST + datetime.timedelta(days=7), "cast_on": CAST, "title": "First floor slab",
            "grade": 25, "project_name": "Villa", "site_name": None}
    assert "due today" in reminders.message(cube, cube["due_on"])
    late = reminders.message(cube, cube["due_on"] + datetime.timedelta(days=1))
    assert "due since 8 Dec" in late and "First floor slab (M25), Villa, cast 1 Dec." in late
