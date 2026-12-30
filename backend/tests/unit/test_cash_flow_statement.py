"""ACC-18: the past period's cash flow statement (domains/accounts/cashstatement.py), pure."""

from __future__ import annotations

from decimal import Decimal as D

from mesiri.domains.accounts import chart
from mesiri.domains.accounts.cashstatement import layout, place, split

GROUPS = [{"id": code, "parent_id": parent, "code": code, "name": name} for code, name, _nature, parent in chart.GROUPS]
GROUPS.append({"id": "office", "parent_id": "indirect_expenses", "code": None, "name": "Office"})  # one they added
LEDGERS = {code: {"name": name, "group_id": group, "code": code} for code, name, group, _notes in chart.LEDGERS}
LEDGERS |= {k: {"name": k, "group_id": g, "code": None} for k, g in (
    ("client", "sundry_debtors"), ("vendor", "sundry_creditors"), ("rent", "office"), ("mixer", "fixed_assets"),
    ("term loan", "loans"), ("deposit", "deposits"))}


def _rows(out: dict) -> dict:
    return {r["code"]: (r["in"], r["out"], r["net"]) for s in out["sections"] for r in s["rows"]}


def test_every_seeded_ledger_and_an_added_groups_ledger_has_a_row():
    by = {g["id"]: g for g in GROUPS}
    assert place(LEDGERS["rent"], by) == "office" and place(LEDGERS["deposit"], by) == "other"
    assert place(LEDGERS["retention_receivable"], by) == "clients" and place(LEDGERS["input_gst"], by) == "taxes"
    assert place(LEDGERS["funds_introduced"], by) == "capital" and place(LEDGERS["term loan"], by) == "loans"
    assert place(LEDGERS["balance_adjustments"], by) == "adjustments"
    assert place(LEDGERS["labour_advances"], by) == "wages"


def test_what_was_withheld_is_not_cash():
    # Received 93,000 of a 1,00,000 bill: TDS 2,000 and retention 5,000 held back.
    assert split(D(93000), [("client", D(100000)), ("tds", D(-2000)), ("ret", D(-5000))]) == [("client", D(93000))]
    # Paid 98 against two suppliers' 50 + 50 with 2 of TDS kept: shared, exact to the paisa.
    parts = split(D("-98.01"), [("a", D(-50)), ("b", D("-50.01")), ("tds", D(2))])
    assert sum(x for _, x in parts) == D("-98.01") and all(x < 0 for _, x in parts)
    assert split(D(0), [("bank charges", D(0))]) == []  # a move between their own accounts


def test_the_statement_adds_up_from_opening_to_closing():
    out = layout([
        (D(93000), [("client", D(100000)), ("tds_receivable", D(-7000))]),
        (D(-40000), [("vendor", D(-40000))]),
        (D(1000), [("vendor", D(1000))]),  # a refund: shown as received, not netted away
        (D(-15000), [("mixer", D(-15000))]),
        (D(50000), [("term loan", D(50000))]),
        (D(-3000), [("rent", D(-3000))]),
        (D(0), []),
    ], LEDGERS, GROUPS, opening=D(10000), closing=D(96000))
    assert _rows(out) == {"clients": (D(93000), D(0), D(93000)), "suppliers": (D(1000), D(40000), D(-39000)),
                          "office": (D(0), D(3000), D(-3000)), "assets": (D(0), D(15000), D(-15000)),
                          "loans": (D(50000), D(0), D(50000))}
    assert [(s["code"], s["net"]) for s in out["sections"]] == [
        ("operating", D(51000)), ("investing", D(-15000)), ("financing", D(50000))]
    assert out["net"] == D(86000) and out["agrees"] is True


def test_an_opening_balance_typed_inside_the_period_is_shown_apart():
    out = layout([(D(500), [("opening_difference", D(500))])], LEDGERS, GROUPS, opening=D(0), closing=D(500))
    assert out["sections"][-1]["code"] == "unclassified" and out["sections"][0]["net"] == 0 and out["agrees"]
