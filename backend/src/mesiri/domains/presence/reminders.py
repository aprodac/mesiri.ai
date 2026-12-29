"""MOB-26: one WhatsApp message in the evening to the company's admins with what stood out in the site engineers'
check-ins. Nothing when nothing stood out, when nobody checked in that day (a holiday), or while on-duty mode is off.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.domains.organizations import settings as org_settings
from mesiri.domains.presence import logic, store

RULE = "duty_summary"
AFTER = datetime.time(19, 0)
SHOWN = 8


def message(day: datetime.date, people: list[dict[str, Any]]) -> str | None:
    """The day's exceptions, person by person."""
    odd = [p for p in people if p["flags"]]
    if not odd or not any(p["shifts"] for p in people):
        return None
    lines = [f"📍 *Site engineers, {day.strftime('%d %b').lstrip('0')}*"]
    for p in odd[:SHOWN]:
        lines.append(f"\n*{p['name']}*" + (f": at site {logic.duration(p['site_minutes'])} of {logic.duration(p['minutes'])}" if p["shifts"] else ""))
        lines += [f"• {text}" for text in dict.fromkeys(f["text"] for f in p["flags"])]
    if len(odd) > SHOWN:
        lines.append(f"\nand {len(odd) - SHOWN} more")
    fine = len(people) - len(odd)
    if fine:
        lines.append(f"\n{fine} other{'s' if fine > 1 else ''}: nothing to look at.")
    lines.append("\nAsk before you decide: phones lose signal and people run errands. Details: Site engineers on the dashboard.")
    return "\n".join(lines)


async def queue_duty_summary(conn: AsyncConnection, organization_id: uuid.UUID, today: datetime.date,
                             now: datetime.datetime) -> int:
    from mesiri.domains.presence.router import people_day
    from mesiri.infrastructure.postgres.repositories.notifications import (
        PostgresNotificationRepository,
    )
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )

    settings = PostgresOrganizationSettingsRepository(conn)
    on_duty = await settings.get(organization_id, org_settings.ON_DUTY)
    if not isinstance(on_duty, dict) or not on_duty.get("enabled"):
        return 0
    if not org_settings.module_enabled("labour", await settings.get(organization_id, org_settings.ENABLED_MODULES)):
        return 0
    if now.astimezone(ZoneInfo(await store.zone(conn, organization_id))).time() < AFTER:
        return 0
    body = message(today, await people_day(conn, organization_id, today, now, on_duty["start_by"]))
    if body is None:
        return 0
    repo, queued = PostgresNotificationRepository(conn), 0
    admins = (await conn.execute(text(
        "SELECT id FROM users WHERE organization_id = :o AND status = 'active' AND whatsapp_number IS NOT NULL "
        "AND upper(role) IN ('ADMIN', 'OWNER')"), {"o": organization_id})).scalars().all()
    for user_id in admins:
        async with conn.begin_nested():
            claimed = await repo.claim(organization_id=organization_id, rule_key=RULE, subject_id=str(user_id), occurred_on=today,
                                       recipient_user_id=user_id, payload={"message": body, "hold_until_window": True, "hold_days": 1})
        queued += 1 if claimed else 0
    return queued
