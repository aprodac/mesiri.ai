"""The closeout report (CC-14): one project at its end, on one page.

Composed only from the reads the pages use, never a second calculation: budget and BOQ (``costing.router.budget_for``),
materials against the BOQ (``materials_for``), leftover stock (``materials.valuation``), suppliers
(``vendors.ledger``), work orders (``subcontracts.store``), wages (``workforce.pay_store``, read only), the client's
side (``billing``: owed, retention, not billed, variations). ``left`` lists what is still open, each with its page.

The client's side (contract, bills, retention) is for the roles that see client bills (``may_manage_money``); a project
manager gets the rest with ``client`` null. Plan: docs/plans/closeout-plan.md.
"""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

_ZERO = Decimal(0)
_CENT = Decimal("0.01")
#: Money under a rupee is rounding, not a debt.
_NOTHING = Decimal(1)


def _money(v: Any) -> str:
    return str(Decimal(str(v or 0)).quantize(_CENT))


def _qty(v: Any) -> str:
    """A quantity without its trailing zeros ("2400", "25.13")."""
    d = Decimal(str(v or 0))
    return "0" if d == 0 else f"{d.normalize():f}"


def boq_lines(boq: dict[str, Any]) -> dict[str, Any]:
    """The BOQ planned against done: lines done, not finished and done beyond the plan, unfinished first."""
    lines = [{"section": s["name"], "code": ln.get("boq_code"), "work": ln["work"], "unit": ln["unit"],
              "planned": _qty(ln["planned_quantity"]), "done": _qty(ln["done_quantity"]),
              "left": _qty(ln["remaining_quantity"]),
              "percent": ln["percent_done"], "over_planned": bool(ln["over_planned"]),
              "finished": Decimal(ln["remaining_quantity"]) <= 0}
             for s in boq["sections"] for ln in s["lines"]]
    totals = boq["totals"]
    budget = Decimal(totals.get("budget_cost") or 0)
    return {"lines": sorted(lines, key=lambda x: x["finished"]), "count": len(lines),
            "finished": sum(x["finished"] for x in lines), "over_planned": sum(x["over_planned"] for x in lines),
            "done_pct": str((Decimal(totals.get("earned") or 0) / budget * 100).quantize(Decimal("0.1")))
            if budget > 0 else None}


def stock_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Leftover stock per material over the project's sites (a material with no known rate has no value, never 0)."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        x = out.setdefault(r["material_id"], {"material_id": r["material_id"], "material": r["material"],
                                              "unit": r["unit"], "on_hand": _ZERO, "value": None})
        x["on_hand"] += Decimal(r["on_hand"])
        if r["value"] is not None:
            x["value"] = (x["value"] or _ZERO) + Decimal(r["value"])
    rows_out = sorted(out.values(), key=lambda x: (-(x["value"] or _ZERO), x["material"]))
    return [{**x, "on_hand": _qty(x["on_hand"]),
             "value": _money(x["value"]) if x["value"] is not None else None} for x in rows_out]


def left_to_do(facts: dict[str, Any], project_id: Any) -> list[dict[str, Any]]:
    """What is still open, in the order it is settled: the site first, then the bills, then the money.

    Each: ``key``, ``group`` (``site`` or ``money``), ``label``, ``count`` and / or ``amount``, ``to`` (the page)."""
    p = f"project={project_id}"
    rows = [
        ("snags", "site", "Snags still open", facts["snags"], None, f"/site/snags?{p}"),
        ("checks", "site", "Quality checks not passed", facts["checks"], None, f"/site/quality?{p}"),
        ("cubes_low", "site", "Cube results under the grade", facts["cubes_low"], None,
         f"/site/quality?view=cubes&{p}"),
        ("cubes_wait", "site", "Cube results still to come", facts["cubes_wait"], None,
         f"/site/quality?view=cubes&{p}"),
        ("issues", "site", "Site issues still open", facts["issues"], None, f"/issues?{p}"),
        ("tasks", "site", "Tasks still open", facts["tasks"], None, f"/tasks?{p}"),
        ("orders", "site", "Purchase orders still open", facts["orders"], None, f"/procurement/orders?{p}"),
        ("machines", "site", "Machines still at site", facts["machines"], None, f"/equipment?{p}"),
        ("stock", "site", "Materials left at site", facts["stock"], facts["stock_value"], f"/materials/value?{p}"),
        ("sub_bills", "money", "Subcontract bills to check", facts["sub_bills"], None, f"/subcontract/bills?{p}"),
        ("wages", "money", "Wage sheets not settled", facts["wages"], facts["wages_amount"], f"/labour/wages?{p}"),
        ("suppliers", "money", "Suppliers still to pay", facts["suppliers"], facts["suppliers_amount"],
         f"/finance/vendors?{p}"),
        ("not_billed", "money", "Work not billed", None, facts.get("not_billed"), f"/billing/ra-bills?{p}"),
        ("variations", "money", "Variations with no answer", facts.get("variations"), None, f"/billing/variations?{p}"),
        ("client", "money", "Client bills not paid", facts.get("client_bills"), facts.get("client_owes"),
         f"/accounts/receivables?{p}"),
        ("retention", "money", "Retention with the client", None, facts.get("retention"), f"/accounts/receivables?{p}"),
    ]
    out = []
    for key, group, label, count, amount, to in rows:
        if count or (count is None and amount is not None and Decimal(amount) >= _NOTHING):
            out.append({"key": key, "group": group, "label": label, "count": count,
                        "amount": _money(amount) if amount is not None else None, "to": to})
    return out


async def _count(conn: AsyncConnection, sql: str, org: uuid.UUID, project_id: uuid.UUID) -> int:
    return int((await conn.execute(text(sql + " AND organization_id = :org AND project_id = :p"),
                                   {"org": org, "p": project_id})).scalar() or 0)


async def _suppliers(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, today: datetime.date) -> list[dict]:
    from mesiri.domains.vendors import ledger

    entries, state = await ledger.fetch_entries(conn, org, vendor_id=None, projects={project_id})
    out = []
    for v in state["vendors"].values():
        s = ledger.summarise(v, entries, state, today)
        if abs(Decimal(s["balance"])) >= _NOTHING:
            out.append({"vendor_id": str(v["id"]), "name": v["name"], "balance": s["balance"],
                        "not_billed": s["unbilled"], "overdue": s["overdue"]})
    return sorted(out, key=lambda r: (-Decimal(r["balance"]), r["name"].lower()))


async def _client(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, today: datetime.date) -> dict[str, Any]:
    from mesiri.domains.billing import bills, contracts, ra, receipts, retention, variations

    only = {project_id}
    contract = await contracts.get_contract(conn, org, project_id) or {}
    owed = await receipts.owed(conn, org, only, today)
    sent = [b for b in await bills.list_bills(conn, org, only) if b["status"] in ("submitted", "certified")]
    paid = await receipts.list_receipts(conn, org, only, confirmed_only=True)
    held = await retention.held(conn, org, only, today)
    lines = await bills.unbilled_lines(conn, org, project_id)
    drafts = await bills.drafts(conn, org, only)
    on_no_bill = sum((ra.line_amount(ln["quantity"], ln["line"]["client_rate"]) for ln in lines), _ZERO)
    asked = variations.summary(await variations._rows(conn, org, only))
    return {
        "contract_value": _money(contract["contract_value"]) if contract.get("contract_value") is not None else None,
        "variations_approved": _money(asked["approved"]), "variations_waiting": asked["counts"]["sent"],
        "billed": _money(sum((Decimal(b["gross"] or 0) for b in sent), _ZERO)), "bills": len(sent),
        "received": _money(sum((Decimal(r["amount"]) for r in paid), _ZERO)),
        "owed": _money(sum((c["outstanding"] for c in owed["clients"]), _ZERO)),
        "open_bills": sum(len(c["open_bills"]) for c in owed["clients"]),
        "retention_left": _money(sum((r["left"] for r in held), _ZERO)),
        "retention_due_on": next((r["due_on"].isoformat() for r in held if r["due_on"]), None),
        "not_billed": _money(on_no_bill + sum((Decimal(d["amount"]) for d in drafts), _ZERO)),
    }


async def report(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, scope: Any, today: datetime.date, *,
                 sees_client: bool) -> dict[str, Any]:
    from mesiri.domains.costing.router import budget_for, materials_for
    from mesiri.domains.equipment.store import fetch_machines
    from mesiri.domains.materials.valuation import stock_value
    from mesiri.domains.quality import logic as quality
    from mesiri.domains.quality import store as quality_store
    from mesiri.domains.schedule.router import STAGE_WORDS
    from mesiri.domains.subcontracts import store as subcontracts
    from mesiri.domains.workforce import pay_store

    project = dict((await conn.execute(text(
        "SELECT id, name, stage, start_date, planned_finish FROM projects WHERE id = :p AND organization_id = :org"),
        {"p": project_id, "org": org})).mappings().one())
    budget = await budget_for(conn, org, project_id, scope)
    materials = await materials_for(conn, org, project_id)
    stock = await stock_value(conn, org, as_of=today, project_ids={project_id})
    leftover = stock_rows(stock["rows"])
    suppliers = await _suppliers(conn, org, project_id, today)
    to_pay = [s for s in suppliers if Decimal(s["balance"]) > 0]
    orders = await subcontracts.fetch(conn, org, project_ids={project_id})
    sheets = []
    for w in await pay_store.list_sheets(conn, org, {project_id}):
        due = Decimal(w["net"] or 0) - Decimal(w["paid"] or 0)
        if due >= _NOTHING:
            sheets.append(due)
    client = await _client(conn, org, project_id, today) if sees_client else None
    checks = await quality_store.checks(conn, org, project_ids=None, project_id=project_id, site_id=None)
    cubes = [quality.cube_state(c["grade"], c["cast_on"], c["strength_7"], c["strength_28"], today)["state"]
             for c in await quality_store.cubes(conn, org, project_ids=None, project_id=project_id, site_id=None)]
    machines = [m for m in await fetch_machines(conn, org) if m["project_id"] == project_id and m["status"] == "active"]
    open_task = "SELECT count(*) FROM tasks WHERE status IN ('open', 'doing', 'blocked') AND kind "
    facts = {
        "snags": await _count(conn, open_task + "= 'snag'", org, project_id),
        "tasks": await _count(conn, open_task + "<> 'snag'", org, project_id),
        "issues": await _count(conn, "SELECT count(*) FROM site_issues WHERE status IN ('OPEN', 'ACKNOWLEDGED')",
                               org, project_id),
        "orders": await _count(conn, "SELECT count(*) FROM purchase_orders WHERE status = 'open'", org, project_id),
        "checks": sum(1 for c in checks if c["passed_at"] is None),
        "cubes_low": cubes.count("low"), "cubes_wait": sum(1 for c in cubes if c not in ("low", "passed")),
        "machines": len(machines), "stock": len(leftover), "stock_value": stock["total"],
        "sub_bills": sum(int(o["totals"]["to_check"]) for o in orders),
        "wages": len(sheets), "wages_amount": sum(sheets, _ZERO),
        "suppliers": len(to_pay), "suppliers_amount": sum((Decimal(s["balance"]) for s in to_pay), _ZERO),
    }
    if client:
        facts |= {"not_billed": client["not_billed"], "variations": client["variations_waiting"],
                  "client_bills": client["open_bills"], "client_owes": client["owed"],
                  "retention": client["retention_left"]}
    total = budget["project"]["budget"]
    spent = Decimal(budget["total_spent"])
    return {
        "date": today.isoformat(),
        "project": {"id": str(project["id"]), "name": project["name"], "stage": project["stage"],
                    "stage_label": STAGE_WORDS.get(project["stage"], project["stage"]),
                    "start_date": project["start_date"].isoformat() if project["start_date"] else None,
                    "planned_finish": project["planned_finish"].isoformat() if project["planned_finish"] else None},
        "budget": {"budget": total, "spent": _money(spent),
                   "difference": _money(Decimal(total) - spent) if total is not None else None,
                   "kinds": [{"key": k["kind"], "label": k["label"], "budget": k["budget"], "spent": k["actual"]}
                             for k in budget["kinds"]]
                   + [{"key": o["key"], "label": o["label"], "budget": None, "spent": o["amount"]}
                      for o in budget["other_spending"]]
                   + ([{"key": "not_set", "label": "No cost centre", "budget": None, "spent": budget["not_set"]}]
                      if Decimal(budget["not_set"]) else [])},
        "work": boq_lines(budget["boq"]),
        "materials": [{k: m[k] for k in ("material_id", "material", "unit", "reason")}
                      | {k: _qty(m[k]) if m[k] is not None else None for k in (
                          "required_total", "should_have_used", "received", "used", "on_hand", "used_over_work")} for m in materials["materials"]],
        "stock": {"total": stock["total"], "no_rate": sum(1 for s in leftover if s["value"] is None), "rows": leftover},
        "suppliers": {"total": _money(facts["suppliers_amount"]), "rows": suppliers,
                      # Held from subcontractors: already inside what they are owed, due when their period ends.
                      "retention_held": _money(sum((Decimal(o["totals"]["retention_held"]) for o in orders), _ZERO))},
        "wages_due": _money(facts["wages_amount"]),
        "client": client,
        "left": left_to_do(facts, project_id),
    }


# -- files ------------------------------------------------------------------------------------------------------------

def workbook(r: dict[str, Any]) -> bytes:
    """The report as Excel: Summary, Still open, BOQ, Materials, Leftover stock, Suppliers."""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Font

    from mesiri.domains.costing.export import _n, _sheet

    book = Workbook()
    cover = book.active
    cover.title = "Summary"
    cover.append([f"{r['project']['name']}: closeout report"])
    cover["A1"].font = Font(bold=True, size=13)
    cover.append([f"As on {r['date']}. Stage: {r['project']['stage_label']}."])
    cover.append([])
    cover.append(["", "Budget", "Spent", "Budget - spent"])
    for cell in cover[4]:
        cell.font = Font(bold=True)
    for k in r["budget"]["kinds"]:
        b, s = _n(k["budget"]), _n(k["spent"])
        cover.append([k["label"], b, s, b - (s or 0) if b is not None else None])
    cover.append(["Total", _n(r["budget"]["budget"]), _n(r["budget"]["spent"]), _n(r["budget"]["difference"])])
    cover.append([])
    for label, value in _client_rows(r):
        cover.append([label, _n(value)])
    cover.append(["Leftover stock", _n(r["stock"]["total"])])
    cover.append(["Owed to suppliers and subcontractors", _n(r["suppliers"]["total"])])
    cover.append(["Of which retention held from subcontractors", _n(r["suppliers"]["retention_held"])])
    cover.append(["Wages not settled", _n(r["wages_due"])])
    for col, width in zip("ABCD", (44, 16, 16, 16), strict=True):
        cover.column_dimensions[col].width = width
    _sheet(book, "Still open", ["What", "How many", "Amount"],
           [[x["label"], x["count"], _n(x["amount"])] for x in r["left"]], [36, 12, 16])
    _sheet(book, "BOQ", ["Section", "Code", "Work", "Unit", "Planned", "Done", "Left", "% done"],
           [[x["section"], x["code"], x["work"], x["unit"], _n(x["planned"]), _n(x["done"]), _n(x["left"]),
             _n(x["percent"])] for x in r["work"]["lines"]], [24, 10, 40, 10, 12, 12, 12, 10])
    _sheet(book, "Materials", ["Material", "Unit", "BOQ needs", "Work done needed", "Received", "Used",
                               "Used over the work", "On hand"],
           [[m["material"], m["unit"], _n(m["required_total"]), _n(m["should_have_used"]), _n(m["received"]),
             _n(m["used"]), _n(m["used_over_work"]), _n(m["on_hand"])] for m in r["materials"]],
           [28, 10, 12, 16, 12, 12, 18, 12])
    _sheet(book, "Leftover stock", ["Material", "Unit", "On hand", "Value"],
           [[s["material"], s["unit"], _n(s["on_hand"]), _n(s["value"])] for s in r["stock"]["rows"]], [30, 10, 12, 16])
    _sheet(book, "Suppliers", ["Supplier", "Owed", "Delivered, not billed", "Overdue"],
           [[s["name"], _n(s["balance"]), _n(s["not_billed"]), _n(s["overdue"])] for s in r["suppliers"]["rows"]],
           [34, 16, 20, 16])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _client_rows(r: dict[str, Any]) -> list[tuple[str, str | None]]:
    c = r["client"]
    if not c:
        return []
    return [("Contract value", c["contract_value"]), ("Variations approved", c["variations_approved"]),
            ("Billed to the client, before GST", c["billed"]), ("Received from the client", c["received"]),
            ("Client still owes", c["owed"]), ("Retention with the client", c["retention_left"]),
            ("Work not billed", c["not_billed"])]


def pdf(r: dict[str, Any], company: dict[str, Any], generated_at: str) -> bytes:
    """The report as a PDF on the company's letterhead, in the period report's look."""
    from mesiri.domains.reports.period import pdf as look

    doc = look._doc(generated_at)
    p, b = r["project"], r["budget"]
    dates = " to ".join(x for x in (p["start_date"], p["planned_finish"]) if x)
    look._band(doc, company, "Closeout report", f"As on {r['date']}", p["name"],
               ", ".join(x for x in (p["stage_label"], dates) if x))
    diff = b["difference"]
    over = diff is not None and Decimal(diff) < 0
    look._kpis(doc, [
        {"label": "Budget", "value": look._inr(b["budget"])},
        {"label": "Spent", "value": look._inr(b["spent"]), "tone": "bad" if over else "none",
         "note": f"{look._inr(abs(Decimal(diff)))} {'over' if over else 'left'}" if diff is not None else ""},
        {"label": "BOQ lines done", "value": f"{r['work']['finished']} of {r['work']['count']}"},
        {"label": "Still open", "value": str(len(r["left"])), "tone": "warn" if r["left"] else "good"}])
    look._heading(doc, "Still open")
    look._table(doc, ["What", "How many", "Amount"],
                [[x["label"], x["count"] or "", look._inr(x["amount"]) if x["amount"] else ""] for x in r["left"]],
                [100, 35, 45], "Nothing is open.", "LRR")
    look._heading(doc, "Budget against spent")
    look._table(doc, ["", "Budget", "Spent"],
                [[k["label"], look._inr(k["budget"]), look._inr(k["spent"])] for k in b["kinds"]]
                + [["Total", look._inr(b["budget"]), look._inr(b["spent"])]], [100, 40, 40], align="LRR")
    if r["client"]:
        look._heading(doc, "The client")
        look._table(doc, ["", "Amount"], [[k, look._inr(v)] for k, v in _client_rows(r)], [140, 40], align="LR")
    look._heading(doc, "Still to pay", f"Wages not settled: {look._inr(r['wages_due'])}. Retention held from "
                                       f"subcontractors, inside these figures: "
                                       f"{look._inr(r['suppliers']['retention_held'])}.")
    look._table(doc, ["Supplier or subcontractor", "Owed", "Not billed", "Overdue"],
                [[s["name"], look._inr(s["balance"]), look._inr(s["not_billed"]), look._inr(s["overdue"])]
                 for s in r["suppliers"]["rows"]], [87, 31, 31, 31], "Nobody is owed anything.", "LRRR")
    look._heading(doc, "Leftover stock", f"Worth {look._inr(r['stock']['total'])} at the average rate paid.")
    look._table(doc, ["Material", "On hand", "Value"],
                [[s["material"], f"{s['on_hand']} {s['unit']}", look._inr(s["value"])] for s in r["stock"]["rows"]],
                [100, 40, 40], "No stock left.", "LRR")
    if r["materials"]:
        look._heading(doc, "Materials against the BOQ")
        look._table(doc, ["Material", "Unit", "Work needed", "Received", "Used", "Over the work"],
                    [[m["material"], m["unit"], m["should_have_used"], m["received"], m["used"],
                      m["used_over_work"] or "-"] for m in r["materials"]], [55, 20, 27, 26, 26, 26], align="LLRRRR")
    look._heading(doc, "BOQ planned against done", "Lines not finished come first.")
    look._table(doc, ["Work", "Unit", "Planned", "Done", "Left", "%"],
                [[x["work"], x["unit"], x["planned"], x["done"], x["left"], x["percent"]] for x in r["work"]["lines"]],
                [82, 18, 24, 24, 20, 12], "No BOQ lines.", "LLRRRR")
    return bytes(doc.output())
