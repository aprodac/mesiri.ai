"""Retention clients hold (UXA-12): what is left, when it is due, and what is only an estimate."""

import datetime
from decimal import Decimal

from mesiri.domains.billing.receivables import settle
from mesiri.domains.billing.retention import add_months, describe

TODAY = datetime.date(2026, 12, 29)


def _row(name, held="100", received="0", end=None, finish=None, months=None):
    return {"project_id": name, "project": name, "client_id": None, "client": None, "held": Decimal(held),
            "received": Decimal(received), "defects_end_on": end, "planned_finish": finish, "months": months}


def test_states_and_order():
    rows = describe([
        _row("back", received="100", end=TODAY), _row("later", end=datetime.date(2027, 1, 29)),
        _row("none"), _row("soon", end=datetime.date(2027, 1, 28)), _row("today", end=TODAY),
        _row("over", held="87800", received="40000", end=datetime.date(2026, 12, 1))], TODAY)
    assert [(r["project"], r["state"], r["days_to_due"]) for r in rows] == [
        ("over", "due", -28), ("today", "due", 0), ("soon", "soon", 30), ("later", "held", 31), ("none", "no_date", None),
        ("back", "received", 0)]
    assert rows[0]["left"] == Decimal("47800")


def test_an_estimate_is_never_a_due_day():
    [past] = describe([_row("p", finish=datetime.date(2025, 8, 31), months=6)], TODAY)
    assert (past["state"], past["due_on"], past["expected_on"]) == ("no_date", None, datetime.date(2026, 2, 28))
    [no_term] = describe([_row("p", finish=TODAY)], TODAY)
    assert no_term["expected_on"] is None
    [fixed] = describe([_row("p", end=TODAY, finish=TODAY, months=12)], TODAY)
    assert fixed["expected_on"] is None


def test_released_more_than_held_is_never_below_zero():
    [r] = describe([_row("p", received="150")], TODAY)
    assert (r["left"], r["state"]) == (0, "received")


def test_months_end_on_a_real_day():
    assert add_months(datetime.date(2026, 12, 15), 12) == datetime.date(2027, 12, 15)
    assert add_months(datetime.date(2027, 8, 31), 6) == datetime.date(2028, 2, 29)
    assert add_months(TODAY, 0) == TODAY


def test_retention_released_is_neither_a_bill_payment_nor_an_advance():
    out = settle([{"id": 1, "project_id": "p", "bill_date": TODAY, "net": Decimal(1000), "status": "certified"}],
                 [{"kind": "retention", "ra_bill_id": None, "project_id": "p", "amount": Decimal(50)}], TODAY)
    assert out["bills"][0]["left"] == 1000 and not out["unapplied"] and not out["advance_received"]
