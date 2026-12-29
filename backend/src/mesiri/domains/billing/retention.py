"""Retention clients hold (UXA-12): how much per project, and when it falls due. No balance is stored.

- **held** = the retention on the project's bills sent (submitted or certified), as each bill stored it (``ra.py``);
- **received** = confirmed receipts of kind ``retention``; **left** = held - received, never below zero;
- **due_on** = the contract's ``defects_end_on``. Not set: ``expected_on``, the planned finish + the contract's defect
  liability months, is only an estimate: shown, never called due, never counted in the cash flow.

``state``: ``received`` (nothing left), ``due`` (the day has come), ``soon`` (within ``SOON_DAYS``), ``held`` (later),
``no_date`` (nobody has set the day). Worked example: RA-01 held ₹55,800 and RA-02 ₹32,000, ₹40,000 released: left
₹47,800; defects period ends 15 Jan: ``soon`` on 29 Dec, ``due`` from 15 Jan.
"""

from __future__ import annotations

import calendar
import datetime
import uuid
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

_ZERO = Decimal(0)
SOON_DAYS = 30
_ORDER = {"due": 0, "soon": 1, "held": 2, "no_date": 3, "received": 4}


def add_months(day: datetime.date, months: int) -> datetime.date:
    """The same day ``months`` later, or that month's last day (31 Aug + 6 = 28 Feb)."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return datetime.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def describe(rows: Iterable[Mapping[str, Any]], today: datetime.date) -> list[dict[str, Any]]:
    """Each project's retention with what is left, its day and state; due first, then by day, then the most left.

    ``rows``: project_id, project, client_id, client, held, received, defects_end_on, planned_finish, months."""
    out = []
    for r in rows:
        held, received = Decimal(r["held"]), Decimal(r["received"])
        left, due_on = max(held - received, _ZERO), r["defects_end_on"]
        expected = add_months(r["planned_finish"], r["months"]) \
            if due_on is None and r["planned_finish"] and r["months"] is not None else None
        days = (due_on - today).days if due_on else None
        state = ("received" if left <= 0 else "no_date" if days is None else "due" if days <= 0
                 else "soon" if days <= SOON_DAYS else "held")
        out.append({k: r[k] for k in ("project_id", "project", "client_id", "client")}
                   | {"held": held, "received": received, "left": left, "due_on": due_on, "expected_on": expected,
                      "days_to_due": days, "state": state})
    return sorted(out, key=lambda r: (_ORDER[r["state"]], r["due_on"] or datetime.date.max, -r["left"], r["project"]))


async def held(conn: AsyncConnection, org: uuid.UUID, project_ids: set | None,
               today: datetime.date) -> list[dict[str, Any]]:
    """Every project with retention held or received, described."""
    scope = "" if project_ids is None else "AND p.id = ANY(:ps) "
    rows = (await conn.execute(text(
        "WITH b AS (SELECT project_id, SUM(COALESCE(retention, 0)) AS held FROM ra_bills "
        "WHERE organization_id = :org AND status IN ('submitted', 'certified') GROUP BY project_id), "
        "r AS (SELECT project_id, SUM(amount) AS received FROM client_receipts "
        "WHERE organization_id = :org AND kind = 'retention' AND status = 'confirmed' GROUP BY project_id) "
        "SELECT p.id AS project_id, p.name AS project, c.client_id, cl.name AS client, COALESCE(b.held, 0) AS held, "
        "COALESCE(r.received, 0) AS received, c.defects_end_on, p.planned_finish, c.defect_liability_months AS months "
        "FROM projects p LEFT JOIN b ON b.project_id = p.id LEFT JOIN r ON r.project_id = p.id "
        "LEFT JOIN project_contracts c ON c.project_id = p.id LEFT JOIN clients cl ON cl.id = c.client_id "
        f"WHERE p.organization_id = :org {scope}AND (b.held > 0 OR r.received > 0)"),  # noqa: S608 (fixed text)
        {"org": org, **({} if project_ids is None else {"ps": list(project_ids)})})).mappings()
    return describe([dict(r) for r in rows], today)


async def set_due(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, day: datetime.date | None,
                  user_id: uuid.UUID) -> None:
    """The day the defects period ends, alone: no other term of the contract is touched."""
    await conn.execute(text(
        "INSERT INTO project_contracts (project_id, organization_id, defects_end_on, updated_by) "
        "VALUES (:p, :org, :d, :by) ON CONFLICT (project_id) DO UPDATE SET defects_end_on = EXCLUDED.defects_end_on, "
        "updated_by = EXCLUDED.updated_by, updated_at = now()"),
        {"p": project_id, "org": org, "d": day, "by": user_id})
