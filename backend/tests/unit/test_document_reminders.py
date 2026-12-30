"""DOC-06: when a paper's expiry reminder is due, and what it says."""

import datetime as dt

import pytest

from mesiri.domains.documents.reminders import mark_for, message

TODAY = dt.date(2026, 11, 18)


@pytest.mark.parametrize(("left", "mark"), [(16, None), (15, 15), (4, 15), (3, 3), (0, 3), (-1, None)])
def test_two_reminders_then_nothing(left, mark):
    assert mark_for(TODAY + dt.timedelta(days=left), TODAY) == mark


def test_it_names_the_paper_the_project_and_the_day():
    assert message("Building permit", "Green Villa", dt.date(2026, 12, 3), TODAY).startswith(
        "📄 *Building permit* for Green Villa runs out on Thu 3 Dec (15 days left).")
    assert "runs out tomorrow." in message("Permit", "P", TODAY + dt.timedelta(days=1), TODAY)
    assert "runs out today." in message("Permit", "P", TODAY, TODAY)
