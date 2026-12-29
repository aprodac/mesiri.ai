"""AIC-06: the review panel's API. The dashboard's own login; an AI app's token opens nothing here, so no AI app can
accept an entry.

  GET  /ai-entries?view=mine|check|done   my entries / the team's to check / the team's decided ones
  GET  /ai-entries/{id}                   one entry (its person, or someone who may check it)
  GET  /ai-entries/{id}/photo             its photo
  POST /ai-entries/{id}/photo             add one (its person)
  POST /ai-entries/{id}/accept            save it, or mark it checked when it already counts
  POST /ai-entries/{id}/send-back         with a reason the person reads
  POST /ai-entries/{id}/withdraw          the person takes back one nobody has decided
  POST /ai-entries/{id}/seen              "I have seen it was sent back"
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from ai_connector import entries, photos
from mesiri.authorization.context import AuthorizationContext
from mesiri.domains.ai_entries import rules, store
from mesiri.domains.projects.router import get_auth_context
from mesiri.domains.shared.modules import database_for
from mesiri.infrastructure.postgres.dependency import get_db_conn

router = APIRouter(prefix="/ai-entries", tags=["ai-entries"])


class SendBack(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class PhotoIn(BaseModel):
    data_base64: str
    content_type: str


def _db(request: Request) -> Any:
    database = database_for(request)
    if database is None:
        raise HTTPException(status_code=503, detail="No database")
    return database


def _shown(auth: AuthorizationContext, entry: dict[str, Any]) -> dict[str, Any]:
    waiting = entry["status"] in rules.WAITING
    mine = entry["user_id"] == auth.user_id
    return {**entries.card(entry), "mine": mine, "can_decide": waiting and rules.can_decide(auth, entry),
            "can_withdraw": mine and entry["status"] == rules.PENDING,
            "can_add_photo": mine and entry["status"] in (rules.PENDING, rules.UNCHECKED, rules.SAVED)}


async def _entry(conn: AsyncConnection, auth: AuthorizationContext, entry_id: str) -> dict[str, Any]:
    """404 for one this person may not see, as for one that is not there."""
    entry = await store.get(conn, auth.organization_id, entry_id)
    if entry is None or (entry["user_id"] != auth.user_id and not rules.can_decide(auth, entry)):
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


async def _to_decide(conn: AsyncConnection, auth: AuthorizationContext, entry_id: str) -> dict[str, Any]:
    entry = await _entry(conn, auth, entry_id)
    if not rules.can_decide(auth, entry):
        raise HTTPException(status_code=403, detail="Someone else has to check your own entry.")
    return entry


async def _again(request: Request, auth: AuthorizationContext, entry_id: str) -> dict[str, Any]:
    async with _db(request).transaction() as conn:
        entry = await store.get(conn, auth.organization_id, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return _shown(auth, entry)


@router.get("")
async def list_ai_entries(view: Literal["mine", "check", "done"] = "mine",
                          auth: AuthorizationContext = Depends(get_auth_context),
                          conn: AsyncConnection = Depends(get_db_conn)) -> dict[str, Any]:
    if view == "mine":
        rows = await store.mine(conn, auth.organization_id, auth.user_id)
    else:
        states = (*rules.WAITING, rules.SAVING) if view == "check" else (rules.ACCEPTED, rules.SENT_BACK)
        found = await store.others(conn, auth.organization_id, auth.user_id, rules.groups_for(auth.role), states)
        rows = [e for e in found if rules.can_decide(auth, e)][:100]
    return {"items": [_shown(auth, e) for e in rows], "mode": await entries.mode_of(conn, auth.organization_id),
            "reviewer": bool(rules.groups_for(auth.role))}


@router.get("/{entry_id}")
async def get_ai_entry(entry_id: str, auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn)) -> dict[str, Any]:
    return _shown(auth, await _entry(conn, auth, entry_id))


@router.get("/{entry_id}/photo")
async def get_ai_entry_photo(entry_id: str, auth: AuthorizationContext = Depends(get_auth_context),
                             conn: AsyncConnection = Depends(get_db_conn)) -> Response:
    await _entry(conn, auth, entry_id)
    found = await store.photo(conn, auth.organization_id, entry_id)
    if found is None:
        raise HTTPException(status_code=404, detail="No photo")
    return Response(found[0], media_type=found[1], headers={"X-Content-Type-Options": "nosniff",
                                                            "Cache-Control": "private, no-store"})


@router.post("/{entry_id}/photo")
async def add_ai_entry_photo(entry_id: str, body: PhotoIn, request: Request,
                             auth: AuthorizationContext = Depends(get_auth_context)) -> dict[str, Any]:
    try:
        data, kind = photos.from_dashboard(body.data_base64, body.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await keep_photo(request.app, _db(request), auth.organization_id, auth.user_id, auth.role, entry_id, data, kind)
    return await _again(request, auth, entry_id)


async def keep_photo(app: Any, db: Any, org: Any, user: Any, role: str, entry_id: str, data: bytes, kind: str) -> None:
    """Keep a photo with an entry; an expense already saved gets it as its bill at once."""
    async with db.transaction() as conn:
        kept = await store.set_photo(conn, org, user, entry_id, data, kind)
        entry = await store.get(conn, org, entry_id)
    if not kept:
        raise HTTPException(status_code=409, detail="A photo can only be added to your own entry before it is decided.")
    if entry and entry["record_id"] and not await entries.attach_photo(app, db, entry, role):
        raise HTTPException(status_code=502, detail="The photo could not be added to the expense. Try again.")


@router.post("/{entry_id}/accept")
async def accept_ai_entry(entry_id: str, request: Request, auth: AuthorizationContext = Depends(get_auth_context),
                          conn: AsyncConnection = Depends(get_db_conn)) -> dict[str, Any]:
    from ai_connector.mcp import _plain_error

    entry = await _to_decide(conn, auth, entry_id)
    done, note = await entries.accept(request.app, _db(request), auth.organization_id, entry, auth.user_id, _plain_error)
    if not done:
        raise HTTPException(status_code=409, detail=note)
    return {**await _again(request, auth, entry_id), "note": note}


@router.post("/{entry_id}/send-back")
async def send_back_ai_entry(entry_id: str, body: SendBack, request: Request,
                             auth: AuthorizationContext = Depends(get_auth_context),
                             conn: AsyncConnection = Depends(get_db_conn)) -> dict[str, Any]:
    entry = await _to_decide(conn, auth, entry_id)
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="Say why, so they can fix it.")
    async with _db(request).transaction() as own:
        done = await store.settle(own, auth.organization_id, entry["id"], from_status=rules.WAITING,
                                  status=rules.SENT_BACK, decided_by=auth.user_id, reason=reason)
    if not done:
        raise HTTPException(status_code=409, detail="Someone already decided this one.")
    return await _again(request, auth, entry_id)


@router.post("/{entry_id}/withdraw")
async def withdraw_ai_entry(entry_id: str, request: Request,
                            auth: AuthorizationContext = Depends(get_auth_context)) -> dict[str, Any]:
    if not await withdraw(_db(request), auth.organization_id, auth.user_id, entry_id):
        raise HTTPException(status_code=409, detail="Only your own entry, before it is decided, can be withdrawn.")
    return await _again(request, auth, entry_id)


async def withdraw(db: Any, org: Any, user: Any, entry_id: str) -> bool:
    async with db.transaction() as conn:
        entry = await store.get(conn, org, entry_id)
        return bool(entry and entry["user_id"] == user and await store.settle(
            conn, org, entry_id, from_status=(rules.PENDING,), status=rules.WITHDRAWN))


@router.post("/{entry_id}/seen")
async def saw_ai_entry(entry_id: str, request: Request,
                       auth: AuthorizationContext = Depends(get_auth_context)) -> dict[str, Any]:
    async with _db(request).transaction() as conn:
        done = await store.seen(conn, auth.organization_id, auth.user_id, entry_id)
    if not done:
        raise HTTPException(status_code=409, detail="Nothing to mark.")
    return await _again(request, auth, entry_id)
