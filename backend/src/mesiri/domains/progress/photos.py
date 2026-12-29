"""WA-317: site photos on a piece of work (``progress_attachments``), the same rows the Places page, the period report,
the client page and the handover pack read. Whose photo it is and who may reach the work is checked by the route."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.infrastructure.postgres.repositories.progress_execution import (
    PostgresProgressExecutionRepository,
)
from mesiri_contracts.application.commands.progress import AttachEvidenceCommand


async def add_photos(conn: AsyncConnection, organization_id: uuid.UUID, activity_id: uuid.UUID, keys: Sequence[str],
                     user_id: uuid.UUID) -> tuple[int, int]:
    """Put the photos on the work, each once however often it is sent. Returns (added, total on the work now)."""
    # The work's row is held, so the same save sent twice at once cannot add a photo twice.
    await conn.execute(text("SELECT 1 FROM activities WHERE id = :a AND organization_id = :o FOR UPDATE"),
                       {"a": activity_id, "o": organization_id})
    there = set((await conn.execute(
        text("SELECT media_object_key FROM progress_attachments WHERE parent_type = 'ACTIVITY' AND parent_id = :a"),
        {"a": activity_id})).scalars())
    new = [k for k in dict.fromkeys(keys) if k not in there]
    if new:
        await PostgresProgressExecutionRepository().persist_attach_evidence(conn, AttachEvidenceCommand(
            command_id=f"cmd_{uuid.uuid4()}", correlation_id=str(uuid.uuid4()), organization_id=str(organization_id),
            activity_id=str(activity_id), media_object_keys=new, uploaded_by=str(user_id)))
    return len(new), len(there) + len(new)
