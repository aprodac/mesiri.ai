"""ST-15: the office's material and permit notes in English, Manglish and Malayalam, with the same facts in each."""

from __future__ import annotations

import datetime

import pytest

from mesiri.domains.documents.reminders import message as paper_message
from mesiri.domains.materials.plan_reminders import order_message
from mesiri.domains.materials.stock_count import due_message
from mesiri.domains.materials.stock_levels import note

D = datetime.date
TODAY = D(2026, 11, 10)
ORDER = {"material": "Cement", "unit": "bags", "short_by": "68", "short_day": D(2026, 11, 15), "on_hand": "100",
         "on_order": "20", "order_by": D(2026, 11, 7), "supplier": "Malabar", "lead_days": 5, "lead_known": True}
LOW = {"site_id": "s1", "site_name": "Block A", "material": "Cement", "closing": "40", "unit": "bags", "min_qty": "100",
       "to_order": "160", "covered_by": None}


@pytest.mark.parametrize("language", ["english", "manglish", "malayalam"])
def test_every_language_carries_the_same_facts(language):
    order = order_message("Villa", [ORDER] * 7, TODAY, language)
    assert all(x in order for x in ("*Villa*", "*Cement*", "68 bags", "Sun 15 Nov", "120", "Sat 7 Nov", "Malabar", "5"))
    low = note("Villa", [LOW], "https://app", language)
    assert all(x in low for x in ("Block A", "Cement 40 bags", "100", "160", "make=request", "make=rfq"))
    count = due_message("Villa", [{"name": "Block A", "last": None}, {"name": "B", "last": D(2026, 10, 1)}], language)
    assert all(x in count for x in ("Block A", "01 Oct", "30", '"count: cement 92 bags"'))
    paper = paper_message("Building permit", "Villa", D(2026, 11, 25), TODAY, language)
    assert all(x in paper for x in ("*Building permit*", "Villa", "Wed 25 Nov", "15"))
    assert "{" not in order + low + count + paper


def test_a_permit_running_out_today_or_tomorrow_says_so_in_each_language():
    said = [paper_message("P", "V", TODAY + datetime.timedelta(days=n), TODAY, lang)
            for lang in ("manglish", "malayalam") for n in (0, 1)]
    assert [w in s for w, s in zip(("innu", "naale", "ഇന്ന്", "നാളെ"), said, strict=True)] == [True] * 4
