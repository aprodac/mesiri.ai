"""REST API for on-duty location (MOB-26): where the site engineers are while they say they are at work. Part of the
`labour` module, and off until a company admin turns it on. Plan: docs/plans/on-duty-plan.md.

  GET    /duty/settings               on or off, and the time to check in by
  PUT    /duty/settings               change them (company admin)
  GET    /duty/sites                  sites with their place on the map (admin, project manager)
  PUT    /duty/sites/{site_id}        set a site's place and how far around it counts (admin, project manager)
  DELETE /duty/sites/{site_id}        take it off
  GET    /duty/me                     what the app needs, and this person's own day, as the office sees it
  POST   /duty/in                     check in: agrees to the notice, a position, a photo
  POST   /duty/marks                  what the phone saw while on duty, and updates sent; kept with no signal, sent later
  POST   /duty/shifts/{id}/reason     why one was away (a person's own shift)
  POST   /duty/shifts/{id}/out        check out: nothing is noted after it
  GET    /duty/day                    everyone's day (admin, project manager: their own projects)
  GET    /duty/people/{user_id}       one person's day, stretch by stretch

Never followed: anyone who has not checked in. A position is compared with the site's circle and dropped; only the
distance is saved. Nothing here changes attendance, wages or pay.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.authorization.context import AuthorizationContext
from mesiri.domains.organizations import settings as org_settings
from mesiri.domains.presence import logic, store
from mesiri.domains.projects.router import get_auth_context
from mesiri.domains.shared.media import signed_media_url
from mesiri.domains.shared.modules import require_module
from mesiri.domains.tasks.router import FileIn, _project_in_scope, _site_in_scope
from mesiri.infrastructure.objectstorage.dependency import get_object_storage
from mesiri.infrastructure.postgres.dependency import get_db_conn
from mesiri.infrastructure.postgres.repositories.organization_settings import (
    PostgresOrganizationSettingsRepository,
)
from mesiri_contracts.common.storage import ObjectStoragePort

router = APIRouter(prefix="/duty", tags=["on duty"], dependencies=[Depends(require_module("labour"))])

TRACKED_ROLE = "SITE_ENGINEER"
OFFICE_ROLES = frozenset({"ADMIN", "OWNER", "PROJECT_MANAGER"})
#: A phone may hold what it saw this long before it finds signal.
KEPT_FOR = datetime.timedelta(days=3)
CLOCK_SLACK = datetime.timedelta(minutes=5)


class Fix(BaseModel):
    """A position as the phone read it. Used to work out a distance, never saved."""
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0)
    mocked: bool = False


class SettingsIn(BaseModel):
    enabled: bool
    start_by: str = Field(default="09:30", max_length=8)


class PinIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=200, ge=50, le=2000)


class CheckIn(BaseModel):
    id: uuid.UUID = Field(description="Made by the phone: the same check-in sent twice is saved once")
    site_id: uuid.UUID
    at: AwareDatetime
    fix: Fix | None = None
    photo: FileIn | None = None
    notice_version: int = Field(description="The wording of the notice the person agreed to")


class CheckOut(BaseModel):
    at: AwareDatetime
    fix: Fix | None = None


class MarkIn(BaseModel):
    id: uuid.UUID
    kind: Literal["seen", "sent"]
    at: AwareDatetime
    shift_id: uuid.UUID | None = Field(default=None, description="Empty for an update sent while not checked in")
    site_id: uuid.UUID | None = None
    fix: Fix | None = None
    what: str | None = Field(default=None, max_length=120)


class MarksIn(BaseModel):
    marks: list[MarkIn] = Field(max_length=200)


class ReasonIn(BaseModel):
    from_: AwareDatetime = Field(alias="from", description="When that stretch began, as /duty/me gives it")
    reason: str = Field(min_length=2, max_length=200)


# -- access ------------------------------------------------------------------------------------------------------------

def _role(auth: AuthorizationContext) -> str:
    return (auth.role or "").upper()


def _office(auth: AuthorizationContext) -> None:
    if _role(auth) not in OFFICE_ROLES:
        raise HTTPException(status_code=403, detail="Only an admin or project manager sees this")


async def _settings(conn: AsyncConnection, org: uuid.UUID) -> dict[str, Any]:
    stored = await PostgresOrganizationSettingsRepository(conn).get(org, org_settings.ON_DUTY)
    return {**org_settings.ON_DUTY_DEFAULT, **(stored if isinstance(stored, dict) else {})}


async def _tracked(conn: AsyncConnection, auth: AuthorizationContext) -> None:
    if _role(auth) != TRACKED_ROLE:
        raise HTTPException(status_code=403, detail="Checking in is for site engineers")
    if not (await _settings(conn, auth.organization_id))["enabled"]:
        raise HTTPException(status_code=403, detail="Your company has not turned on check-in")


async def _site(conn: AsyncConnection, auth: AuthorizationContext, site_id: uuid.UUID) -> dict[str, Any]:
    row = next((s for s in await store.sites(conn, auth.organization_id) if s["site_id"] == site_id), None)
    if row is None or not _project_in_scope(auth, row["project_id"]) or not _site_in_scope(auth, row["project_id"], site_id):
        raise HTTPException(status_code=404, detail="Site not found")
    return row


async def _my_pins(conn: AsyncConnection, auth: AuthorizationContext) -> list[logic.Pin]:
    return [pin for project_id, pin in await store.pins(conn, auth.organization_id)
            if _project_in_scope(auth, project_id) and _site_in_scope(auth, project_id, pin.site_id)]


async def _own_shift(conn: AsyncConnection, auth: AuthorizationContext, shift_id: uuid.UUID) -> dict[str, Any] | None:
    row = await store.shift(conn, shift_id, lock=True)
    if row is not None and (row["organization_id"] != auth.organization_id or row["user_id"] != auth.user_id):
        raise HTTPException(status_code=404, detail="Check-in not found")
    return row


def _now() -> datetime.datetime:
    return datetime.datetime.now(tz=datetime.UTC)


def _fresh(at: datetime.datetime, now: datetime.datetime) -> datetime.datetime:
    if at > now + CLOCK_SLACK or at < now - KEPT_FOR:
        raise HTTPException(status_code=422, detail="The phone's date or time is wrong. Set it to automatic and try again.")
    return min(at, now)


def _where(fix: Fix | None, pins: list[logic.Pin], site_id: uuid.UUID) -> logic.Where:
    return logic.place(fix.lat, fix.lon, fix.accuracy_m, pins, site_id) if fix else logic.Where("unknown")


async def _keep_photo(object_storage: ObjectStoragePort, auth: AuthorizationContext, shift_id: uuid.UUID,
                      photo: FileIn | None) -> str | None:
    if photo is None:
        return None
    from mesiri.domains.expenses.bill_file import decode_bill

    try:
        data, extension, content_type = decode_bill(photo.data_base64, photo.content_type, what="photo")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=422, detail="Take a photo")
    key = f"org/{auth.organization_id}/duty/{shift_id}.{extension}"
    await object_storage.put_object(key, data, content_type=content_type)
    return key


# -- shape -------------------------------------------------------------------------------------------------------------

def _start_by(day: datetime.date, start_by: str, zone: str) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time.fromisoformat(start_by), tzinfo=ZoneInfo(zone))


def _person_day(shifts: list[dict[str, Any]], marks: list[dict[str, Any]], *, now: datetime.datetime, start_by: datetime.datetime) -> dict[str, Any]:
    """One person's day: each check-in with its figures, and the day's together."""
    out = []
    for i, shift in enumerate(shifts):
        mine = [m for m in marks if m["shift_id"] == shift["id"]]
        figures = logic.summary(shift, mine, now, start_by=start_by if i == 0 else None, pinned=shift["pinned"])
        names = {m["at_site_id"]: m["at_site_name"] for m in mine}
        for s in figures["spells"]:
            s["at_site_name"] = names.get(s.pop("at_site_id"))
        out.append({"id": shift["id"], "site_id": shift["site_id"], "site_name": shift["site_name"],
                    "project_id": shift["project_id"], "project_name": shift["project_name"], **figures,
                    "updates": [{"at": m["at"], "what": m["what"], "state": m["state"], "distance_m": m["distance_m"],
                                 "late": m["received_at"] - m["at"] > logic.SENT_LATE} for m in mine if m["kind"] == "sent"]})
    off = [{"at": m["at"], "what": m["what"]} for m in marks if m["shift_id"] is None and m["kind"] == "sent"]
    flags = [f for s in out for f in s["flags"]]
    if off:
        flags.append({"code": "sent_off_duty", "text": f"{len(off)} update{'s' if len(off) > 1 else ''} sent while not checked in"})
    if not shifts and now > start_by:
        flags.insert(0, {"code": "not_in", "text": "Has not checked in"})
    return {"shifts": out, "sent_off_duty": off, "flags": flags, "on_duty": any(s["on_duty"] for s in out),
            "now": next((s["now"] for s in out if s["on_duty"]), None),
            **{k: sum(s[k] for s in out) for k in ("minutes", "site_minutes", "away_minutes", "unknown_minutes")}}


async def people_day(conn: AsyncConnection, org: uuid.UUID, day: datetime.date, now: datetime.datetime,
                     start_by: str) -> list[dict[str, Any]]:
    """Every site engineer's day, unsorted and unfiltered; the callers keep to what their reader may see."""
    by = _start_by(day, start_by, await store.zone(conn, org))
    shifts, marks = await store.day_shifts(conn, org, day), await store.day_marks(conn, org, day)
    people = await store.engineers(conn, org)
    return [{"user_id": p["id"], "name": p["name"], "project_ids": p["project_ids"],
             **_person_day([s for s in shifts if s["user_id"] == p["id"]], [m for m in marks if m["user_id"] == p["id"]],
                           now=now, start_by=by)} for p in people]


def _seen_by(auth: AuthorizationContext, person: dict[str, Any], shifts: list[dict[str, Any]]) -> bool:
    """A project manager sees the people of their own projects, and no check-in at a site they can't open."""
    if auth.project_scope.grants_all_org_projects:
        return True
    if not any(_project_in_scope(auth, p) for p in person["project_ids"]):
        return False
    return all(_project_in_scope(auth, s["project_id"]) and _site_in_scope(auth, s["project_id"], s["site_id"]) for s in shifts)


# -- settings and sites ------------------------------------------------------------------------------------------------

@router.get("/settings")
async def get_settings(auth: AuthorizationContext = Depends(get_auth_context), conn: AsyncConnection = Depends(get_db_conn)):
    return {**await _settings(conn, auth.organization_id), "may_change": _role(auth) in {"ADMIN", "OWNER"}}


@router.put("/settings")
async def put_settings(body: SettingsIn, auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn)):
    if _role(auth) not in {"ADMIN", "OWNER"}:
        raise HTTPException(status_code=403, detail="Only a company admin turns this on or off")
    try:
        value = org_settings.on_duty_setting(body.enabled, body.start_by)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await PostgresOrganizationSettingsRepository(conn).set(auth.organization_id, org_settings.ON_DUTY, value, updated_by=auth.user_id)
    return {**value, "may_change": True}


@router.get("/sites")
async def list_sites(auth: AuthorizationContext = Depends(get_auth_context), conn: AsyncConnection = Depends(get_db_conn)):
    _office(auth)
    return {"items": [s for s in await store.sites(conn, auth.organization_id)
                      if _project_in_scope(auth, s["project_id"]) and _site_in_scope(auth, s["project_id"], s["site_id"])]}


@router.put("/sites/{site_id}")
async def put_site(site_id: uuid.UUID, body: PinIn, auth: AuthorizationContext = Depends(get_auth_context),
                   conn: AsyncConnection = Depends(get_db_conn)):
    _office(auth)
    await _site(conn, auth, site_id)
    await store.set_pin(conn, auth.organization_id, site_id, body.lat, body.lon, body.radius_m, auth.user_id)
    return await _site(conn, auth, site_id)


@router.delete("/sites/{site_id}", status_code=204)
async def delete_site(site_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                      conn: AsyncConnection = Depends(get_db_conn)):
    _office(auth)
    await _site(conn, auth, site_id)
    await store.drop_pin(conn, auth.organization_id, site_id)


# -- the person on site ------------------------------------------------------------------------------------------------

@router.get("/me")
async def my_day(auth: AuthorizationContext = Depends(get_auth_context), conn: AsyncConnection = Depends(get_db_conn)):
    settings, now = await _settings(conn, auth.organization_id), _now()
    on = settings["enabled"] and _role(auth) == TRACKED_ROLE
    base = {"enabled": on, "start_by": settings["start_by"], "notice_version": logic.NOTICE_VERSION, "agreed": False,
            "open_shift": None, "day": None}
    if not on:
        return base
    zone = await store.zone(conn, auth.organization_id)
    today = now.astimezone(ZoneInfo(zone)).date()
    opened = await store.open_shift(conn, auth.user_id)
    running = opened is not None and logic.ends_at(opened, now)[1]
    # A night shift still running belongs to the day it began.
    day = opened["day"] if running else today
    return {**base, "agreed": await store.agreed(conn, auth.user_id, logic.NOTICE_VERSION),
            "open_shift": {k: opened[k] for k in ("id", "site_id", "project_id", "started_at")} if running else None,
            "day": _person_day(await store.day_shifts(conn, auth.organization_id, day, auth.user_id),
                               await store.day_marks(conn, auth.organization_id, day, auth.user_id),
                               now=now, start_by=_start_by(day, settings["start_by"], zone))}


@router.post("/in", status_code=201)
async def check_in(body: CheckIn, auth: AuthorizationContext = Depends(get_auth_context),
                   conn: AsyncConnection = Depends(get_db_conn), object_storage: ObjectStoragePort = Depends(get_object_storage)):
    await _tracked(conn, auth)
    if body.notice_version != logic.NOTICE_VERSION:
        raise HTTPException(status_code=422, detail="The notice has changed. Update the app and read it again.")
    if await _own_shift(conn, auth, body.id) is not None:
        return {"id": body.id, "status": "already_in"}
    site, now = await _site(conn, auth, body.site_id), _now()
    at = _fresh(body.at, now)
    pins = await _my_pins(conn, auth)
    where = _where(body.fix, pins, body.site_id)
    day = at.astimezone(ZoneInfo(await store.zone(conn, auth.organization_id))).date()
    await store.agree(conn, auth.organization_id, auth.user_id, body.notice_version)
    await store.end_open(conn, auth.user_id, at)
    await store.start(conn, auth.organization_id, auth.user_id, body.id, site["project_id"], body.site_id, at, day,
                      await _keep_photo(object_storage, auth, body.id, body.photo))
    await store.mark(conn, auth.organization_id, auth.user_id, mark_id=uuid.uuid5(body.id, "in"), shift_id=body.id,
                     project_id=site["project_id"], day=day, kind="in", at=at, where=where,
                     accuracy_m=body.fix.accuracy_m if body.fix else None, mocked=bool(body.fix and body.fix.mocked))
    return {"id": body.id, "status": "in", "state": where.state, "distance_m": where.distance_m}


@router.post("/marks")
async def add_marks(body: MarksIn, auth: AuthorizationContext = Depends(get_auth_context),
                    conn: AsyncConnection = Depends(get_db_conn)):
    """``saved`` and ``dropped`` are done with; ``wait`` belong to a check-in that has not arrived yet: send them again."""
    await _tracked(conn, auth)
    now, zone = _now(), ZoneInfo(await store.zone(conn, auth.organization_id))
    pins = await _my_pins(conn, auth)
    shifts: dict[uuid.UUID, dict[str, Any] | None] = {}
    out: dict[str, list[uuid.UUID]] = {"saved": [], "dropped": [], "wait": []}
    for m in body.marks:
        at = min(m.at, now)
        if m.at > now + CLOCK_SLACK or m.at < now - KEPT_FOR:
            out["dropped"].append(m.id)
            continue
        if m.shift_id is None:
            # Not on duty: what was sent and when, never where from.
            if m.kind != "sent" or m.site_id is None:
                out["dropped"].append(m.id)
                continue
            site = await _site(conn, auth, m.site_id)
            await store.mark(conn, auth.organization_id, auth.user_id, mark_id=m.id, shift_id=None, project_id=site["project_id"],
                             day=at.astimezone(zone).date(), kind="sent", at=at, where=logic.Where("unknown"), what=m.what)
            out["saved"].append(m.id)
            continue
        if m.shift_id not in shifts:
            shifts[m.shift_id] = await _own_shift(conn, auth, m.shift_id)
        shift = shifts[m.shift_id]
        if shift is None:
            out["wait"].append(m.id)
            continue
        if not shift["started_at"] <= at <= logic.ends_at(shift, now)[0]:
            out["dropped"].append(m.id)  # before check-in or after check-out: not ours to know
            continue
        await store.mark(conn, auth.organization_id, auth.user_id, mark_id=m.id, shift_id=shift["id"], project_id=shift["project_id"],
                         day=shift["day"], kind=m.kind, at=at, where=_where(m.fix, pins, shift["site_id"]),
                         accuracy_m=m.fix.accuracy_m if m.fix else None, mocked=bool(m.fix and m.fix.mocked), what=m.what)
        out["saved"].append(m.id)
    return out


@router.post("/shifts/{shift_id}/reason", status_code=201)
async def add_reason(shift_id: uuid.UUID, body: ReasonIn, auth: AuthorizationContext = Depends(get_auth_context),
                     conn: AsyncConnection = Depends(get_db_conn)):
    shift = await _own_shift(conn, auth, shift_id)
    if shift is None:
        raise HTTPException(status_code=404, detail="Check-in not found")
    if not shift["started_at"] <= body.from_ <= logic.ends_at(shift, _now())[0]:
        raise HTTPException(status_code=422, detail="That is not part of this check-in")
    await store.mark(conn, auth.organization_id, auth.user_id, mark_id=uuid.uuid4(), shift_id=shift_id, project_id=shift["project_id"],
                     day=shift["day"], kind="reason", at=body.from_, where=logic.Where("unknown"), what=body.reason.strip())
    return {"status": "saved"}


@router.post("/shifts/{shift_id}/out")
async def check_out(shift_id: uuid.UUID, body: CheckOut, auth: AuthorizationContext = Depends(get_auth_context),
                    conn: AsyncConnection = Depends(get_db_conn)):
    shift = await _own_shift(conn, auth, shift_id)
    if shift is None:
        # The check-in is still on the phone: 409 makes it try again after that one.
        raise HTTPException(status_code=409, detail="The check-in has not arrived yet")
    if shift["ended_at"] is not None:
        return {"id": shift_id, "status": "already_out"}
    now = _now()
    at = min(max(_fresh(body.at, now), shift["started_at"]), shift["started_at"] + logic.MAX_SHIFT)
    where = _where(body.fix, await _my_pins(conn, auth), shift["site_id"])
    await store.end(conn, shift_id, at)
    await store.mark(conn, auth.organization_id, auth.user_id, mark_id=uuid.uuid5(shift_id, "out"), shift_id=shift_id,
                     project_id=shift["project_id"], day=shift["day"], kind="out", at=at, where=where,
                     accuracy_m=body.fix.accuracy_m if body.fix else None, mocked=bool(body.fix and body.fix.mocked))
    return {"id": shift_id, "status": "out"}


# -- the office --------------------------------------------------------------------------------------------------------

@router.get("/day")
async def office_day(date: datetime.date | None = None, project_id: uuid.UUID | None = None, site_id: uuid.UUID | None = None,
                     auth: AuthorizationContext = Depends(get_auth_context), conn: AsyncConnection = Depends(get_db_conn)):
    _office(auth)
    settings, now = await _settings(conn, auth.organization_id), _now()
    day = date or now.astimezone(ZoneInfo(await store.zone(conn, auth.organization_id))).date()
    people = []
    for p in await people_day(conn, auth.organization_id, day, now, settings["start_by"]):
        if not _seen_by(auth, p, p["shifts"]):
            continue
        if project_id and project_id not in p["project_ids"] and not any(s["project_id"] == project_id for s in p["shifts"]):
            continue
        if site_id and p["shifts"] and not any(s["site_id"] == site_id for s in p["shifts"]):
            continue
        people.append({k: v for k, v in p.items() if k != "project_ids"})
    people.sort(key=lambda p: (not p["flags"], not p["on_duty"], p["name"] or ""))
    return {"date": day, **settings, "people": people}


@router.get("/people/{user_id}")
async def office_person(user_id: uuid.UUID, date: datetime.date, auth: AuthorizationContext = Depends(get_auth_context),
                        conn: AsyncConnection = Depends(get_db_conn),
                        object_storage: ObjectStoragePort = Depends(get_object_storage)):
    _office(auth)
    settings = await _settings(conn, auth.organization_id)
    person = next((p for p in await people_day(conn, auth.organization_id, date, _now(), settings["start_by"])
                   if p["user_id"] == user_id), None)
    if person is None or not _seen_by(auth, person, person["shifts"]):
        raise HTTPException(status_code=404, detail="Person not found")
    keys = {s["id"]: s["photo_key"] for s in await store.day_shifts(conn, auth.organization_id, date, user_id)}
    for s in person["shifts"]:
        s["photo_url"] = await signed_media_url(object_storage, keys.get(s["id"]))
    return {"date": date, **{k: v for k, v in person.items() if k != "project_ids"}}
