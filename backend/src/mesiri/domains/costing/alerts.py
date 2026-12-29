"""CC-23: over-budget alerts. A project or a BOQ line's labour that crossed its budget is said once, on WhatsApp and
on Cost control's Overview, while something can still be done about it.

**What counts** (``crossings``, pure, read by ``router.budget_for`` so every page and the message agree):

- the project's one forecast (UX-93) at least ``PROJECT_OVER`` above its budget (Home's own threshold), more at
  ``FAR_OVER``, most once the money spent is past the budget. Never before the forecast exists (UX-94: "too early");
- a BOQ line's labour: the cost put on it is past the line's whole labour budget, or by the same forecast rule it is
  heading ``FAR_OVER`` past it. Differences under ``MIN_LINE_OVER`` rupees are not worth a message.

**When** (``queue_budget_alerts``): in the evening after the project's cut-off, like the cost card (CC-11), to the
same people. Once per crossing: said again only when it gets worse (a higher level), or after ``AGAIN_AFTER`` while it
is still over. What each person was told is read from their own earlier alerts (``payload.crossed``); an alert that was
never delivered (``skipped``) told them nothing, so it is raised again with that day's figures. English only for now,
like the cost card.
"""

from __future__ import annotations

import datetime
import json
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

RULE = "over_budget"
PROJECT_OVER = Decimal("0.02")
FAR_OVER = Decimal("0.10")
MIN_LINE_OVER = Decimal(1000)
AGAIN_AFTER = datetime.timedelta(days=30)
#: Lines named in the message; the rest are counted.
TOP = 4

HEADING, FAR, PAST = 1, 2, 3


def _level(budget: Decimal, spent: Decimal, forecast: Decimal | None, least: Decimal) -> int | None:
    if spent > budget:
        return PAST
    over = (forecast - budget) / budget if forecast is not None else Decimal(0)
    if over < least:
        return None
    return FAR if over >= FAR_OVER else HEADING


def crossings(project: dict[str, Any], total_spent: Any, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What is over its budget or heading there: the project first, then the lines, worst first.

    ``project``: ``budget_for``'s project forecast. ``lines``: its BOQ lines, with labour put on them (CC-05)."""
    from mesiri.domains.costing.forecast import forecast as forecast_of

    out: list[dict[str, Any]] = []
    if project["forecast"] is not None and Decimal(project["budget"]) > 0:
        budget, at_finish, spent = Decimal(project["budget"]), Decimal(project["forecast"]), Decimal(total_spent)
        if level := _level(budget, spent, at_finish, PROJECT_OVER):
            out.append({"key": "project", "level": level, "budget": str(budget), "spent": str(spent),
                        "forecast": str(at_finish), "over": str(at_finish - budget), "kinds": list(project["over"])})
    found = []
    for ln in lines:
        if ln.get("labour_rate") is None or ln.get("labour_cost") is None:
            continue
        budget = (Decimal(ln["planned_quantity"]) * Decimal(ln["labour_rate"])).quantize(Decimal("0.01"))
        spent = Decimal(ln["labour_cost"])
        if budget <= 0:
            continue
        earned = Decimal(ln["earned_labour"]) if ln.get("earned_labour") is not None else None
        at_finish = forecast_of(budget, earned, spent)["forecast"]
        level = _level(budget, spent, at_finish, FAR_OVER)
        over = max(at_finish or spent, spent) - budget
        if level is None or over < MIN_LINE_OVER:
            continue
        found.append({"key": f"line:{ln['id']}", "level": level, "work": ln["work"], "budget": str(budget),
                      "spent": str(spent), "forecast": str(at_finish) if at_finish is not None else None,
                      "over": str(over), "percent_done": str(int(earned * 100 / budget)) if earned is not None else None})
    found.sort(key=lambda c: (-c["level"], -Decimal(c["over"])))
    return out + found


def to_tell(now: list[dict[str, Any]], told: dict[str, int]) -> list[dict[str, Any]]:
    """The crossings this person has not heard of, or that got worse since."""
    return [c for c in now if c["level"] > told.get(c["key"], 0)]


def message(project_name: str, new: list[dict[str, Any]]) -> str:
    from mesiri.domains.costing.reminders import _rs

    body = [f"⚠️ *{project_name}*: over budget"]
    lines = [c for c in new if c["key"] != "project"]
    for c in new:
        if c["key"] != "project":
            continue
        pct = int(Decimal(c["over"]) * 100 / Decimal(c["budget"]))
        if c["level"] == PAST:
            body.append(f"🔴 The project has spent {_rs(c['spent'])}, past its budget of {_rs(c['budget'])}. At this pace "
                        f"it finishes {_rs(c['over'])} over.")
        else:
            body.append(f"{'🔴' if c['level'] == FAR else '🟠'} The project is heading {_rs(c['over'])} over ({pct}%): "
                        f"{_rs(c['forecast'])} at finish, budget {_rs(c['budget'])}.")
        if c["kinds"]:
            body.append("Over on: " + ", ".join(k.lower() for k in c["kinds"]) + ".")
    for c in lines[:TOP]:
        done = f", {c['percent_done']}% of the work done" if c["percent_done"] is not None else ""
        if c["level"] == PAST:
            body.append(f"🔴 {c['work']}: {_rs(c['spent'])} of labour, budget {_rs(c['budget'])}{done}.")
        else:
            body.append(f"🟠 {c['work']}: labour heading {_rs(c['over'])} over its {_rs(c['budget'])}{done}.")
    if len(lines) > TOP:
        more = len(lines) - TOP
        body.append(f"and {more} more line{'s' if more != 1 else ''}.")
    body.append("I tell you once, and again only if it gets worse. Cost control on the dashboard has every line.")
    return "\n".join(body)


async def _told(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, today: datetime.date) -> dict[Any, dict[str, int]]:
    """Per person, the highest level of each crossing they were told in the last ``AGAIN_AFTER``."""
    rows = (await conn.execute(text(
        "SELECT recipient_user_id, payload -> 'crossed' AS crossed FROM notifications WHERE organization_id = :org "
        "AND rule_key = :rule AND project_id = :p AND status <> 'skipped' AND occurred_on > :since"),
        {"org": org, "rule": RULE, "p": project_id, "since": today - AGAIN_AFTER})).all()
    out: dict[Any, dict[str, int]] = {}
    for row in rows:
        crossed = json.loads(row.crossed) if isinstance(row.crossed, str) else row.crossed
        mine = out.setdefault(row.recipient_user_id, {})
        for key, level in (crossed or {}).items():
            mine[key] = max(mine.get(key, 0), int(level))
    return out


async def queue_budget_alerts(conn: AsyncConnection, organization_id: uuid.UUID, today: datetime.date,
                              now: datetime.datetime) -> int:
    from mesiri.domains.costing.reminders import MANAGER_ROLES, projects_past_cutoff
    from mesiri.domains.costing.router import budget_for
    from mesiri.domains.schedule.reminders import _people
    from mesiri.infrastructure.postgres.repositories.notifications import (
        PostgresNotificationRepository,
    )

    repo = PostgresNotificationRepository(conn)
    queued = 0
    for proj in await projects_past_cutoff(conn, organization_id, now):
        people = await _people(conn, organization_id, proj["id"], MANAGER_ROLES)
        if not people:
            continue
        budget = await budget_for(conn, organization_id, proj["id"],
                                  {"project_ids": {proj["id"]}, "site_id": None, "visible": lambda p, s: True})
        over = budget["over_budget"]
        if not over:
            continue
        told = await _told(conn, organization_id, proj["id"], today)
        for user_id in people:
            new = to_tell(over, told.get(user_id, {}))
            if not new:
                continue
            async with conn.begin_nested():
                claimed = await repo.claim(
                    organization_id=organization_id, rule_key=RULE, subject_id=f"{proj['id']}:{user_id}",
                    occurred_on=today, recipient_user_id=user_id, project_id=proj["id"], site_id=None,
                    payload={"message": message(proj["name"], new), "crossed": {c["key"]: c["level"] for c in new},
                             "hold_until_window": True, "hold_days": 3})
            queued += 1 if claimed else 0
    return queued
