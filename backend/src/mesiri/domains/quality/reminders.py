"""QC-01: "the cubes for the first-floor slab are 7 days old today: send them to the lab", on WhatsApp.

Once per set and age, on the day the test falls due (or up to three days after, when nothing ran that day), to the
project's managers and its site engineers who work on that site. Queued like the other reminders
(``application/procurement/alerts.queue_reminders``): outside WhatsApp's 24-hour window it waits for the person's next
message. Nothing once the result is in. English only for now, like the cost card.
"""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.domains.quality import store

RULE = "cube_test_due"
ROLES = ("PROJECT_MANAGER", "SITE_ENGINEER")


def message(cube: dict, today: datetime.date) -> str:
    late = (today - cube["due_on"]).days
    when = "today" if late == 0 else f"since {cube['due_on'].strftime('%d %b').lstrip('0')}"
    where = " · ".join(x for x in (cube["project_name"], cube["site_name"]) if x)
    return (f"🧊 *{cube['age']}-day cube test due {when}*\n{cube['title']} (M{cube['grade']}), {where}, cast "
            f"{cube['cast_on'].strftime('%d %b').lstrip('0')}.\nWhen the lab report comes, add the strength on Quality checks on the dashboard.")


async def _module_on(conn: AsyncConnection, organization_id: uuid.UUID) -> bool:
    from mesiri.domains.organizations import settings as org_settings
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )

    stored = await PostgresOrganizationSettingsRepository(conn).get(organization_id, org_settings.ENABLED_MODULES)
    return org_settings.module_enabled("tasks", stored)


async def _people(conn: AsyncConnection, org: uuid.UUID, cube: dict) -> list[uuid.UUID]:
    """Active project managers and site engineers on the project with WhatsApp; one limited to some sites only for a
    set cast at one of them."""
    return list((await conn.execute(text(
        "SELECT DISTINCT u.id FROM users u JOIN project_members m ON m.user_id = u.id AND m.project_id = :p "
        "WHERE u.organization_id = :org AND u.status = 'active' AND u.whatsapp_number IS NOT NULL "
        "AND upper(u.role) = ANY(:roles) AND (m.site_access_mode IS DISTINCT FROM 'custom_sites' OR EXISTS ("
        "SELECT 1 FROM site_members sm WHERE sm.user_id = u.id AND sm.site_id = CAST(:s AS uuid)))"),
        {"org": org, "p": cube["project_id"], "s": cube["site_id"], "roles": list(ROLES)})).scalars().all())


async def queue_cube_reminders(conn: AsyncConnection, organization_id: uuid.UUID, today: datetime.date) -> int:
    from mesiri.infrastructure.postgres.repositories.notifications import (
        PostgresNotificationRepository,
    )

    due = await store.cubes_due(conn, organization_id, today)
    if not due or not await _module_on(conn, organization_id):
        return 0
    repo = PostgresNotificationRepository(conn)
    queued = 0
    for cube in due:
        for user_id in await _people(conn, organization_id, cube):
            async with conn.begin_nested():
                claimed = await repo.claim(
                    organization_id=organization_id, rule_key=RULE, subject_id=f"{cube['id']}:{cube['age']}:{user_id}",
                    occurred_on=cube["due_on"], recipient_user_id=user_id, project_id=cube["project_id"],
                    site_id=cube["site_id"],
                    payload={"message": message(cube, today), "hold_until_window": True, "hold_days": 3})
            queued += 1 if claimed else 0
    return queued
