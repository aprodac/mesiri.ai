"""MP-03 (8 Nov 2026): "order cement by Thursday" comes to the people who order, before the site runs out.

One note a day per project, queued like the other reminders (``application/procurement/alerts.queue_reminders``;
outside the 24-hour window it waits for the person's next message, no Meta template), to the people who run the
project (owner, admin, project manager on it): the materials of the material plan (MP-02) whose order-by day is
within ``SOON_DAYS`` (or has passed), grouped in one message. Nothing when nothing needs ordering. A material stops
appearing once enough is in stock or on an open order (the plan counts open orders).

In each person's reply language (ST-15).
"""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

RULE = "material_order_by"
#: Materials whose order-by day is within this many days are in the note.
SOON_DAYS = 2
#: The plan looks this many weeks ahead for the note: the same as the dashboard's Material plan page (its default),
#: so the note and the page show the same "more needed" for a material.
WEEKS = 8
MANAGER_ROLES = ("ADMIN", "OWNER", "SUPER_ADMIN", "PROJECT_MANAGER")


_WORDS = {
    "english": {
        "head": "materials to order", "today": "today", "late": "today (it should have gone {day})",
        "source": ", {supplier} takes {days} days", "more": "• and {n} more.",
        "line": "• *{material}*: {short} {unit} more needed, short from {short_day} ({held} in stock and ordered). "
                "Order by {when}{source}.",
        "foot": "From the BOQ and the schedule. Planning › Material plan on the dashboard."},
    "manglish": {
        "head": "order cheyyenda materials", "today": "innu", "late": "innu thanne ({day}-nu cheyyendathaayirunnu)",
        "source": ", {supplier} {days} divasam edukkum", "more": "• pinne {n} ennam koodi.",
        "line": "• *{material}*: {short} {unit} koodi venam, {short_day} muthal thikayilla (stock-um order-um cherthu "
                "{held}). Order cheyyenda avasaana divasam: {when}{source}.",
        "foot": "BOQ-um schedule-um nokki. Dashboard-il Planning › Material plan."},
    "malayalam": {
        "head": "ഓർഡർ ചെയ്യേണ്ട മെറ്റീരിയലുകൾ", "today": "ഇന്ന്", "late": "ഇന്ന് തന്നെ ({day}-ന് ചെയ്യേണ്ടതായിരുന്നു)",
        "source": ", {supplier} {days} ദിവസം എടുക്കും", "more": "• പിന്നെ {n} എണ്ണം കൂടി.",
        "line": "• *{material}*: {short} {unit} കൂടി വേണം, {short_day} മുതൽ തികയില്ല (സ്റ്റോക്കും ഓർഡറും ചേർത്ത് {held}). "
                "ഓർഡർ ചെയ്യേണ്ട അവസാന ദിവസം: {when}{source}.",
        "foot": "BOQ-ഉം ഷെഡ്യൂളും നോക്കി. ഡാഷ്ബോർഡിൽ Planning › Material plan."},
}


def _day(d: datetime.date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def _num(value: Any) -> str:
    n = Decimal(str(value))
    return f"{n.quantize(Decimal(1)) if n == n.to_integral_value() else n.normalize():,}"


def due(rows: list[dict[str, Any]], today: datetime.date) -> list[dict[str, Any]]:
    """The plan's rows to order now or within ``SOON_DAYS``, soonest first."""
    soon = today + datetime.timedelta(days=SOON_DAYS)
    return sorted((r for r in rows if r.get("order_by") and r["order_by"] <= soon), key=lambda r: r["order_by"])


def order_message(project_name: str, rows: list[dict[str, Any]], today: datetime.date,
                  language: str = "english") -> str | None:
    """The note, or None when nothing needs ordering soon."""
    rows = due(rows, today)
    if not rows:
        return None
    w = _WORDS[language]
    lines = []
    for r in rows[:6]:
        held = Decimal(r["on_hand"]) + Decimal(r["on_order"])
        when = w["today"] if r["order_by"] <= today else _day(r["order_by"])
        if r["order_by"] < today:
            when = w["late"].format(day=_day(r["order_by"]))
        source = (w["source"].format(supplier=r["supplier"], days=r["lead_days"])
                  if r.get("supplier") and r.get("lead_known") else "")
        lines.append(w["line"].format(material=r["material"], short=_num(r["short_by"]), unit=r["unit"],
                                      short_day=_day(r["short_day"]), held=_num(held), when=when, source=source))
    more = len(rows) - 6
    if more > 0:
        lines.append(w["more"].format(n=more))
    return "\n".join([f"📦 *{project_name}*: {w['head']}", *lines, w["foot"]])


async def queue_material_reminders(conn: AsyncConnection, organization_id: uuid.UUID, today: datetime.date) -> int:
    from mesiri.application.procurement.alerts import reply_languages
    from mesiri.domains.materials.plan_router import load_plan
    from mesiri.domains.schedule.reminders import _people
    from mesiri.infrastructure.postgres.repositories.notifications import (
        PostgresNotificationRepository,
    )

    projects = (await conn.execute(text(
        "SELECT p.id, p.name FROM projects p WHERE p.organization_id = :org AND COALESCE(p.status, '') <> 'archived' "
        "AND p.stage NOT IN ('tender', 'closed') AND EXISTS (SELECT 1 FROM boq_material_norms n "
        "JOIN work_package_planned_items i ON i.id = n.planned_item_id JOIN work_packages w ON w.id = i.work_package_id "
        "WHERE w.project_id = p.id AND i.superseded_by_id IS NULL)"), {"org": organization_id})).mappings().all()
    languages = await reply_languages(conn, organization_id)
    repo = PostgresNotificationRepository(conn)
    queued = 0
    for proj in projects:
        result = await load_plan(conn, organization_id, proj["id"], today, WEEKS)
        if not due(result["materials"], today):
            continue
        for user_id in await _people(conn, organization_id, proj["id"], MANAGER_ROLES):
            async with conn.begin_nested():
                claimed = await repo.claim(
                    organization_id=organization_id, rule_key=RULE, subject_id=f"{proj['id']}:{user_id}",
                    occurred_on=today, recipient_user_id=user_id, project_id=proj["id"], site_id=None,
                    payload={"message": order_message(proj["name"], result["materials"], today, languages[user_id]),
                             "hold_until_window": True, "hold_days": 1})
            queued += 1 if claimed else 0
    return queued
