"""REST API for quality (QC-01): checks before key work, and concrete cube tests. Part of the `tasks` module: what is
found wrong becomes a snag, which is a task of a kind (``POST /tasks`` with ``kind: "snag"``).

  GET    /quality/options                    a project's sites and places, the ready checklists, may this person write
  GET    /quality/checks                     checks, newest first
  POST   /quality/checks                     start one from a ready checklist or with one's own points
  GET    /quality/checks/{id}                one check with its points (photos as links)
  POST   /quality/checks/{id}/points         add a point
  POST   /quality/checks/{id}/points/{n}     answer a point: ok, not_ok or na, with a note and a photo
  POST   /quality/checks/{id}/pass           pass it (every point OK or not applicable); it is locked then
  DELETE /quality/checks/{id}                take off one started by mistake (never a passed one)
  GET    /quality/cubes                      cube tests, newest cast first, each with where it stands
  POST   /quality/cubes                      cubes taken: what was poured, the grade, the day
  POST   /quality/cubes/{id}/result          the strength at 7 or 28 days, with the lab report; empty takes it off
  DELETE /quality/cubes/{id}                 take off a set with no result yet

Seen by everyone on the project (a person limited to some sites: those sites, and what they started). Written by who
gives tasks (owner, admin, project manager, site engineer). Plan: docs/plans/quality-plan.md.
"""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.authorization.context import AuthorizationContext
from mesiri.domains.projects.router import get_auth_context
from mesiri.domains.quality import logic, store
from mesiri.domains.shared.media import signed_media_url
from mesiri.domains.shared.modules import require_module
from mesiri.domains.shared.once import once
from mesiri.domains.tasks import logic as task_logic
from mesiri.domains.tasks import store as task_store
from mesiri.domains.tasks.router import FileIn, _clean, _project_in_scope, _site_in_scope, _today
from mesiri.infrastructure.objectstorage.dependency import get_object_storage
from mesiri.infrastructure.postgres.dependency import get_db_conn
from mesiri_contracts.common.storage import ObjectStoragePort

router = APIRouter(prefix="/quality", tags=["quality"], dependencies=[Depends(require_module("tasks"))])

Checklist = Literal["slab", "column", "footing", "masonry", "plaster", "waterproofing", "tiling", "services",
                    "handover", "own"]


class CheckIn(BaseModel):
    project_id: uuid.UUID
    checklist: Checklist
    title: str | None = Field(default=None, max_length=120, description="What is checked; the checklist's name when empty")
    site_id: uuid.UUID | None = None
    place_id: uuid.UUID | None = None
    points: list[str] = Field(default_factory=list, max_length=30, description="The person's own points, added to the list")

    _strip = field_validator("title")(_clean)


class PointIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)


class AnswerIn(BaseModel):
    answer: Literal["ok", "not_ok", "na"] | None = Field(description="null takes the answer off")
    note: str | None = Field(default=None, max_length=500)
    file: FileIn | None = None

    _strip = field_validator("note")(_clean)


class CubeIn(BaseModel):
    project_id: uuid.UUID
    title: str = Field(min_length=1, max_length=120, description="What was poured: 'First floor slab'")
    grade: int = Field(ge=5, le=100, description="25 for M25")
    cast_on: datetime.date
    site_id: uuid.UUID | None = None
    place_id: uuid.UUID | None = None


class ResultIn(BaseModel):
    age: Literal[7, 28]
    strength: Decimal | None = Field(default=None, gt=0, le=200, max_digits=6, decimal_places=2,
                                     description="The lab's average, N/mm2; null takes the result off")
    file: FileIn | None = None


# -- access ------------------------------------------------------------------------------------------------------------

def _visible(auth: AuthorizationContext, row: dict[str, Any]) -> bool:
    return _project_in_scope(auth, row["project_id"]) and (
        _site_in_scope(auth, row["project_id"], row["site_id"]) or str(row["created_by"]) == str(auth.user_id))


def _may_write(auth: AuthorizationContext) -> None:
    if not task_logic.may_create(auth.role):
        raise HTTPException(status_code=403, detail="Only an owner, admin, project manager or site engineer does this")


def _may_delete(auth: AuthorizationContext, row: dict[str, Any]) -> bool:
    return task_logic.may_edit(auth.role, auth.user_id, row)


async def _where(conn: AsyncConnection, auth: AuthorizationContext, body: CheckIn | CubeIn) -> dict[str, Any]:
    """The project, site and place, checked. No site said: the place's own, else the only one this person sees."""
    org = auth.organization_id
    if not _project_in_scope(auth, body.project_id) or await task_store.project(conn, org, body.project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    v = {"site_id": body.site_id, "place_id": body.place_id}
    errors = await task_store.link_errors(conn, org, body.project_id, v)
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    if v["place_id"] is not None:
        at = next((p["site_id"] for p in await task_store.places(conn, org, body.project_id)
                   if p["id"] == v["place_id"]), None)
        if at is not None and v["site_id"] is not None and at != v["site_id"]:
            raise HTTPException(status_code=422, detail="That place is on another site")
        v["site_id"] = v["site_id"] or at
    if v["site_id"] is None:
        mine = [s["id"] for s in await task_store.sites(conn, org, body.project_id)
                if _site_in_scope(auth, body.project_id, s["id"])]
        if len(mine) == 1:
            v["site_id"] = mine[0]
        elif not auth.site_scope_for_project(body.project_id).grants_all_sites:
            raise HTTPException(status_code=422, detail="Pick the site")
    if v["site_id"] is not None and not _site_in_scope(auth, body.project_id, v["site_id"]):
        raise HTTPException(status_code=403, detail="Not authorized for this site")
    return v


async def _check(conn: AsyncConnection, auth: AuthorizationContext, check_id: uuid.UUID, *, write: bool = False) -> dict:
    row = await store.check(conn, auth.organization_id, check_id, lock=write)
    if row is None or not _visible(auth, row):
        raise HTTPException(status_code=404, detail="Check not found")
    if write:
        _may_write(auth)
        if row["passed_at"] is not None:
            raise HTTPException(status_code=409, detail=f"{logic.ref(row['number'])} is passed and locked. Start a new check.")
    return row


async def _cube(conn: AsyncConnection, auth: AuthorizationContext, cube_id: uuid.UUID) -> dict:
    row = await store.cube(conn, auth.organization_id, cube_id)
    if row is None or not _visible(auth, row):
        raise HTTPException(status_code=404, detail="Cube test not found")
    return row


async def _keep(object_storage: ObjectStoragePort, auth: AuthorizationContext, row_id: uuid.UUID, file: FileIn | None,
                what: str) -> str | None:
    """A photo or PDF from the web, under the company's own prefix (the expense-bill rule: 700 KB, real bytes)."""
    if file is None:
        return None
    from mesiri.domains.expenses.bill_file import decode_bill

    try:
        data, extension, content_type = decode_bill(file.data_base64, file.content_type, what=what)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    key = f"org/{auth.organization_id}/quality/{row_id}/{uuid.uuid4().hex}.{extension}"
    await object_storage.put_object(key, data, content_type=content_type)
    return key


# -- shape -------------------------------------------------------------------------------------------------------------

_CHECK_OUT = ("id", "project_id", "project_name", "site_id", "site_name", "place_id", "place_name", "checklist", "title",
              "passed_at", "passed_by_name", "created_by", "created_by_name", "created_at", "updated_at", "snags_open")
_CUBE_OUT = ("id", "project_id", "project_name", "site_id", "site_name", "place_id", "place_name", "title", "grade",
             "cast_on", "created_by_name", "created_at")


def _check_out(auth: AuthorizationContext, row: dict[str, Any]) -> dict[str, Any]:
    return {**{k: row[k] for k in _CHECK_OUT}, "ref": logic.ref(row["number"]), **logic.counts(row["points"]),
            "state": logic.state(row["points"], row["passed_at"] is not None),
            "may": {"write": task_logic.may_create(auth.role) and row["passed_at"] is None,
                    "delete": row["passed_at"] is None and _may_delete(auth, row)}}


async def _check_full(auth: AuthorizationContext, row: dict[str, Any], object_storage: ObjectStoragePort) -> dict[str, Any]:
    items = []
    for n, p in enumerate(row["points"]):
        key = p.get("photo_key")
        items.append({"n": n, "text": p["text"], "answer": p["answer"], "note": p.get("note"), "by": p.get("by_name"),
                      "at": p.get("at"), "was_not_ok": bool(p.get("was_not_ok")),
                      "photo_url": await signed_media_url(object_storage, key),
                      "photo_is_pdf": bool(key and key.endswith(".pdf"))})
    return {**_check_out(auth, row), "items": items, "why_not_pass": logic.why_not_pass(row["points"])}


def _num(value: Decimal | None) -> str | None:
    return None if value is None else f"{value.normalize():f}"


async def _cube_out(auth: AuthorizationContext, row: dict[str, Any], today: datetime.date,
                    object_storage: ObjectStoragePort) -> dict[str, Any]:
    out = {**{k: row[k] for k in _CUBE_OUT}, "strength_7": _num(row["strength_7"]), "strength_28": _num(row["strength_28"]),
           **logic.cube_state(row["grade"], row["cast_on"], row["strength_7"], row["strength_28"], today)}
    for age in logic.AGES:
        out[f"report_{age}_url"] = await signed_media_url(object_storage, row[f"report_{age}_key"])
    out["may"] = {"write": task_logic.may_create(auth.role),
                  "delete": row["strength_7"] is None and row["strength_28"] is None and _may_delete(auth, row)}
    return out


def _scope(auth: AuthorizationContext, project_id: uuid.UUID | None) -> set[uuid.UUID] | None:
    if project_id is not None and not _project_in_scope(auth, project_id):
        raise HTTPException(status_code=403, detail="Not authorized for this project")
    return None if auth.project_scope.grants_all_org_projects else set(auth.project_scope.project_ids)


# -- routes ------------------------------------------------------------------------------------------------------------

@router.get("/options")
async def options(project_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                  conn: AsyncConnection = Depends(get_db_conn)):
    """What a check or a cube test on this project can name, and the ready checklists with their points."""
    org = auth.organization_id
    if not _project_in_scope(auth, project_id) or await task_store.project(conn, org, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return {"sites": [s for s in await task_store.sites(conn, org, project_id) if _site_in_scope(auth, project_id, s["id"])],
            "places": await task_store.places(conn, org, project_id),
            "checklists": [{"key": k, "title": t, "points": list(p)} for k, (t, p) in logic.CHECKLISTS.items()],
            "may_write": task_logic.may_create(auth.role)}


@router.get("/checks")
async def list_checks(project_id: uuid.UUID | None = None, site_id: uuid.UUID | None = None,
                      auth: AuthorizationContext = Depends(get_auth_context), conn: AsyncConnection = Depends(get_db_conn)):
    """Checks, newest first, each with how many points are OK, not OK and left."""
    rows = await store.checks(conn, auth.organization_id, project_ids=_scope(auth, project_id), project_id=project_id,
                              site_id=site_id)
    return {"items": [_check_out(auth, r) for r in rows if _visible(auth, r)]}


@router.post("/checks", status_code=201)
@once("start_quality_check")
async def start_check(body: CheckIn, auth: AuthorizationContext = Depends(get_auth_context),
                      conn: AsyncConnection = Depends(get_db_conn),
                      object_storage: ObjectStoragePort = Depends(get_object_storage)):
    """Start a check: a ready checklist's points and the person's own. Each answer is then saved as it is given."""
    _may_write(auth)
    at = await _where(conn, auth, body)
    extra = [p for p in (_clean(p) for p in body.points) if p]
    if any(len(p) > 200 for p in extra):
        raise HTTPException(status_code=422, detail="A point is 200 letters at most")
    if body.checklist == logic.OWN and not (extra and body.title):
        raise HTTPException(status_code=422, detail="Name the check and write at least one point")
    title = body.title or logic.CHECKLISTS[body.checklist][0]
    check_id = await store.add_check(conn, auth.organization_id, body.project_id, **at, checklist=body.checklist,
                                     title=title, points=logic.new_points(body.checklist, extra), user_id=auth.user_id)
    return await _check_full(auth, await _check(conn, auth, check_id), object_storage)


@router.get("/checks/{check_id}")
async def get_check(check_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                    conn: AsyncConnection = Depends(get_db_conn),
                    object_storage: ObjectStoragePort = Depends(get_object_storage)):
    return await _check_full(auth, await _check(conn, auth, check_id), object_storage)


@router.post("/checks/{check_id}/points", status_code=201)
async def add_point(check_id: uuid.UUID, body: PointIn, auth: AuthorizationContext = Depends(get_auth_context),
                    conn: AsyncConnection = Depends(get_db_conn),
                    object_storage: ObjectStoragePort = Depends(get_object_storage)):
    row = await _check(conn, auth, check_id, write=True)
    words = _clean(body.text)
    if not words:
        raise HTTPException(status_code=422, detail="Write the point")
    if len(row["points"]) >= logic.MAX_POINTS:
        raise HTTPException(status_code=422, detail=f"A check holds {logic.MAX_POINTS} points at most")
    await store.set_points(conn, check_id, [*row["points"], {"text": words, "answer": None}])
    return await _check_full(auth, await _check(conn, auth, check_id), object_storage)


@router.post("/checks/{check_id}/points/{n}")
async def answer_point(check_id: uuid.UUID, n: int, body: AnswerIn, auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn),
                       object_storage: ObjectStoragePort = Depends(get_object_storage)):
    """Answer a point, or answer it again once it is put right. The note and photo stay unless new ones are sent."""
    row = await _check(conn, auth, check_id, write=True)
    points = row["points"]
    if not 0 <= n < len(points):
        raise HTTPException(status_code=404, detail="That point is not on this check")
    key = await _keep(object_storage, auth, check_id, body.file, "photo")
    me = await task_store.person_name(conn, auth.user_id)
    old = points[n]
    points[n] = {**old, "answer": body.answer, "by": str(auth.user_id), "by_name": me,
                 "at": datetime.datetime.now(datetime.UTC).isoformat(),
                 "was_not_ok": bool(old.get("was_not_ok")) or logic.NOT_OK in (old["answer"], body.answer)}
    if "note" in body.model_fields_set:
        points[n]["note"] = body.note
    if key:
        points[n]["photo_key"] = key
    await store.set_points(conn, check_id, points)
    return await _check_full(auth, await _check(conn, auth, check_id), object_storage)


@router.post("/checks/{check_id}/pass")
async def pass_check(check_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                     conn: AsyncConnection = Depends(get_db_conn),
                     object_storage: ObjectStoragePort = Depends(get_object_storage)):
    """Pass it, by name: the work can go on. Refused while a point is open or not OK; locked afterwards."""
    row = await _check(conn, auth, check_id, write=True)
    why = logic.why_not_pass(row["points"])
    if why:
        raise HTTPException(status_code=409, detail=why)
    await store.set_passed(conn, check_id, auth.user_id)
    return await _check_full(auth, await _check(conn, auth, check_id), object_storage)


@router.delete("/checks/{check_id}")
async def delete_check(check_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn)):
    row = await _check(conn, auth, check_id, write=True)
    if not _may_delete(auth, row):
        raise HTTPException(status_code=403, detail="Only the person who started it or a manager takes it off")
    await store.delete(conn, "quality_checks", check_id)
    return {"ok": True}


@router.get("/cubes")
async def list_cubes(project_id: uuid.UUID | None = None, site_id: uuid.UUID | None = None,
                     auth: AuthorizationContext = Depends(get_auth_context), conn: AsyncConnection = Depends(get_db_conn),
                     object_storage: ObjectStoragePort = Depends(get_object_storage)):
    """Cube tests, newest cast first: the state (waiting, due, early_low, passed, low) and which test is next, when."""
    rows = await store.cubes(conn, auth.organization_id, project_ids=_scope(auth, project_id), project_id=project_id,
                             site_id=site_id)
    today = await _today(conn, auth)
    return {"items": [await _cube_out(auth, r, today, object_storage) for r in rows if _visible(auth, r)], "today": today}


@router.post("/cubes", status_code=201)
@once("add_cube_test")
async def add_cube(body: CubeIn, auth: AuthorizationContext = Depends(get_auth_context),
                   conn: AsyncConnection = Depends(get_db_conn),
                   object_storage: ObjectStoragePort = Depends(get_object_storage)):
    _may_write(auth)
    at = await _where(conn, auth, body)
    title = _clean(body.title)
    today = await _today(conn, auth)
    if not title:
        raise HTTPException(status_code=422, detail="Say what was poured")
    if body.cast_on > today:
        raise HTTPException(status_code=422, detail="The day it was cast cannot be in the future")
    cube_id = await store.add_cube(conn, auth.organization_id, body.project_id,
                                   {**at, "title": title, "grade": body.grade, "cast_on": body.cast_on}, auth.user_id)
    return await _cube_out(auth, await _cube(conn, auth, cube_id), today, object_storage)


@router.post("/cubes/{cube_id}/result")
async def cube_result(cube_id: uuid.UUID, body: ResultIn, auth: AuthorizationContext = Depends(get_auth_context),
                      conn: AsyncConnection = Depends(get_db_conn),
                      object_storage: ObjectStoragePort = Depends(get_object_storage)):
    row = await _cube(conn, auth, cube_id)
    _may_write(auth)
    today = await _today(conn, auth)
    if body.strength is not None and today < row["cast_on"] + datetime.timedelta(days=body.age):
        raise HTTPException(status_code=422, detail=f"These cubes are not {body.age} days old yet")
    if body.strength is None and body.file is not None:
        raise HTTPException(status_code=422, detail="Add the strength from the report")
    key = await _keep(object_storage, auth, cube_id, body.file, "report")
    await store.set_result(conn, cube_id, body.age, body.strength, key, auth.user_id)
    return await _cube_out(auth, await _cube(conn, auth, cube_id), today, object_storage)


@router.delete("/cubes/{cube_id}")
async def delete_cube(cube_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                      conn: AsyncConnection = Depends(get_db_conn)):
    row = await _cube(conn, auth, cube_id)
    if not _may_delete(auth, row):
        raise HTTPException(status_code=403, detail="Only the person who added it or a manager takes it off")
    if row["strength_7"] is not None or row["strength_28"] is not None:
        raise HTTPException(status_code=409, detail="It has a result: correct the result instead")
    await store.delete(conn, "cube_tests", cube_id)
    return {"ok": True}
