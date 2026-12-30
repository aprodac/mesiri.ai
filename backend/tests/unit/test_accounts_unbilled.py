"""ACC-15: deliveries with no supplier bill at a month's end (posting.unbilled_months / unbilled_entries), pure."""

from __future__ import annotations

import datetime
from decimal import Decimal

from mesiri.domains.accounts import posting

D, day = Decimal, datetime.date
TODAY = day(2026, 12, 15)


def _d(date, amount="1000", billed_on=None, site="s"):
    return {"project_id": "p", "site_id": site, "date": date, "amount": D(amount), "billed_on": billed_on}


def test_a_delivery_is_owed_at_every_month_end_until_its_bill_and_as_of_today_in_the_running_month():
    out = posting.unbilled_months([_d(day(2026, 10, 20))], TODAY)
    assert [(k[2], v["day"]) for k, v in out.items()] == [
        (day(2026, 10, 1), day(2026, 10, 31)), (day(2026, 11, 1), day(2026, 11, 30)), (day(2026, 12, 1), TODAY)]


def test_the_bills_own_date_ends_it():
    billed_later = posting.unbilled_months([_d(day(2026, 10, 20), billed_on=day(2026, 11, 5))], TODAY)
    assert [k[2] for k in billed_later] == [day(2026, 10, 1)]
    assert posting.unbilled_months([_d(day(2026, 10, 20), billed_on=day(2026, 10, 28))], TODAY) == {}
    assert posting.unbilled_months([_d(day(2026, 10, 20), billed_on=day(2026, 9, 30))], TODAY) == {}


def test_a_site_and_month_is_one_figure():
    out = posting.unbilled_months([_d(day(2026, 12, 1)), _d(day(2026, 12, 9), "250.50"), _d(day(2026, 12, 9), "5", site=None)],
                                  TODAY)
    assert out[("p", "s", day(2026, 12, 1))] == {"day": TODAY, "amount": D("1250.50"), "deliveries": 2}
    assert out[("p", None, day(2026, 12, 1))]["deliveries"] == 1


def test_the_entry_is_reversed_on_the_1st_and_both_balance():
    main, back = posting.unbilled_entries(day(2026, 10, 31), day(2026, 11, 1), "p", "s", "1000", "x")
    assert posting.balanced(main) and posting.balanced(back) and (main["date"], back["date"]) == (day(2026, 10, 31), day(2026, 11, 1))
    net = {}
    for ln in main["lines"] + back["lines"]:
        net[ln["ledger"]] = net.get(ln["ledger"], D(0)) + ln["debit"] - ln["credit"]
    assert set(net.values()) == {D(0)}
    assert main["lines"][0]["ledger"] == ("code", "materials_not_billed") and main["lines"][0]["debit"] == D("1000.00")


def test_a_running_month_has_no_reversal_and_nothing_owed_has_no_entry():
    assert [e["part"] for e in posting.unbilled_entries(TODAY, None, "p", "s", "10", "x")] == ["main"]
    assert posting.unbilled_entries(TODAY, None, "p", "s", "0", "x") == []
