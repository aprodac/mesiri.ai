"""DOC-02: "S-101 rev C is out for Green Villa. Rev B is out of date", on WhatsApp, with the PDF.

When a drawing gets a new revision, the project's managers and site engineers hear of it, except whoever uploaded it.
Outside WhatsApp's 24-hour window it waits for the person's next message (up to a week). A message still waiting when
the drawing is replaced again or archived is dropped: nobody is sent a drawing that is out of date. Never about a
restricted paper. In each person's reply language (ST-15); the drawing's name and revision stay as typed.
"""

from __future__ import annotations

import datetime
import logging
import re
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.domains.documents import store

RULE = "drawing_revised"
ROLES = ("PROJECT_MANAGER", "SITE_ENGINEER")
HOLD_DAYS = 7
_log = logging.getLogger(__name__)


def _rev(value: str | None) -> str:
    return f"rev {value}" if value else "the earlier one"


_WORDS = {
    "english": ("New drawing", "{old} is out of date: use {new}.", "The earlier one", "this one"),
    "manglish": ("Puthiya drawing", "{old} ini upayogikkaruthu: {new} upayogikkuka.", "Pazhaya drawing", "ithu"),
    "malayalam": ("പുതിയ ഡ്രോയിങ്", "{old} ഇനി ഉപയോഗിക്കരുത്: {new} ഉപയോഗിക്കുക.", "പഴയ ഡ്രോയിങ്", "ഇത്"),
}


def message(doc: dict[str, Any], old_revision: str | None, project: str, language: str = "english") -> str:
    title, use, earlier, this = _WORDS[language]
    name = " ".join(x for x in (doc.get("number"), doc["title"] if doc["title"] != doc.get("number") else None) if x)
    new = f" {_rev(doc['revision'])}" if doc.get("revision") else ""
    use = use.format(old=f"Rev {old_revision}" if old_revision else earlier,
                     new=_rev(doc["revision"]) if doc.get("revision") else this)
    return f"📐 *{title}: {name}{new}*\n{project}. {use}"


def file_name(doc: dict[str, Any]) -> str:
    base = " ".join(x for x in (doc.get("number") or doc["title"], _rev(doc["revision"]) if doc.get("revision") else "") if x)
    return re.sub(r"[^A-Za-z0-9._ -]+", "-", base)[:70].strip() + ".pdf"


async def drop_waiting(conn: AsyncConnection, organization_id: uuid.UUID, doc_id: uuid.UUID) -> None:
    """Messages about this revision that have not gone yet never go."""
    await conn.execute(text(
        "UPDATE notifications SET status = 'skipped', skip_reason = 'drawing_replaced' WHERE organization_id = :org "
        "AND rule_key = :rule AND subject_id LIKE :doc AND status IN ('pending', 'waiting_window')"),
        {"org": organization_id, "rule": RULE, "doc": f"{doc_id}:%"})


async def tell_the_site(conn: AsyncConnection, organization_id: uuid.UUID, doc: dict[str, Any], old: dict[str, Any], *,
                        by: uuid.UUID | None, today: datetime.date) -> int:
    """Queue the note for a drawing that replaced ``old``. The drawing is kept whatever happens here."""
    from mesiri.application.procurement.alerts import reply_languages
    from mesiri.infrastructure.postgres.repositories.notifications import (
        PostgresNotificationRepository,
    )

    queued = 0
    try:
        async with conn.begin_nested():
            await drop_waiting(conn, organization_id, old["id"])
            if doc["folder"] != "drawing" or store.is_restricted(doc):
                return 0
            project = await store.project_name(conn, organization_id, doc["project_id"])
            people = (await conn.execute(text(
                "SELECT DISTINCT u.id FROM users u JOIN project_members m ON m.user_id = u.id AND m.project_id = :p "
                "WHERE u.organization_id = :org AND u.status = 'active' AND u.whatsapp_number IS NOT NULL "
                "AND upper(u.role) = ANY(:roles) AND u.id IS DISTINCT FROM CAST(:by AS uuid)"),
                {"org": organization_id, "p": doc["project_id"], "roles": list(ROLES), "by": by})).scalars().all()
            payload: dict[str, Any] = {"hold_until_window": True, "hold_days": HOLD_DAYS}
            if doc.get("content_type") == "application/pdf":
                payload |= {"document_object_key": doc["object_key"], "document_filename": file_name(doc),
                            "document_shows": f"Drawing PDF {file_name(doc)}"}
            languages = await reply_languages(conn, organization_id)
            repo = PostgresNotificationRepository(conn)
            for user_id in people:
                claimed = await repo.claim(
                    organization_id=organization_id, rule_key=RULE, subject_id=f"{doc['id']}:{user_id}",
                    occurred_on=today, recipient_user_id=user_id, project_id=doc["project_id"], site_id=None,
                    payload=payload | {"message": message(doc, old.get("revision"), project or "", languages[user_id])})
                queued += 1 if claimed else 0
    except Exception:  # noqa: BLE001 -- the drawing is kept; the message is a courtesy
        _log.warning("documents.revision_note_failed", exc_info=True)
        return 0
    return queued
