"""WA-317: site photos on a piece of work (``progress_attachments``), the same rows the Places page, the period report,
the client page and the handover pack read. Whose photo it is and who may reach the work is checked by the route."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from typing import Any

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


async def remove_photo(conn: AsyncConnection, organization_id: uuid.UUID, activity_id: uuid.UUID, photo_id: uuid.UUID,
                       user_id: uuid.UUID, reason: str | None = None) -> bool:
    """WEB-108: take one photo off the work, and so off every page that reads ``progress_attachments``. What it was goes
    into the work's change history (``activity_corrections``); the stored file is kept, so a mistake can be put right.
    An approved day's report gets a new version without the photo, still approved and not sent again. False when the
    photo is not on this work."""
    from mesiri.infrastructure.postgres.repositories.progress import PostgresProgressReadRepository

    row = (await conn.execute(text(
        "DELETE FROM progress_attachments pa WHERE pa.id = :photo AND EXISTS (SELECT 1 FROM activities a "
        "WHERE a.id = :a AND a.organization_id = :o) AND ((pa.parent_type = 'ACTIVITY' AND pa.parent_id = :a) OR "
        "(pa.parent_type = 'PROGRESS_UPDATE' AND pa.parent_id IN (SELECT u.id FROM progress_updates u "
        "WHERE u.activity_id = :a))) RETURNING pa.*"),
        {"photo": photo_id, "a": activity_id, "o": organization_id})).mappings().first()
    if row is None:
        return False
    await PostgresProgressReadRepository(conn)._record_correction(
        activity_id=activity_id, field_name="photo", old_value=dict(row), new_value=None, reason=reason,
        corrected_by_user_id=user_id, correlation_id=None)
    await _off_approved_reports(conn, organization_id, activity_id, row["media_object_key"])
    return True


def without_photo(payload: dict[str, Any], work: dict[str, Any], key: str) -> dict[str, Any] | None:
    """The report's payload with the photo taken off that work and the counts put right; None when it is not on it.
    Nothing else changes: a rebuild would also bring in whatever was saved after the approval."""
    out = json.loads(json.dumps(payload))
    holding = [a for a in out.get("activities") or [] if any(p.get("object_key") == key for p in a.get("photos") or [])]
    # The payload names its work in words only; the same picture can be on two pieces of work.
    line = next((a for a in holding if (a.get("work_type"), a.get("narrative")) == (work["work_type"], work["narrative"])),
                holding[0] if holding else None)
    if line is None:
        return None
    line["photos"] = [p for p in line["photos"] if p.get("object_key") != key]
    for counted in (line, out):
        counted["evidence_count"] = max(int(counted.get("evidence_count") or 0) - 1, 0)
    return out


async def _off_approved_reports(conn: AsyncConnection, organization_id: uuid.UUID, activity_id: uuid.UUID,
                                key: str) -> None:
    from mesiri.infrastructure.postgres.repositories.dpr import PostgresDprRepository

    work = dict((await conn.execute(text(
        "SELECT project_id, site_id, work_type, narrative FROM activities WHERE id = :a"), {"a": activity_id})).mappings().one())
    reports = (await conn.execute(text(
        "SELECT dr.id, v.id AS version_id, v.payload, v.narrative_summary FROM daily_reports dr "
        "JOIN daily_report_versions v ON v.id = dr.current_version_id "
        "WHERE dr.organization_id = :o AND dr.project_id = :p AND dr.site_id = :s AND dr.level::text = 'SITE' "
        "AND dr.status::text IN ('APPROVED', 'PUBLISHED') AND strpos(v.payload::text, :key) > 0 FOR UPDATE OF dr"),
        {"o": organization_id, "p": work["project_id"], "s": work["site_id"], "key": key})).mappings().all()
    for report in reports:
        payload = report["payload"]
        new = without_photo(json.loads(payload) if isinstance(payload, str) else payload, work, key)
        if new is None:
            continue
        made = await PostgresDprRepository(conn).revise_version(
            daily_report_id=report["id"], payload=new, narrative_summary=report["narrative_summary"],
            revision_reason="Photo removed", reset_status=False)
        # Still the day that person approved.
        await conn.execute(text(
            "UPDATE daily_report_versions v SET approved_by_user_id = old.approved_by_user_id, "
            "approved_at = old.approved_at FROM daily_report_versions old WHERE v.id = :new AND old.id = :old"),
            {"new": made["id"], "old": report["version_id"]})
