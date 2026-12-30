"""REST API for the Progress (Daily Reporting) module.

Mounted at /progress so:
  GET    /progress/activities                        list activities
  GET    /progress/activities/{activity_id}           one activity with
                                                       quantities/progress
                                                       updates/attachments
  PATCH  /progress/activities/{activity_id}           correct header fields
  DELETE /progress/activities/{activity_id}           undo (soft delete)
  PATCH  /progress/activities/{id}/updates/{update_id} correct a quantity
  DELETE /progress/activities/{id}/updates/{update_id} undo a progress update
  GET    /progress/activities/{id}/corrections        the audit trail

A brand-new Activity/Progress Update is always WhatsApp-confirmed (plan
principle P2), owned by application/progress/* + progress_execution.py --
never created here. Correcting or undoing one already recorded IS written
here, dashboard-direct with no confirm step (ADR-D14/D15,
docs/execution/DAILY_REPORTING_PLAN.md), the same pattern Site Issues
below already use for their own dashboard-direct writes.
"""

from __future__ import annotations

import datetime
import json
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.authorization.context import AuthorizationContext
from mesiri.domains.projects.router import get_auth_context
from mesiri.domains.shared.media import require_our_photo, signed_media_url
from mesiri.domains.shared.modules import require_module
from mesiri.infrastructure.objectstorage.dependency import get_object_storage
from mesiri.infrastructure.postgres.dependency import get_db_conn
from mesiri.infrastructure.postgres.repositories.progress import PostgresProgressReadRepository
from mesiri_contracts.application.results.execution_result import ExecutionStatus
from mesiri_contracts.common.storage import ObjectStoragePort

from .photos import add_photos, keep_photo, remove_photo
from .responses import (
    ActivitiesListResponse,
    ActivityCorrectionsListResponse,
    ActivityDetailResponse,
    CorrectActivityRequest,
    CorrectProgressUpdateRequest,
    CreateSiteIssueRequest,
    OperationsSettingsResponse,
    ResolveSiteIssueRequest,
    SiteIssueResponse,
    SiteIssuesListResponse,
    UpdateOperationsSettingsRequest,
    UpdateSiteIssueRequest,
    VoidActivityRequest,
    VoidProgressUpdateRequest,
    WontFixSiteIssueRequest,
)

router = APIRouter(
    prefix="/progress",
    tags=["progress"],
    dependencies=[Depends(require_module("dpr"))],
)



def _resolve_project_ids(
    auth_context: AuthorizationContext, project_id: uuid.UUID | None
) -> tuple[set[uuid.UUID] | None, bool]:
    """Returns (project_ids filter, denied). denied=True means caller has no
    access at all. Identical to materials/router.py and workforce/router.py's
    helper of the same name."""
    if project_id is not None:
        if not auth_context.project_scope.grants_all_org_projects:
            if project_id not in auth_context.project_scope.project_ids:
                return None, True
        return {project_id}, False
    if not auth_context.project_scope.grants_all_org_projects:
        if not auth_context.project_scope.project_ids:
            return None, True
        return auth_context.project_scope.project_ids, False
    return None, False


def _site_filter_denied(
    auth_context: AuthorizationContext,
    project_id: uuid.UUID | None,
    site_id: uuid.UUID | None,
) -> bool:
    if site_id is None:
        return False
    if project_id is None:
        return not auth_context.project_scope.grants_all_org_projects
    site_scope = auth_context.site_scope_for_project(project_id)
    if site_scope.grants_all_sites:
        return False
    return site_id not in site_scope.site_ids


class RecordActivityQuantity(BaseModel):
    """One measured quantity of the work, in the unit the person said ("sqm", "bags")."""

    quantity: Decimal = Field(gt=0)
    unit: str = Field(min_length=1)
    work_type: str | None = None
    measurement_type: Literal["ACHIEVED", "CUMULATIVE"] = "ACHIEVED"


#: WA-317: the most photos one save puts on a piece of work (a WhatsApp album is at most 30).
MAX_PHOTOS_PER_SAVE = 30


class RecordActivityRequest(BaseModel):
    project_id: uuid.UUID
    site_id: uuid.UUID
    activity_date: datetime.date
    work_type: str | None = None
    narrative: str | None = None
    contractor: str | None = None
    started_at: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    ended_at: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    quantities: list[RecordActivityQuantity] = Field(default_factory=list)
    source: Literal["dashboard", "whatsapp_text", "whatsapp_voice", "whatsapp_image"] = "dashboard"
    #: LP-02: where on site, in words ("first floor Room-2", "FF R2", "onnam nila kitchen"), or the place's id.
    place: str | None = Field(default=None, max_length=120)
    place_id: uuid.UUID | None = None
    #: LP-02: the work is finished at that place ("plastering done in R2"): saved as the work's completion.
    finished: bool = False
    #: WA-317: photos of this work, by the storage key WhatsApp received them under (this company's own only).
    media_object_keys: list[str] = Field(default_factory=list, max_length=MAX_PHOTOS_PER_SAVE)


@router.post("/activities", status_code=201)
async def record_activity(
    body: RecordActivityRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Record work done at a site (WA-121): the same save as a WhatsApp work report
    (``ExecuteConfirmedCreateActivityHandler.execute``: units resolved, then saved),
    so the DPR and progress read it the same way. A narrative, quantities, or both.
    Send an ``Idempotency-Key`` to make a retry safe. 201 recorded, 200 the same key
    again, 422 refused with the reasons."""
    from mesiri.application.progress.handlers import ExecuteConfirmedCreateActivityHandler
    from mesiri.application.progress.resolution import PostgresProgressUnitResolver
    from mesiri.domains.shared.execution import (
        assert_site_in_project,
        execution_response,
        handler_database,
        idempotency_uuid,
    )
    from mesiri.infrastructure.postgres.repositories.progress_execution import (
        PostgresProgressExecutionRepository,
    )
    from mesiri_contracts.application.commands.progress import (
        ActivityQuantityInput,
        CreateActivityCommand,
    )

    _, denied = _resolve_project_ids(auth_context, body.project_id)
    if denied or _site_filter_denied(auth_context, body.project_id, body.site_id):
        raise HTTPException(status_code=403, detail="Not authorized for this project or site")
    await assert_site_in_project(conn, auth_context.organization_id, body.project_id, body.site_id)
    for photo in body.media_object_keys:
        await require_our_photo(conn, auth_context.organization_id, photo)
    location_id, place_label = await _place_for(conn, auth_context.organization_id, body)
    key = idempotency_uuid(auth_context.organization_id, idempotency_key)
    cmd = CreateActivityCommand(
        command_id=f"cmd_{uuid.uuid4()}",
        idempotency_key=key,
        correlation_id=key,
        organization_id=str(auth_context.organization_id),
        project_id=str(body.project_id),
        site_id=str(body.site_id),
        work_type=body.work_type,
        narrative=(body.narrative or "").strip() or None,
        contractor=body.contractor,
        started_at=body.started_at,
        ended_at=body.ended_at,
        quantities=[
            ActivityQuantityInput(
                quantity=q.quantity, unit=q.unit.strip(), work_type=q.work_type or body.work_type,
                measurement_type=q.measurement_type,
            )
            for q in body.quantities
        ],
        activity_date=body.activity_date,
        occurred_date_source="stated_by_user",
        source=body.source,
        created_by=str(auth_context.user_id),
        location_id=str(location_id) if location_id else None,
    )
    database = handler_database(request)
    repo = PostgresProgressExecutionRepository()
    handler = ExecuteConfirmedCreateActivityHandler(db=database, repo=repo, resolver=PostgresProgressUnitResolver())
    result = await handler.execute(cmd)
    if body.finished and result.material_row_id and result.status in (ExecutionStatus.SUCCEEDED,
                                                              ExecutionStatus.ALREADY_EXECUTED):
        await _mark_finished(database, repo, auth_context, result.material_row_id, key, body)
    if body.media_object_keys and result.material_row_id and result.status in (ExecutionStatus.SUCCEEDED,
                                                                               ExecutionStatus.ALREADY_EXECUTED):
        # A retry after a dropped reply adds only what is missing.
        async with database.transaction() as tx:
            await add_photos(tx, auth_context.organization_id, uuid.UUID(result.material_row_id),
                             body.media_object_keys, auth_context.user_id)
    response = execution_response(result)
    boq: list[dict] = []
    if result.status in (ExecutionStatus.SUCCEEDED, ExecutionStatus.ALREADY_EXECUTED) and result.material_row_id \
            and body.quantities:
        # BOQ-01: the work goes on its BOQ line by itself when the line is clear; else the lines to tap from.
        # BOQ-01c: the same key again (a retry after a dropped reply) is told the same, and links nothing.
        from mesiri.domains.progress.boq_router import place_new_work

        placed = await place_new_work(conn, auth_context.organization_id, uuid.UUID(result.material_row_id),
                                      link=result.status == ExecutionStatus.SUCCEEDED)
        # BOQ-01b (security): the BOQ's lines are seen only by the roles that see the BOQ page (CC-11 boundary).
        # Anyone's clear work is still put on its line; only what it says back, and the question, are for them.
        boq = boq_seen_by(auth_context.role, placed)
    if (place_label or boq) and response.status_code in (200, 201):
        payload = json.loads(response.body)
        if place_label:
            payload["place"] = place_label
            payload["finished"] = body.finished
        if boq:
            payload["boq"] = boq
        return JSONResponse(status_code=response.status_code, content=payload)
    return response


class WorkPhotoFile(BaseModel):
    """A site photo sent from the web: base64, 700 KB at most (``expenses/bill_file.py``)."""
    data_base64: str
    content_type: str


class WorkPhotos(BaseModel):
    media_object_keys: list[str] = Field(default_factory=list, max_length=MAX_PHOTOS_PER_SAVE,
                                         description="The storage keys WhatsApp received the photos under")
    file: WorkPhotoFile | None = Field(default=None, description="WEB-106: one photo from the dashboard, instead of keys")

    @model_validator(mode="after")
    def _one_way(self) -> WorkPhotos:
        if bool(self.media_object_keys) == (self.file is not None):
            raise ValueError("Send WhatsApp photos or a file, one of the two")
        return self


@router.post("/activities/{activity_id}/photos", status_code=201)
async def add_work_photos(
    activity_id: uuid.UUID,
    body: WorkPhotos,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
    object_storage: ObjectStoragePort = Depends(get_object_storage),
):
    """WA-317: put site photos on work already saved. Only for work this person can reach, only photos their own
    company received; a photo already on it is not added twice. ``added`` and ``total`` say how many it has now.
    WEB-106: or one photo from the dashboard (``file``), kept under this work's own name for its contents, so the
    same picture sent again is still one photo."""
    await _authorized_activity_or_404(PostgresProgressReadRepository(conn), auth_context, activity_id)
    for photo in body.media_object_keys:
        await require_our_photo(conn, auth_context.organization_id, photo)
    keys = body.media_object_keys
    if body.file is not None:
        keys = [await keep_photo(object_storage, auth_context.organization_id, activity_id, body.file.data_base64,
                                 body.file.content_type)]
    added, total = await add_photos(conn, auth_context.organization_id, activity_id, keys, auth_context.user_id)
    return {"id": str(activity_id), "added": added, "total": total}


@router.delete("/activities/{activity_id}/photos/{photo_id}")
async def remove_work_photo(
    activity_id: uuid.UUID,
    photo_id: uuid.UUID,
    reason: str | None = Query(default=None, max_length=300),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """WEB-108: take a wrong photo off work this person can reach, on an approved day too (as a correction is). It
    leaves the client's page, Places, the gallery, the handover pack and the day's report; a report already sent
    stays as it was sent."""
    await _authorized_activity_or_404(PostgresProgressReadRepository(conn), auth_context, activity_id)
    if not await remove_photo(conn, auth_context.organization_id, activity_id, photo_id, auth_context.user_id,
                              (reason or "").strip() or None):
        raise HTTPException(status_code=404, detail="Photo not found")
    return {"status": "success"}


def boq_seen_by(role: str | None, placed: list[dict]) -> list[dict]:
    """BOQ-01b (security): what a work save tells its sender about the BOQ: everything for the roles that see the BOQ
    page (``may_view_expenses``), nothing for the others (their clear work is still put on its line)."""
    from mesiri.authorization.roles import may_view_expenses

    return placed if may_view_expenses(role) else []


class WorkBoqLine(BaseModel):
    line_id: uuid.UUID | None = Field(description="The BOQ line this work is on (from the save's `boq` choices); "
                                                  "null takes it off")


@router.put("/activities/{activity_id}/quantities/{quantity_id}/boq-line")
async def put_own_work_on_line(
    activity_id: uuid.UUID,
    quantity_id: uuid.UUID,
    body: WorkBoqLine,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """BOQ-01: put saved work on a BOQ line, or off it (the WhatsApp tap on "Which BOQ line?" / "Change BOQ line").
    Only the roles that see the BOQ (``may_view_expenses``, as the BOQ page), and only for work they can reach
    (``_authorized_activity_or_404``). The same check as the BOQ page (``set_work_line_checked``: this project,
    same unit, not on a work order). Returns the line's name, no rates."""
    from mesiri.authorization.roles import may_view_expenses
    from mesiri.domains.progress.boq_router import set_work_line_checked
    from mesiri.infrastructure.postgres.repositories.boq import PostgresBoqRepository

    if not may_view_expenses(auth_context.role):
        raise HTTPException(status_code=403, detail="Only the people who see the BOQ can put work on its lines")
    item = await _authorized_activity_or_404(PostgresProgressReadRepository(conn), auth_context, activity_id)
    repo = PostgresBoqRepository(conn)
    if not any(str(w["id"]) == str(quantity_id) for w in await repo.activity_work(auth_context.organization_id,
                                                                                    activity_id)):
        raise HTTPException(status_code=404, detail="Work update not found")
    line = await set_work_line_checked(repo, auth_context.organization_id, item["project_id"], quantity_id,
                                       body.line_id)
    return {"quantity_id": str(quantity_id), "line": {"id": str(line["id"]), "work": line["work_type"]} if line
            else None}


async def _place_for(conn: AsyncConnection, org: uuid.UUID,
                     body: RecordActivityRequest) -> tuple[uuid.UUID | None, str | None]:
    """LP-02: the place the work is at, from its id or the words (one resolver: domains/places/names.py). Words that
    fit several places, or none, are refused with the places to choose from, so the person is asked once."""
    if body.place_id is None and not (body.place or "").strip():
        return None, None
    from mesiri.domains.places import names
    from mesiri.domains.places import store as places

    rows = await places.places(conn, org, body.project_id)
    if body.place_id is not None:
        row = next((r for r in rows if r["id"] == body.place_id), None)
        if row is None:
            raise HTTPException(status_code=422, detail=["That place is not in this project"])
        return row["id"], row["label"]
    if not rows:
        # No floors or rooms set up for this project: the work is saved without a place (never refused for it).
        return None, None
    match = names.resolve(body.place or "", places.as_names(rows))
    if match.place is None:
        labels = {r["id"]: r["label"] for r in rows}
        options = [labels[o.id] for o in match.options if o.id in labels] or \
                  [r["label"] for r in rows if r["parent_id"] is None]
        raise HTTPException(status_code=422, detail=[
            f"Which place is '{body.place}'? It could be: " + ", ".join(options[:12])
            + ". Prepare it again with the place as written here."])
    label = next(r["label"] for r in rows if r["id"] == match.place.id)
    return match.place.id, label


async def _mark_finished(database, repo, auth_context: AuthorizationContext, activity_id: str, key: str,
                         body: RecordActivityRequest) -> None:
    """The work is finished: a COMPLETED update on it (the same as a WhatsApp "done"), so places show it done."""
    from mesiri_contracts.application.commands.progress import AddProgressUpdateCommand

    done_key = str(uuid.uuid5(uuid.UUID(key), "finished"))
    cmd = AddProgressUpdateCommand(
        command_id=f"cmd_{uuid.uuid4()}", idempotency_key=done_key, correlation_id=key,
        organization_id=str(auth_context.organization_id), activity_id=activity_id, update_kind="COMPLETED",
        occurred_at=datetime.datetime.combine(body.activity_date, datetime.time(12), tzinfo=datetime.UTC),
        source=body.source, created_by=str(auth_context.user_id),
    )
    async with database.transaction() as conn:
        if await repo.check_idempotency(conn, done_key) is None:
            await repo.persist_add_progress_update_success(conn, cmd)


@router.get("/activities", response_model=ActivitiesListResponse)
async def list_activities(
    project_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    status: str | None = None,
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """List activities within the caller's organization and project scope."""
    project_ids, denied = _resolve_project_ids(auth_context, project_id)
    if denied or _site_filter_denied(auth_context, project_id, site_id):
        return {"items": [], "total": 0}

    repo = PostgresProgressReadRepository(conn)
    items, total = await repo.list_activities(
        organization_id=auth_context.organization_id,
        project_ids=project_ids,
        site_id=site_id,
        date_from=date_from,
        date_to=date_to,
        status=status,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total}


@router.get("/activities/{activity_id}", response_model=ActivityDetailResponse)
async def get_activity(
    activity_id: uuid.UUID,
    photo_links: bool = Query(default=False, description="Give each photo a short-lived `url`"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
    object_storage: ObjectStoragePort = Depends(get_object_storage),
):
    """One piece of work with its amounts, updates and photos."""
    repo = PostgresProgressReadRepository(conn)
    item = await repo.get_activity(auth_context.organization_id, activity_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    if _site_filter_denied(auth_context, item["project_id"], item["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this activity")
    _project_ids, denied = _resolve_project_ids(auth_context, item["project_id"])
    if denied:
        raise HTTPException(status_code=403, detail="Not authorized for this activity")

    for photo in item["attachments"] if photo_links else ():
        photo["url"] = await signed_media_url(object_storage, photo["media_object_key"])
    return item


async def _authorized_activity_or_404(
    repo: PostgresProgressReadRepository, auth_context: AuthorizationContext, activity_id: uuid.UUID
) -> dict:
    """Shared existence + scope check every correction/undo endpoint below
    needs before touching anything -- mirrors get_activity's own checks."""
    item = await repo.get_activity(auth_context.organization_id, activity_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    if _site_filter_denied(auth_context, item["project_id"], item["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this activity")
    _project_ids, denied = _resolve_project_ids(auth_context, item["project_id"])
    if denied:
        raise HTTPException(status_code=403, detail="Not authorized for this activity")
    return item


@router.patch("/activities/{activity_id}", response_model=ActivityDetailResponse)
async def correct_activity(
    activity_id: uuid.UUID,
    payload: CorrectActivityRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Correct one or more Activity header fields (ADR-D14) -- work_type,
    location_id, contractor, narrative, activity_date -- or the amount it was
    saved with (quantity, unit_id). Allowed even once
    the day is part of an approved daily report; that report is revised
    instead of left silently wrong."""
    repo = PostgresProgressReadRepository(conn)
    item = await _authorized_activity_or_404(repo, auth_context, activity_id)

    amount = ("quantity", "unit_id", "quantity_id")
    changes = payload.model_dump(exclude_unset=True, exclude={"reason", *amount})
    if payload.quantity is None and (payload.unit_id or payload.quantity_id):
        raise HTTPException(status_code=422, detail="Say the right quantity too.")
    if payload.quantity is not None:
        rows = [q for q in item["quantities"] if payload.quantity_id in (None, q["id"])]
        if len(rows) != 1:
            raise HTTPException(status_code=422, detail=(
                "This work has more than one amount: say which one (quantity_id)." if rows
                else "This work was saved without an amount of its own."))
        await repo.correct_activity_quantity_row(
            organization_id=auth_context.organization_id,
            quantity_id=rows[0]["id"],
            quantity=payload.quantity,
            unit_id=payload.unit_id,
            reason=payload.reason,
            corrected_by_user_id=auth_context.user_id,
        )
    try:
        updated = await repo.correct_activity_fields(
            organization_id=auth_context.organization_id,
            activity_id=activity_id,
            changes=changes,
            reason=payload.reason,
            corrected_by_user_id=auth_context.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    return updated


@router.delete("/activities/{activity_id}")
async def void_activity(
    activity_id: uuid.UUID,
    payload: VoidActivityRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Undo an Activity entirely (ADR-D15) -- soft delete, refused once the
    day is part of an approved daily report (unlike correction)."""
    repo = PostgresProgressReadRepository(conn)
    await _authorized_activity_or_404(repo, auth_context, activity_id)

    rejection = await repo.void_activity(
        organization_id=auth_context.organization_id,
        activity_id=activity_id,
        reason=payload.reason,
        corrected_by_user_id=auth_context.user_id,
    )
    if rejection is not None:
        raise HTTPException(status_code=400, detail=rejection)
    return {"status": "success", "message": "Activity removed"}


@router.patch("/activities/{activity_id}/updates/{update_id}", response_model=ActivityDetailResponse)
async def correct_progress_update(
    activity_id: uuid.UUID,
    update_id: uuid.UUID,
    payload: CorrectProgressUpdateRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Correct a Progress Update's quantity/unit/narrative (ADR-D14) by
    appending a new row that supersedes this one -- the old row is never
    edited or deleted, so both remain visible in the activity's detail
    view. Returns the whole activity (the new update is now in its list)."""
    repo = PostgresProgressReadRepository(conn)
    await _authorized_activity_or_404(repo, auth_context, activity_id)

    changes = payload.model_dump(exclude_unset=True, exclude={"reason"})
    try:
        corrected = await repo.correct_progress_update(
            organization_id=auth_context.organization_id,
            update_id=update_id,
            changes=changes,
            reason=payload.reason,
            corrected_by_user_id=auth_context.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if corrected is None or corrected["activity_id"] != activity_id:
        raise HTTPException(status_code=404, detail="Progress update not found")

    updated_activity = await repo.get_activity(auth_context.organization_id, activity_id)
    return updated_activity


@router.delete("/activities/{activity_id}/updates/{update_id}")
async def void_progress_update(
    activity_id: uuid.UUID,
    update_id: uuid.UUID,
    payload: VoidProgressUpdateRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Undo a single Progress Update (ADR-D15) -- soft delete, refused once
    the day is part of an approved daily report."""
    repo = PostgresProgressReadRepository(conn)
    await _authorized_activity_or_404(repo, auth_context, activity_id)

    rejection = await repo.void_progress_update(
        organization_id=auth_context.organization_id,
        update_id=update_id,
        reason=payload.reason,
        corrected_by_user_id=auth_context.user_id,
    )
    if rejection is not None:
        status_code = 404 if rejection == "progress update not found" else 400
        raise HTTPException(status_code=status_code, detail=rejection)
    return {"status": "success", "message": "Progress update removed"}


@router.get("/activities/{activity_id}/corrections", response_model=ActivityCorrectionsListResponse)
async def list_activity_corrections(
    activity_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """The audit trail for one Activity (ADR-D14) -- every header
    correction, progress-update correction, and void, newest first."""
    repo = PostgresProgressReadRepository(conn)
    await _authorized_activity_or_404(repo, auth_context, activity_id)

    items = await repo.list_corrections(auth_context.organization_id, activity_id)
    return {"items": items}


@router.get("/issues", response_model=SiteIssuesListResponse)
async def list_issues(
    project_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    status: str | None = None,
    severity: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """List site issues within the caller's organization and project scope."""
    project_ids, denied = _resolve_project_ids(auth_context, project_id)
    if denied or _site_filter_denied(auth_context, project_id, site_id):
        return {"items": [], "total": 0}

    repo = PostgresProgressReadRepository(conn)
    items, total = await repo.list_issues(
        organization_id=auth_context.organization_id,
        project_ids=project_ids,
        site_id=site_id,
        status=status,
        severity=severity,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total}


@router.get("/issues/{issue_id}", response_model=SiteIssueResponse)
async def get_issue(
    issue_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    repo = PostgresProgressReadRepository(conn)
    item = await repo.get_issue(auth_context.organization_id, issue_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    if _site_filter_denied(auth_context, item["project_id"], item["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this issue")
    _project_ids, denied = _resolve_project_ids(auth_context, item["project_id"])
    if denied:
        raise HTTPException(status_code=403, detail="Not authorized for this issue")

    return item


#: The command type an issue's Idempotency-Key is kept under in ``idempotency_keys``.
_ISSUE_COMMAND = "create_site_issue"


@router.post("/issues", response_model=SiteIssueResponse, status_code=201)
async def create_issue(
    payload: CreateSiteIssueRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Create a new site issue / blocker.

    MOB-05: send an ``Idempotency-Key`` to make it safe to send twice (a retry, or the same problem saved from the
    app's form and then from the assistant's Save): 201 recorded, 200 the same key again with the issue it made,
    as work, deliveries, use, attendance and expenses already do (the shared ``idempotency_keys`` table)."""
    _project_ids, denied = _resolve_project_ids(auth_context, payload.project_id)
    if denied or _site_filter_denied(auth_context, payload.project_id, payload.site_id):
        raise HTTPException(status_code=403, detail="Not authorized for target project or site")

    repo = PostgresProgressReadRepository(conn)
    key = None
    if idempotency_key:
        from sqlalchemy import text

        from mesiri.domains.shared.execution import idempotency_uuid

        key = idempotency_uuid(auth_context.organization_id, idempotency_key)
        claimed = (
            await conn.execute(
                text(
                    "INSERT INTO idempotency_keys (key, command_type, status) VALUES (:key, :type, 'in_progress') "
                    "ON CONFLICT (key) DO NOTHING RETURNING key"
                ),
                {"key": key, "type": _ISSUE_COMMAND},
            )
        ).first()
        if claimed is None:
            row = (
                await conn.execute(
                    text("SELECT status, result FROM idempotency_keys WHERE key = :key"), {"key": key}
                )
            ).mappings().first()
            result = row["result"] if row else None
            result = json.loads(result) if isinstance(result, str) else result
            issue_id = (result or {}).get("issue_id") if row and row["status"] == "completed" else None
            earlier = (
                await repo.get_issue(auth_context.organization_id, uuid.UUID(issue_id)) if issue_id else None
            )
            if earlier is None:
                raise HTTPException(status_code=409, detail="This problem is already being saved.")
            response.status_code = 200
            return earlier
    from mesiri.domains.schedule.store import place_issue

    # BOQ-03: on the schedule activity it holds up, when its words make that clear (else on its site).
    section = await place_issue(conn, auth_context.organization_id, payload.project_id, payload.site_id,
                                payload.narrative)
    try:
        item = await repo.create_issue(
            organization_id=auth_context.organization_id,
            user_id=auth_context.user_id,
            payload={**payload.model_dump(), "work_package_id": section},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if key is not None:
        from sqlalchemy import text

        await conn.execute(
            text(
                "UPDATE idempotency_keys SET status = 'completed', result = CAST(:result AS jsonb), "
                "completed_at = now() WHERE key = :key"
            ),
            {"key": key, "result": json.dumps({"issue_id": str(item["id"])})},
        )
    return item


@router.patch("/issues/{issue_id}", response_model=SiteIssueResponse)
async def update_issue(
    issue_id: uuid.UUID,
    payload: UpdateSiteIssueRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """WEB-98: correct an open issue's kind, seriousness, words or time lost. A closed one stays as it was closed,
    and a report already sent keeps what it said."""
    repo = PostgresProgressReadRepository(conn)
    existing = await repo.get_issue(auth_context.organization_id, issue_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    _project_ids, denied = _resolve_project_ids(auth_context, existing["project_id"])
    if denied or _site_filter_denied(auth_context, existing["project_id"], existing["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this issue")
    changes = {k: v.strip() if isinstance(v, str) else v for k, v in payload.model_dump(exclude_unset=True).items()}
    if any(changes.get(k, "x") is None for k in ("issue_type", "severity")):
        raise HTTPException(status_code=422, detail="An issue has a kind and says how bad it is.")
    try:
        changed = await repo.update_issue(auth_context.organization_id, issue_id, changes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not changed:
        raise HTTPException(status_code=409, detail="This issue is closed; it cannot be changed.")
    return await repo.get_issue(auth_context.organization_id, issue_id)


@router.post("/issues/{issue_id}/acknowledge")
async def acknowledge_issue(
    issue_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Mark a site issue as ACKNOWLEDGED (OPEN -> ACKNOWLEDGED only)."""
    repo = PostgresProgressReadRepository(conn)
    existing = await repo.get_issue(auth_context.organization_id, issue_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    if _site_filter_denied(auth_context, existing["project_id"], existing["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this issue")

    success = await repo.acknowledge_issue(
        organization_id=auth_context.organization_id,
        issue_id=issue_id,
    )
    if not success:
        raise HTTPException(status_code=400, detail="Issue must be OPEN to be acknowledged")

    return {"status": "success", "message": "Site issue acknowledged"}


@router.post("/issues/{issue_id}/wont-fix")
async def wont_fix_issue(
    issue_id: uuid.UUID,
    payload: WontFixSiteIssueRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Mark a site issue as WONT_FIX (OPEN/ACKNOWLEDGED -> WONT_FIX)."""
    repo = PostgresProgressReadRepository(conn)
    existing = await repo.get_issue(auth_context.organization_id, issue_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    if _site_filter_denied(auth_context, existing["project_id"], existing["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this issue")

    success = await repo.wont_fix_issue(
        organization_id=auth_context.organization_id,
        issue_id=issue_id,
        notes=payload.resolution_notes,
    )
    if not success:
        raise HTTPException(status_code=400, detail="Issue is already resolved/won't-fix or cannot be updated")

    return {"status": "success", "message": "Site issue marked as won't fix"}


@router.post("/issues/{issue_id}/resolve")
async def resolve_issue(
    issue_id: uuid.UUID,
    payload: ResolveSiteIssueRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Mark a site issue as RESOLVED with resolution notes."""
    repo = PostgresProgressReadRepository(conn)
    existing = await repo.get_issue(auth_context.organization_id, issue_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    if _site_filter_denied(auth_context, existing["project_id"], existing["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this issue")

    success = await repo.resolve_issue(
        organization_id=auth_context.organization_id,
        issue_id=issue_id,
        notes=payload.resolution_notes,
    )
    if not success:
        raise HTTPException(status_code=400, detail="Issue is already resolved or cannot be updated")

    return {"status": "success", "message": "Site issue resolved"}


@router.get("/gallery")
async def list_gallery(
    project_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    attachment_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
    object_storage: ObjectStoragePort = Depends(get_object_storage),
):
    """List site media gallery attachments within organization & scope.
    Each item carries `url`, a short-lived link to the photo (WEB-24), or
    null when storage can't give one."""
    project_ids, denied = _resolve_project_ids(auth_context, project_id)
    if denied or _site_filter_denied(auth_context, project_id, site_id):
        return {"items": [], "total": 0}

    repo = PostgresProgressReadRepository(conn)
    items, total = await repo.list_gallery(
        organization_id=auth_context.organization_id,
        project_ids=project_ids,
        site_id=site_id,
        attachment_type=attachment_type,
        limit=limit,
        offset=offset,
    )
    for item in items:
        item["url"] = await signed_media_url(object_storage, item.get("media_object_key"))
    return {"items": items, "total": total}


@router.get("/settings", response_model=OperationsSettingsResponse)
async def get_operations_settings(
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Return site operations settings for the caller's organization."""
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )

    repo = PostgresOrganizationSettingsRepository(conn)
    try:
        stored = await repo.get(auth_context.organization_id, "progress_settings")
        if stored:
            return OperationsSettingsResponse(**stored)
    except Exception:
        pass
    return OperationsSettingsResponse()


@router.patch("/settings", response_model=OperationsSettingsResponse)
async def update_operations_settings(
    body: UpdateOperationsSettingsRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Patch site operations settings for the caller's organization."""
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )

    repo = PostgresOrganizationSettingsRepository(conn)
    stored = None
    try:
        stored = await repo.get(auth_context.organization_id, "progress_settings")
    except Exception:
        pass

    current_dict = stored if isinstance(stored, dict) else OperationsSettingsResponse().model_dump()
    patch_data = body.model_dump(exclude_unset=True)
    current_dict.update(patch_data)

    await repo.set(auth_context.organization_id, "progress_settings", current_dict)
    return OperationsSettingsResponse(**current_dict)



