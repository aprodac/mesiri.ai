"""DOC-06: "the building permit for Green Villa runs out on Thu 3 Dec", on WhatsApp.

Twice per paper, 15 days and 3 days before ``valid_until`` (or on the first check after that, for a paper kept later
than that or a day nothing ran), to the company's owner and admins. A changed date starts again; a paper that ran out
already, was replaced or archived, or whose project is archived or closed is left alone. Queued like the other
reminders (``application/procurement/alerts.queue_reminders``): outside WhatsApp's 24-hour window it waits for the
person's next message. English only for now, like the cube-test reminder.
"""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

RULE = "document_expiring"
#: Days before the date, the nearest first.
MARKS = (3, 15)
ROLES = ("OWNER", "ADMIN")


def mark_for(valid_until: datetime.date, today: datetime.date) -> int | None:
    """Which of the reminders is due today; None when it is too early or the date has passed."""
    left = (valid_until - today).days
    return next((m for m in MARKS if left <= m), None) if left >= 0 else None


def message(title: str, project: str, valid_until: datetime.date, today: datetime.date) -> str:
    left = (valid_until - today).days
    when = {0: "today", 1: "tomorrow"}.get(left) or f"on {valid_until.strftime('%a')} {valid_until.day} {valid_until.strftime('%b')}"
    return (f"📄 *{title}* for {project} runs out {when}{f' ({left} days left)' if left > 1 else ''}.\n"
            "Once it is renewed, add the new one on Documents on the dashboard.")


async def queue_document_reminders(conn: AsyncConnection, organization_id: uuid.UUID, today: datetime.date) -> int:
    from mesiri.infrastructure.postgres.repositories.notifications import (
        PostgresNotificationRepository,
    )

    papers = (await conn.execute(text(
        "SELECT d.id, d.title, d.valid_until, d.project_id, p.name AS project FROM project_documents d "
        "JOIN projects p ON p.id = d.project_id WHERE d.organization_id = :org AND d.status = 'current' "
        "AND d.valid_until BETWEEN CAST(:today AS date) AND CAST(:today AS date) + CAST(:days AS integer) "
        "AND COALESCE(p.status, '') <> 'archived' AND COALESCE(p.stage, '') <> 'closed' ORDER BY d.valid_until"),
        {"org": organization_id, "today": today, "days": max(MARKS)})).all()
    if not papers:
        return 0
    people = (await conn.execute(text(
        "SELECT id FROM users WHERE organization_id = :org AND status = 'active' AND whatsapp_number IS NOT NULL "
        "AND upper(role) = ANY(:roles)"), {"org": organization_id, "roles": list(ROLES)})).scalars().all()
    repo = PostgresNotificationRepository(conn)
    queued = 0
    for paper in papers:
        mark = mark_for(paper.valid_until, today)
        for user_id in people:
            async with conn.begin_nested():
                claimed = await repo.claim(
                    organization_id=organization_id, rule_key=RULE, subject_id=f"{paper.id}:{mark}:{user_id}",
                    # The paper's own date, not today's: once per reminder, and again when the date is changed.
                    occurred_on=paper.valid_until, recipient_user_id=user_id, project_id=paper.project_id, site_id=None,
                    payload={"message": message(paper.title, paper.project, paper.valid_until, today),
                             "hold_until_window": True, "hold_days": 3})
            queued += 1 if claimed else 0
    return queued
