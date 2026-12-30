"""ACC-18: a past period's cash flow statement for the CA (AS 3, direct method), from the journal lines.

Every entry that moved cash or bank is read once: the money it moved is given to its other lines, each line's ledger
says what it was for (``place``). Operating: clients, suppliers and site costs, wages, office costs, taxes. Investing:
fixed assets and interest received. Financing: capital and loans. What sits in Suspense (opening balances typed inside
the period, balance adjustments) is shown apart, never guessed.

What the entry only withheld is not cash: a client's bill of 1,00,000 received as 93,000 (TDS and retention held back)
is 93,000 from clients. Moves between the company's own accounts cancel out. Opening + the total = closing, and both
are the Cash & bank page's own figures. Company only, like the balance sheet.
"""

from __future__ import annotations

import datetime
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.domains.accounts import chart, statements

_ZERO, _PAISA = Decimal(0), Decimal("0.01")
SECTIONS = (("operating", "Operating activities"), ("investing", "Investing activities"),
            ("financing", "Financing activities"), ("unclassified", "Not classified yet"))
ROWS = {
    "clients": ("operating", "Clients"),
    "suppliers": ("operating", "Suppliers, subcontractors and site costs"),
    "wages": ("operating", "Wages and advances to labour"),
    "office": ("operating", "Office costs"),
    "taxes": ("operating", "GST, TDS and other taxes"),
    "other": ("operating", "Other advances, deposits and dues"),
    "assets": ("investing", "Fixed assets"),
    "interest": ("investing", "Interest received"),
    "capital": ("financing", "Capital put in or taken out"),
    "loans": ("financing", "Loans taken or repaid"),
    "opening": ("unclassified", "Opening balances entered in this period"),
    "adjustments": ("unclassified", "Balance adjustments to classify"),
}
#: A seeded ledger's row, before its group's.
_LEDGER_ROW = {"advance_received": "clients", "retention_receivable": "clients", "tds_receivable": "clients",
               "wages_payable": "wages", "labour_advances": "wages", "labour_wages": "wages",
               "expenses_payable": "suppliers", "retention_payable": "suppliers", "interest_received": "interest",
               "opening_difference": "opening"}
#: A group's row; a group the company added follows the nearest group above it that is here.
_GROUP_ROW = {"sundry_debtors": "clients", "sales": "clients", "direct_income": "clients",
              "sundry_creditors": "suppliers", "purchases": "suppliers", "direct_expenses": "suppliers",
              "indirect_expenses": "office", "indirect_income": "office", "duties_taxes": "taxes",
              "fixed_assets": "assets", "capital": "capital", "loans": "loans", "suspense": "adjustments"}


def place(ledger: dict[str, Any], groups: dict[Any, dict[str, Any]]) -> str:
    """The row of ``ROWS`` a ledger's cash belongs to."""
    if ledger.get("code") in _LEDGER_ROW:
        return _LEDGER_ROW[ledger["code"]]
    group = groups.get(ledger["group_id"])
    while group is not None:
        if group.get("code") in _GROUP_ROW:
            return _GROUP_ROW[group["code"]]
        group = groups.get(group["parent_id"])
    return "other"


def split(cash: Decimal, others: list[tuple[Any, Decimal]]) -> list[tuple[Any, Decimal]]:
    """The ``cash`` an entry moved (in +, out -), given to its other lines (ledger, credit less debit) that go the same
    way; a line the other way (TDS, retention held back) was withheld and lowers them in proportion. Exact to the
    paisa: the last line takes the rounding."""
    same = [(ledger, amount) for ledger, amount in others if amount * cash > 0]
    whole = sum((amount for _ledger, amount in same), _ZERO)
    if not cash or not whole:
        return []
    out, left = [], cash
    for i, (ledger, amount) in enumerate(same):
        part = left if i == len(same) - 1 else (cash * amount / whole).quantize(_PAISA, ROUND_HALF_UP)
        out.append((ledger, part))
        left -= part
    return out


def layout(entries: list[tuple[Decimal, list[tuple[Any, Decimal]]]], ledgers: dict[Any, dict[str, Any]],
           groups: list[dict[str, Any]], opening: Decimal, closing: Decimal) -> dict[str, Any]:
    """The statement (pure, for tests). ``entries``: per entry, the cash it moved and its other lines."""
    by_id = {g["id"]: g for g in groups}
    rows: dict[str, dict[Any, dict[str, Any]]] = {}
    for cash, others in entries:
        for ledger_id, amount in split(cash, others):
            ledger = ledgers[ledger_id]
            row = rows.setdefault(place(ledger, by_id), {}).setdefault(ledger_id, {
                "ledger_id": str(ledger_id), "name": ledger["name"], "in": _ZERO, "out": _ZERO})
            row["in" if amount > 0 else "out"] += abs(amount)
    sections = []
    for key, title in SECTIONS:
        lines = []
        for code, (section, name) in ROWS.items():
            if section != key or code not in rows:
                continue
            leds = sorted(({**x, "net": x["in"] - x["out"]} for x in rows[code].values()), key=lambda x: -abs(x["net"]))
            lines.append({"code": code, "name": name, "ledgers": leds,
                          **{k: sum((x[k] for x in leds), _ZERO) for k in ("in", "out", "net")}})
        if lines or key != "unclassified":
            sections.append({"code": key, "name": title, "rows": lines,
                             **{k: sum((x[k] for x in lines), _ZERO) for k in ("in", "out", "net")}})
    net = sum((s["net"] for s in sections), _ZERO)
    return {"sections": sections, "opening": opening, "net": net, "closing": closing, "agrees": opening + net == closing}


async def statement(conn: AsyncConnection, org: uuid.UUID, date_from: datetime.date, date_to: datetime.date) -> dict[str, Any]:
    lines = (await conn.execute(text(
        "WITH line AS ("
        "  SELECT jl.entry_id, jl.ledger_id, jl.debit - jl.credit AS amount, "
        "         (l.link_kind = 'money_account' AND g.nature = 'asset') IS TRUE AS is_cash "
        "  FROM journal_lines jl JOIN ledgers l ON l.id = jl.ledger_id JOIN ledger_groups g ON g.id = l.group_id "
        "  WHERE jl.organization_id = :org AND jl.entry_date BETWEEN :f AND :t) "
        "SELECT entry_id, ledger_id, is_cash, SUM(amount) AS amount FROM line "
        "WHERE entry_id IN (SELECT entry_id FROM line WHERE is_cash) GROUP BY 1, 2, 3 ORDER BY 1, 2"),
        {"org": org, "f": date_from, "t": date_to})).mappings()
    entries: dict[Any, tuple[list[Decimal], list[tuple[Any, Decimal]]]] = {}
    for r in lines:
        cash, others = entries.setdefault(r["entry_id"], ([], []))
        if r["is_cash"]:
            cash.append(Decimal(r["amount"]))
        else:
            others.append((r["ledger_id"], -Decimal(r["amount"])))
    book = await statements.cash_bank(conn, org, date_from, date_to)
    return layout([(sum(cash, _ZERO), others) for cash, others in entries.values()],
                  {r["id"]: r for r in await chart.ledgers(conn, org)}, await chart.groups(conn, org),
                  book["total"]["opening"], book["total"]["closing"])
