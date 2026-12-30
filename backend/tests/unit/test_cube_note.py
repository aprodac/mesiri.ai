"""QC-01 / ST-15: the cube test note in each language, pure."""

import datetime

import pytest

from mesiri.domains.quality.reminders import message

DUE = datetime.date(2026, 12, 7)
CUBE = {"age": 7, "due_on": DUE, "cast_on": datetime.date(2026, 11, 30), "title": "First-floor slab", "grade": 25,
        "project_name": "Villa", "site_name": "Block A"}


def test_english_says_today_or_since():
    assert message(CUBE, DUE) == (
        "🧊 *7-day cube test due today*\nFirst-floor slab (M25), Villa · Block A, cast 30 Nov.\n"
        "When the lab report comes, add the strength on Quality checks on the dashboard.")
    assert "due since 7 Dec*" in message(CUBE, DUE + datetime.timedelta(2))


@pytest.mark.parametrize("language", ["manglish", "malayalam"])
def test_other_languages_carry_the_same_facts(language):
    for day in (DUE, DUE + datetime.timedelta(1)):
        note = message(CUBE, day, language)
        assert all(x in note for x in ("7-", "First-floor slab (M25)", "Villa · Block A", "30 Nov", "Quality checks"))
        assert "{" not in note and ("7 Dec" in note) == (day > DUE)
