"""ACC-18 / MP-06: cash flow for the coming weeks, from what the company already records. No table of its own.

Money in:

- ``client_bills``: RA bills sent to the client and not fully paid (``billing/receivables.settle``), expected
  ``client_days`` after the bill's date (the contract has no payment term yet: 30 by default, changeable on the page).
- ``retention`` (UXA-12): what clients held back and have not released, on the day the contract's defects period ends;
  left out while nobody has set that day.
- ``to_bill``: measured work on no bill yet (``billing/bills.unbilled_lines``) or on a draft not sent, as if billed today: expected
  ``client_days`` from today. Off by default on the page ("if you bill it now").

Money out:

- ``supplier_bills``: supplier and subcontractor bills not paid (``vendors/ledger``; a subcontract bill only once
  checked, never its retention), due their date + the supplier's credit days (``supplier_days`` when not set).
  Money already paid to a supplier on account is taken off that supplier's earliest bills first.
- ``delivered``: deliveries the supplier has not billed yet, due the delivery's date + credit days.
- ``orders``: what is still to come on open purchase orders, at the order's rates, due the expected date (a week
  from today when none) + credit days.
- ``wages_due``: wage sheets with something left to pay, this week (the week after the sheet ends).
- ``wages_ahead``: an estimate for each coming week with no wage sheet yet: the last four weeks' wages a week.
- ``tax`` (UXA-10; the company's, so left out with a project picked): TDS held from subcontractors, on the day it must
  be deposited (``tax.tds``), and each month's GST, on the 20th of the next month (``gst_due``).

``ahead`` answers "will the cash last the next 30 days" day by day, from the same items: one working for the card on
Accounts home, Home's warning and the assistant.

Anything due before today is counted in this week and marked ``overdue``; weeks start on Monday; after the last
week shown it is ``later``. Opening cash is every cash box and bank account today (never the TDS payable account: what
it holds is owed, and counted as ``tax``); with a project picked it is left
out (a bank account is the company's, not a project's).

Worked example: today Wed 18 Nov, ₹4,00,000 in the bank. RA-03 ₹6,00,000 billed 1 Nov (client 30 days) → in, week
of 30 Nov. Cement bill ₹80,000 dated 10 Nov, supplier 15 days → out, week of 23 Nov. Wages ₹1,20,000 approved for
9-15 Nov, nothing paid → out this week. Week of 16 Nov: 4,00,000 − 1,20,000 = 2,80,000; 23 Nov: 2,00,000;
30 Nov: 8,00,000.
"""

from __future__ import annotations

import datetime
import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

_ZERO = Decimal(0)
PAISA = Decimal("0.01")

IN_KINDS = ("client_bills", "retention", "to_bill")
OUT_KINDS = ("supplier_bills", "delivered", "orders", "wages_due", "wages_ahead", "tax")
#: On unless the person turns them off; ``to_bill`` is money only if they bill now.
DEFAULT_ON = ("client_bills", "retention", "supplier_bills", "delivered", "orders", "wages_due", "wages_ahead", "tax")
WAGE_WEEKS = 4
#: GSTR-3B: a month's GST is paid by the 20th of the next.
GST_DAY = 20


def money(v: Decimal) -> Decimal:
    return Decimal(v).quantize(PAISA)


def week_start(day: datetime.date) -> datetime.date:
    return day - datetime.timedelta(days=day.weekday())


def place(items: Iterable[dict[str, Any]], today: datetime.date, weeks: int) -> list[dict[str, Any]]:
    """Each item's week: 0 is this week (and anything overdue), ``None`` after the last week shown."""
    first = week_start(today)
    out = []
    for it in items:
        day = it["date"]
        overdue = day < today
        index = 0 if overdue else (week_start(day) - first).days // 7
        out.append({**it, "overdue": overdue, "week": index if index < weeks else None})
    return out


def totals(items: Iterable[Mapping[str, Any]], today: datetime.date, weeks: int, opening: Decimal | None,
           kinds: Iterable[str] = DEFAULT_ON) -> dict[str, Any]:
    """Per week: in, out, net and (with opening cash) the balance at the week's end; then ``later``."""
    on = set(kinds)
    first = week_start(today)
    rows = [{"start": first + datetime.timedelta(days=7 * i), "in": _ZERO, "out": _ZERO} for i in range(weeks)]
    later = {"in": _ZERO, "out": _ZERO}
    for it in items:
        if it["kind"] not in on:
            continue
        side = "in" if it["kind"] in IN_KINDS else "out"
        target = rows[it["week"]] if it["week"] is not None else later
        target[side] += Decimal(it["amount"])
    balance = opening
    lowest: tuple[Decimal, datetime.date] | None = None
    for r in rows:
        r["net"] = r["in"] - r["out"]
        if balance is not None:
            balance += r["net"]
            r["balance"] = balance
            if lowest is None or balance < lowest[0]:
                lowest = (balance, r["start"])
    return {"weeks": rows, "later": later, "lowest": {"balance": lowest[0], "week": lowest[1]} if lowest else None,
            "first_short": next((r["start"] for r in rows if r.get("balance") is not None and r["balance"] < 0), None)}


def _run(items: Iterable[Mapping[str, Any]], today: datetime.date, until: datetime.date,
         opening: Decimal) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """The balance after each day money moves (a day's in and out together), and where it is below zero."""
    moves: dict[datetime.date, Decimal] = defaultdict(lambda: _ZERO)
    for it in items:
        amount = Decimal(it["amount"])
        moves[it["date"]] += amount if it["kind"] in IN_KINDS else -amount
    balance = opening + moves.pop(today, _ZERO)
    points = [{"date": today, "balance": balance}]
    for day in sorted(moves):
        balance += moves[day]
        points.append({"date": day, "balance": balance})
    if points[-1]["date"] < until:
        points.append({"date": until, "balance": balance})
    below = [p for p in points if p["balance"] < 0]
    if not below:
        return points, None
    worst = min(below, key=lambda p: p["balance"])
    return points, {"from": below[0]["date"], "amount": -worst["balance"], "worst_on": worst["date"]}


def ahead(items: Iterable[Mapping[str, Any]], today: datetime.date, days: int, opening: Decimal) -> dict[str, Any]:
    """The next ``days`` days, day by day: in, out, what is left, the lowest day, and when and by how much it runs
    short. Overdue counts today, as on the page; ``short_if_late_unpaid`` is the same if clients' overdue bills do
    not come, so late money never hides a shortage."""
    until = today + datetime.timedelta(days=days)
    counted = [{**it, "date": max(it["date"], today), "late": it["date"] < today} for it in items
               if it["kind"] in DEFAULT_ON and it["date"] <= until]
    points, short = _run(counted, today, until, opening)
    _, without_late = _run([i for i in counted if not (i["late"] and i["kind"] in IN_KINDS)], today, until, opening)
    kinds: dict[str, Decimal] = defaultdict(lambda: _ZERO)
    for it in counted:
        kinds[it["kind"]] += Decimal(it["amount"])
    coming = sum((v for k, v in kinds.items() if k in IN_KINDS), _ZERO)
    going = sum((v for k, v in kinds.items() if k in OUT_KINDS), _ZERO)
    low = min(points, key=lambda p: p["balance"])
    return {"as_of": today, "until": until, "days": days, "opening": opening, "in": coming, "out": going,
            "closing": opening + coming - going, "lowest": {"date": low["date"], "balance": low["balance"]},
            "short": short, "short_if_late_unpaid": without_late,
            "late_in": sum((Decimal(i["amount"]) for i in counted if i["late"] and i["kind"] in IN_KINDS), _ZERO),
            "kinds": [{"kind": k, "side": "in" if k in IN_KINDS else "out", "amount": kinds[k]}
                      for k in (*IN_KINDS, *OUT_KINDS) if kinds.get(k)],
            "points": points}


def gst_due(months: Iterable[Mapping[str, Any]], paid: Decimal, today: datetime.date) -> list[dict[str, Any]]:
    """GST still to pay: each month's output less the input claimed, credit left over carried to the next month, due on
    the 20th after it. Mesiri does not see a GST payment made outside the books, so a month past its day is taken as
    paid. ``paid``: what the books show paid this month, off the earliest first."""
    carried = _ZERO
    out = []
    for m in sorted(months, key=lambda m: m["month"]):
        net = Decimal(m["output"]) - Decimal(m["input"]) - carried
        carried = max(-net, _ZERO)
        start = datetime.date.fromisoformat(f"{m['month']}-01")
        due = (start.replace(day=28) + datetime.timedelta(days=4)).replace(day=GST_DAY)
        if net <= 0 or due < today:
            continue
        used = min(max(paid, _ZERO), net)
        paid -= used
        if net - used > 0:
            out.append({"month": start, "date": due, "amount": net - used, "so_far": start == today.replace(day=1)})
    return out


def take_off_advances(bills: list[dict[str, Any]], advance: Decimal) -> list[dict[str, Any]]:
    """Money paid ahead to a supplier pays their earliest bills first; what it covers is not owed again."""
    left = Decimal(advance)
    out = []
    for b in sorted(bills, key=lambda b: b["date"]):
        amount = Decimal(b["amount"])
        used = min(left, amount)
        left -= used
        if amount - used > 0:
            out.append({**b, "amount": amount - used})
    return out


def wage_estimate(sheets: Iterable[Mapping[str, Any]], today: datetime.date) -> Decimal:
    """A week's wages, from the sheets that ended in the last four weeks (all of them, paid or not)."""
    since = today - datetime.timedelta(days=7 * WAGE_WEEKS)
    total = sum((Decimal(s["net"]) for s in sheets if since <= s["period_to"] < today), _ZERO)
    return money(total / WAGE_WEEKS)


def _iso(d: Any) -> datetime.date:
    return d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d)[:10])


def _to_bill_title(lines: list[dict]) -> str:
    """Work on BOQ lines, or (FB-01, lump sum) payment stages reached, not billed yet."""
    n = len(lines)
    if lines and lines[0]["line"].get("payment_stage_id") is not None:
        return f"{n} payment stage{'s' if n != 1 else ''} reached, not billed"
    return f"Work done on {n} BOQ line{'s' if n != 1 else ''}, not billed"


async def gather(conn: AsyncConnection, org: uuid.UUID, project_ids: set | None, today: datetime.date, *,
                 client_days: int, supplier_days: int, weeks: int, company: bool = True) -> list[dict[str, Any]]:
    """Every expected payment in or out, each with kind, date, amount, who, project and a link to its page.
    ``company``: with the company's own taxes (left out for one project)."""
    from mesiri.domains.billing import bills as bill_store
    from mesiri.domains.billing import ra, receipts, retention
    from mesiri.domains.procurement import orders as order_store
    from mesiri.domains.vendors import ledger
    from mesiri.domains.workforce import pay_store

    items: list[dict[str, Any]] = []
    days = datetime.timedelta

    # In: client bills still owed.
    from mesiri.domains.billing import contracts

    owed = await receipts.owed(conn, org, project_ids, today)
    client_name = {c["id"]: c.get("name") for c in await contracts.list_clients(conn, org)}
    for b in owed["bills"]:
        if Decimal(b["left"]) <= 0:
            continue
        items.append({"kind": "client_bills", "date": _iso(b["bill_date"]) + days(days=client_days),
                      "amount": money(b["left"]), "title": b.get("ref") or "RA bill",
                      "who": client_name.get(b.get("client_id")),
                      "project_id": str(b["project_id"]), "project": b.get("project"),
                      "link": f"/billing/ra-bills?bill={b['id']}&project={b['project_id']}"})

    # In: retention, on the day the defects period ends (only a day someone set, never the estimate).
    for r in await retention.held(conn, org, project_ids, today):
        if r["left"] > 0 and r["due_on"]:
            items.append({"kind": "retention", "date": r["due_on"], "amount": money(r["left"]),
                          "title": "Retention, defects period ends", "who": r["client"],
                          "project_id": str(r["project_id"]), "project": r["project"],
                          "link": "/accounts/receivables"})

    # In: work done, on no bill yet (if billed today).
    rows = await bill_store.billable_projects(conn, org)
    for p in rows:
        if project_ids is not None and p.id not in project_ids:
            continue
        lines = await bill_store.unbilled_lines(conn, org, p.id)
        amount = sum((ra.line_amount(ln["quantity"], ln["line"]["client_rate"]) for ln in lines), _ZERO)
        if amount > 0:
            items.append({"kind": "to_bill", "date": today + days(days=client_days), "amount": money(amount),
                          "title": _to_bill_title(lines),
                          "who": None, "project_id": str(p.id), "project": p.name,
                          "link": f"/billing/ra-bills?project={p.id}"})
    for d in await bill_store.drafts(conn, org, project_ids):
        items.append({"kind": "to_bill", "date": today + days(days=client_days), "amount": money(d["amount"]),
                      "title": f"{d['ref']} in draft, not sent", "who": None, "project_id": str(d["project_id"]),
                      "project": d["project"], "link": f"/billing/ra-bills?bill={d['bill_id']}&project={d['project_id']}"})

    # Out: suppliers and subcontractors (bills, then deliveries not billed), less money paid ahead.
    entries, state = await ledger.fetch_entries(conn, org, vendor_id=None, projects=project_ids)
    for v in state["vendors"].values():
        s = ledger.summarise(v, entries, state, today)
        credit = v.get("credit_days")
        lag = days(days=credit if credit is not None else supplier_days)
        mine: list[dict[str, Any]] = []
        for b in s["open_bills"]:
            if Decimal(b["payable"]) <= 0:
                continue
            mine.append({"kind": "supplier_bills", "date": _iso(b["date"]) + lag, "amount": Decimal(b["payable"]),
                         "title": b.get("bill_number") and f"Bill {b['bill_number']}" or b.get("description") or "Bill",
                         "who": v["name"], "project_id": b.get("project_id"), "project": b.get("project"),
                         "link": f"/finance/vendors/{v['id']}"})
        for e in entries:
            if e["vendor_id"] == v["id"] and e["kind"] == "delivery" and Decimal(e["owe"]) > 0:
                mine.append({"kind": "delivered", "date": e["date"] + lag, "amount": Decimal(e["owe"]),
                             "title": e["title"], "who": v["name"],
                             "project_id": str(e["project_id"]) if e["project_id"] else None, "project": e["project"],
                             "link": f"/finance/vendors/{v['id']}"})
        for it in take_off_advances(mine, Decimal(s["advance_left"])):
            items.append({**it, "amount": money(it["amount"]), "assumed": credit is None})

    # Out: what is still to come on open orders.
    credit_of = {vid: v.get("credit_days") for vid, v in state["vendors"].items()}
    all_orders = await order_store.fetch_orders(conn, org, project_ids=project_ids)
    for o in order_store.describe(all_orders, today=today, with_money=True, all_orders=all_orders):
        if o["status"] not in ("open", "part"):
            continue
        left = Decimal(o["value"] or 0) - Decimal(o["value_received"] or 0)
        if left <= 0:
            continue
        credit = credit_of.get(uuid.UUID(o["vendor_id"]))
        arrives = _iso(o["expected_date"]) if o["expected_date"] else today + days(days=7)
        items.append({"kind": "orders", "date": max(arrives, today) + days(days=credit if credit is not None else supplier_days),
                      "amount": money(left), "title": o["ref"], "who": o["vendor_name"], "project_id": o["project_id"],
                      "project": o["project_name"], "link": f"/procurement/orders?id={o['id']}",
                      "assumed": credit is None or not o["expected_date"] or not o["value_complete"]})

    # Out: wages owed on sheets, then an estimate for the weeks with no sheet yet.
    sheets = await pay_store.list_sheets(conn, org, project_ids)
    by_project: dict[Any, list] = defaultdict(list)
    for sh in sheets:
        by_project[(sh["project_id"], sh["project_name"])].append(sh)
        due = Decimal(sh["net"]) - Decimal(sh["paid"])
        if due <= 0:
            continue
        place_on = max(_iso(sh["period_to"]) + days(days=1), today) if _iso(sh["period_to"]) >= today - days(days=7) \
            else _iso(sh["period_to"]) + days(days=1)
        items.append({"kind": "wages_due", "date": place_on, "amount": money(due),
                      "title": f"Wages {sh['period_from']:%d %b}–{sh['period_to']:%d %b}"
                               + (" (not approved)" if sh["status"] != "approved" else ""),
                      "who": sh.get("site_name"), "project_id": str(sh["project_id"]), "project": sh["project_name"],
                      "link": f"/labour/wages?{'at=' + str(sh['site_id']) + '&' if sh['site_id'] else ''}week={sh['period_from']}"})
    first = week_start(today)
    for (pid, pname), mine in by_project.items():
        per_week = wage_estimate(mine, today)
        if per_week <= 0:
            continue
        covered = {week_start(_iso(sh["period_to"])) for sh in mine}
        for i in range(weeks):
            start = first + days(days=7 * i)
            if start in covered:
                continue
            items.append({"kind": "wages_ahead", "date": max(start + days(days=6), today), "amount": per_week,
                          "title": "Wages (estimate: last 4 weeks)", "who": None, "project_id": str(pid),
                          "project": pname, "link": "/labour/wages", "assumed": True})
    if company:
        items.extend(await _taxes(conn, org, today))
    for it in items:
        it.setdefault("assumed", False)
    return items


async def _taxes(conn: AsyncConnection, org: uuid.UUID, today: datetime.date) -> list[dict[str, Any]]:
    """The company's GST and TDS still to pay, from the registers its GST and TDS pages show (``tax``)."""
    from mesiri.domains.accounts import tax

    since = today.replace(year=today.year - 1, day=1)
    owed = await tax.tds(conn, org, since, today, today)
    items = [{"date": m["due"], "amount": money(m["left"]), "link": "/accounts/tds",
              "title": f"TDS for {datetime.date.fromisoformat(m['month'] + '-01'):%b %Y}"}
             for m in owed["months"] if m["left"] > 0]
    # A payment is a voucher on the GST ledgers; setting input off against output there comes to nothing.
    paid = (await conn.execute(text(
        "SELECT COALESCE(SUM(jl.debit - jl.credit), 0) FROM journal_lines jl JOIN ledgers l ON l.id = jl.ledger_id "
        "JOIN journal_entries e ON e.id = jl.entry_id WHERE jl.organization_id = :org AND e.source_kind = 'manual' "
        "AND l.code IN ('output_gst', 'input_gst') AND jl.entry_date BETWEEN :f AND :t"),
        {"org": org, "f": today.replace(day=1), "t": today})).scalar()
    register = await tax.gst(conn, org, since, today)
    items += [{"date": g["date"], "amount": money(g["amount"]), "link": "/accounts/gst", "assumed": g["so_far"],
               "title": f"GST for {g['month']:%b %Y}" + (" so far" if g["so_far"] else "")}
              for g in gst_due(register["months"], Decimal(paid or 0), today)]
    return [{"kind": "tax", "who": None, "project_id": None, "project": None, **i} for i in items]


async def opening_cash(conn: AsyncConnection, org: uuid.UUID) -> tuple[Decimal, list[dict[str, Any]]]:
    """Every active cash box and bank account with its balance today, and their total. The TDS payable account is a
    debt to the government, not cash (as on Cash & bank): it is left out here and counted as ``tax`` on its day."""
    from mesiri.domains.subcontracts.store import TDS_ACCOUNT
    from mesiri.infrastructure.postgres.repositories.finance import PostgresMoneyAccountRepository

    repo = PostgresMoneyAccountRepository(conn)
    out = []
    for acc in await repo.list_accounts(org, account_type=None, status="active"):
        if acc.name == TDS_ACCOUNT:
            continue
        try:
            balance = Decimal(await repo.get_balance(org, acc.id))
        except Exception:  # noqa: BLE001 -- the account list's own fallback (finance/router._account_response)
            balance = Decimal(acc.opening_balance or 0)
        out.append({"id": str(acc.id), "name": acc.name, "type": acc.account_type, "balance": money(balance)})
    return money(sum((a["balance"] for a in out), _ZERO)), out
