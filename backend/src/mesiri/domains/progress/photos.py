"""WA-317: site photos on a piece of work (``progress_attachments``), the same rows the Places page, the period report,
the client page and the handover pack read. Whose photo it is and who may reach the work is checked by the route."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.infrastructure.postgres.repositories.progress_execution import (
    PostgresProgressExecutionRepository,
)
from mesiri_contracts.application.commands.progress import AttachEvidenceCommand
from mesiri_contracts.common.storage import ObjectStoragePort


async def keep_photo(storage: ObjectStoragePort, organization_id: uuid.UUID, activity_id: uuid.UUID,
                     data_base64: str, content_type: str) -> str:
    """WEB-106: store a photo sent from the dashboard and give its key, named by its contents: the same picture sent
    again has the same key, so ``add_photos`` keeps it once. A 422 the person can read when it is not a photo."""
    from mesiri.domains.expenses.bill_file import decode_bill

    try:
        data, extension, kind = decode_bill(data_base64, content_type, what="photo")
        if not kind.startswith("image/"):
            raise ValueError("Add a photo, not a PDF.")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    key = f"org/{organization_id}/work/{activity_id}/photo-{hashlib.sha256(data).hexdigest()[:32]}.{extension}"
    await storage.put_object(key, data, content_type=kind)
    return key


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
