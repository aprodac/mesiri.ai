"""REST API for Daily Progress Reports (DPR).

Mounted at /dpr so:
  GET   /dpr/site-days?date=YYYY-MM-DD     every active site's working day (BE-08)
  PATCH /dpr/site-days/{site_id}/conditions?date=  weather, hours lost, site working, plan (BE-14)
  POST  /dpr/projects/{project_id}/send    "Send now": project DPR out on the next tick (BE-16)
  GET   /dpr/projects/{project_id}/day?date=  the project DPR page: sites, roll-up, versions (WEB-05)
  GET   /dpr/projects/{project_id}/recipients               who gets the project DPR (BE-15)
  POST  /dpr/projects/{project_id}/recipients               add a user or outside contact
  DELETE /dpr/projects/{project_id}/recipients/{id}         remove one
  POST  /dpr/projects/{project_id}/recipients/{id}/opt-in   record their WhatsApp opt-in
  POST  /dpr/projects/{project_id}/recipients/{id}/opt-out  record their opt-out
  POST  /dpr/facts/{fact_type}/{fact_id}/confirm   confirm one draft (BE-09)
  POST  /dpr/facts/{fact_type}/{fact_id}/reject    reject one draft, with a reason (BE-09)
  GET   /dpr/daily-reports                 list daily reports
  GET   /dpr/daily-reports/{report_id}     get daily report details
  POST  /dpr/daily-reports                 create daily report draft
  POST  /dpr/daily-reports/{report_id}/approve approve a report
  POST  /dpr/daily-reports/{report_id}/revise  correct an approved/published report
"""

from __future__ import annotations

import datetime
import logging
import re
import uuid
from collections import OrderedDict
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.application.dpr.fact_review import FactReviewError
from mesiri.application.dpr.site_day import (
    MAX_HOURS_LOST,
    SITE_WORKING_VALUES,
    WEATHER_VALUES,
    InvalidSiteDayTransition,
)
from mesiri.authorization.context import AuthorizationContext
from mesiri.authorization.roles import may_view_expenses
from mesiri.bootstrap.settings import Settings, get_settings
from mesiri.domains.dpr import board as live_board
from mesiri.domains.dpr import effects, live_feed
from mesiri.domains.dpr.pdf import render_dpr_pdf_bytes
from mesiri.domains.projects.router import get_auth_context
from mesiri.domains.shared import clock
from mesiri.domains.shared.media import signed_media_url
from mesiri.domains.shared.modules import require_module
from mesiri.infrastructure.objectstorage.dependency import get_object_storage
from mesiri.infrastructure.postgres.dependency import get_db_conn
from mesiri.infrastructure.postgres.repositories.analytics import PostgresAnalyticsRepository
from mesiri.infrastructure.postgres.repositories.dpr import PostgresDprRepository
from mesiri.infrastructure.postgres.repositories.fact_reviews import PostgresFactReviewRepository
from mesiri_contracts.common.storage import ObjectStoragePort

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/dpr",
    tags=["dpr"],
    dependencies=[Depends(require_module("dpr"))],
)


class CreateDprRequest(BaseModel):
    report_date: str
    project_id: uuid.UUID | None = None
    site_id: uuid.UUID | None = None
    weather: str = "sunny"
    temperature_celsius: float | None = None
    shift: str = "day"
    narrative_summary: str | None = None
    work_items: list[dict[str, Any]] = []
    labour_items: list[dict[str, Any]] = []
    equipment_items: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []


class ApproveDprRequest(BaseModel):
    notes: str | None = None


class ReviseDprRequest(BaseModel):
    revision_reason: str
    narrative_summary: str | None = None


def _resolve_project_ids(
    auth_context: AuthorizationContext, project_id: uuid.UUID | None
) -> tuple[set[uuid.UUID] | None, bool]:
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


def _site_filter(
    auth_context: AuthorizationContext, project_ids: set[uuid.UUID] | None
) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    """BE-42: the projects (of those listed) where this user sees only some
    sites, and the sites they do see. Same rule as _site_denied, for lists."""
    candidates = project_ids if project_ids is not None else set(auth_context.site_scopes)
    restricted: set[uuid.UUID] = set()
    allowed: set[uuid.UUID] = set()
    for pid in candidates:
        scope = auth_context.site_scope_for_project(pid)
        if not scope.grants_all_sites:
            restricted.add(pid)
            allowed |= scope.site_ids
    return restricted, allowed


@router.get("/daily-reports")
async def list_daily_reports(
    project_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    status: str | None = None,
    level: str | None = Query(default=None, pattern="^(site|project)$"),
    category: str | None = None,
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """The Daily Reports history (WEB-06): site and project DPRs, newest day
    first, each with the figures from its current version."""
    project_ids, denied = _resolve_project_ids(auth_context, project_id)
    if denied:
        return {"items": [], "total": 0}

    restricted, allowed = _site_filter(auth_context, project_ids)
    repo = PostgresDprRepository(conn)
    items, total = await repo.list_reports(
        organization_id=auth_context.organization_id,
        project_ids=project_ids,
        site_id=site_id,
        restricted_project_ids=restricted,
        allowed_site_ids=allowed,
        status=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
        level=level,
    )
    return {"items": items, "total": total}


_ANALYTICS_MAX_DAYS = 366


@router.get("/analytics")
async def get_analytics(
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
    project_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """The Analytics page (WEB-24): per-day workers, work items, photos,
    issues and hours lost for a date range, open issues by type and
    severity, and each site's reporting (days with updates / days its site
    DPR was confirmed). Scoped exactly like /daily-reports, BE-42 included.
    Defaults to the 30 days ending `date_to` (today); at most a year."""
    date_to = date_to or clock.today()
    date_from = date_from or date_to - datetime.timedelta(days=29)
    if date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date is after the end date.")
    if (date_to - date_from).days >= _ANALYTICS_MAX_DAYS:
        raise HTTPException(status_code=422, detail="Pick a range of a year or less.")

    project_ids, denied = _resolve_project_ids(auth_context, project_id)
    if denied:
        return {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "days": [], "open_issues": [], "sites": []}
    restricted, allowed = _site_filter(auth_context, project_ids)
    return await PostgresAnalyticsRepository(conn).summary(
        organization_id=auth_context.organization_id,
        project_ids=project_ids,
        site_id=site_id,
        restricted_project_ids=restricted,
        allowed_site_ids=allowed,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/site-days")
async def list_site_days(
    report_date: datetime.date = Query(alias="date"),
    project_id: uuid.UUID | None = None,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Every active site's working day for one date (BE-08): status
    (draft = collecting, needs_details, ready, in_review = with engineer,
    approved = confirmed, published = sent), what is missing, and live
    counts (workers, work items, photos, open issues, latest update). Plus
    each project's cutoff, send deadline and DPR status -- everything the
    Today page shows (WEB-03)."""
    project_ids, denied = _resolve_project_ids(auth_context, project_id)
    if denied:
        return {"date": report_date.isoformat(), "items": [], "projects": []}

    repo = PostgresDprRepository(conn)
    items = await repo.list_site_days(
        organization_id=auth_context.organization_id,
        project_ids=project_ids,
        report_date=report_date,
    )
    projects = await repo.list_project_days(
        organization_id=auth_context.organization_id,
        project_ids=project_ids,
        report_date=report_date,
    )
    # Drafts still to confirm on each site's day (BE-09).
    drafts = await PostgresFactReviewRepository(conn).draft_counts_by_site(
        organization_id=auth_context.organization_id, report_date=report_date
    )
    # BE-42: a member limited to some sites sees only those sites' days.
    restricted, allowed = _site_filter(auth_context, project_ids)
    if restricted:
        restricted_s = {str(p) for p in restricted}
        allowed_s = {str(a) for a in allowed}
        items = [
            i
            for i in items
            if str(i["project_id"]) not in restricted_s or str(i["site_id"]) in allowed_s
        ]
    for item in items:
        item["drafts"] = drafts.get(item["site_id"], 0)
    return {"date": report_date.isoformat(), "items": items, "projects": projects}


def _site_denied(
    auth_context: AuthorizationContext, project_id: uuid.UUID, site_id: uuid.UUID | None
) -> bool:
    """No access to the project, or (custom sites) not to this site. A
    project-level report (no site) needs only the project."""
    _, denied = _resolve_project_ids(auth_context, project_id)
    if denied:
        return True
    if site_id is None:
        return False
    scope = auth_context.site_scope_for_project(project_id)
    return not scope.grants_all_sites and site_id not in scope.site_ids


def _report_denied(auth_context: AuthorizationContext, scope: dict[str, Any]) -> bool:
    """BE-49 (audit DSH-02): one report's project/site rule. A report with
    no project (an old manual entry) is for company-wide roles only."""
    if scope["project_id"] is None:
        return not auth_context.project_scope.grants_all_org_projects
    return _site_denied(auth_context, scope["project_id"], scope["site_id"])


async def _report_in_scope(
    repo: PostgresDprRepository, auth_context: AuthorizationContext, report_id: uuid.UUID
) -> dict[str, Any]:
    """The report's scope, or 404 -- for a report in another company and one
    whose project or site this user can't see alike, so neither is revealed.
    Every /daily-reports/{id} route reads or changes the report through this."""
    scope = await repo.get_report_scope(
        organization_id=auth_context.organization_id, report_id=report_id
    )
    if scope is None or _report_denied(auth_context, scope):
        raise HTTPException(status_code=404, detail="Daily report not found")
    return scope


@router.get("/site-days/{site_id}")
async def get_site_day(
    site_id: uuid.UUID,
    report_date: datetime.date = Query(alias="date"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """One site's working day, for the site DPR page (WEB-04): its status and
    what is missing (as the Today page shows it), the report as it stands
    now, every item that can be confirmed or removed (`items`, with ids and
    draft/confirmed), and the report's versions."""
    repo = PostgresDprRepository(conn)
    site = await repo.find_site(organization_id=auth_context.organization_id, site_id=site_id)
    if site is None or site["project_id"] is None:
        raise HTTPException(status_code=404, detail="Site not found")
    project_id = site["project_id"]
    if _site_denied(auth_context, project_id, site_id):
        raise HTTPException(status_code=404, detail="Site not found")

    days = await repo.list_site_days(
        organization_id=auth_context.organization_id,
        project_ids={project_id},
        report_date=report_date,
    )
    day = next((d for d in days if str(d["site_id"]) == str(site_id)), None)
    projects = await repo.list_project_days(
        organization_id=auth_context.organization_id,
        project_ids={project_id},
        report_date=report_date,
    )
    payload, with_drafts, items = await repo.assemble_site_day_with_drafts(
        organization_id=auth_context.organization_id,
        project_id=project_id,
        site_id=site_id,
        report_date=report_date,
    )
    report_id = day.get("daily_report_id") if day else None
    versions = (
        await repo.list_versions(organization_id=auth_context.organization_id, report_id=report_id)
        if report_id
        else []
    )
    # BE-18: the AI summary of the confirmed report, once it has one.
    summary = (
        await repo.get_current_summary(
            organization_id=auth_context.organization_id, report_id=report_id
        )
        if report_id
        else None
    )
    return {
        "date": report_date.isoformat(),
        "site_id": str(site_id),
        "project_id": str(project_id),
        "day": day,
        "project": projects[0] if projects else None,
        "report": payload,
        # WA-77: the same report with unsaved entries in it, for the Live page
        # (which shows a draft on the sheet, marked draft, until it is saved).
        "report_with_drafts": with_drafts,
        "items": items,
        "drafts": sum(1 for i in items if i["review"] == "draft"),
        "versions": versions,
        "summary": summary,
    }


@router.post("/site-days/{site_id}/confirm")
async def confirm_site_day(
    site_id: uuid.UUID,
    report_date: datetime.date = Query(alias="date"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """FB-02: confirm every draft on a site's day in one go (the labour, work, materials and issues the site sent),
    instead of one tap per entry, for the same people as the site's day page. It reads the drafts where the Approvals
    inbox counts them (``fact_reviews``, ``draft_counts_by_site``), so "Main block: 3 to confirm" confirms those 3.
    Answers how many were confirmed; 0 when nothing was waiting."""
    repo = PostgresDprRepository(conn)
    site = await repo.find_site(organization_id=auth_context.organization_id, site_id=site_id)
    if site is None or site["project_id"] is None or _site_denied(auth_context, site["project_id"], site_id):
        raise HTTPException(status_code=404, detail="Site not found")
    confirmed = await PostgresFactReviewRepository(conn).confirm_drafts_for_day(
        organization_id=auth_context.organization_id,
        site_id=site_id,
        report_date=report_date,
        actor_user_id=auth_context.user_id,
    )
    return {"status": "confirmed", "confirmed": confirmed}


@router.get("/facts/{fact_type}/{fact_id}/sources")
async def get_fact_sources(
    fact_type: str,
    fact_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
    object_storage: ObjectStoragePort = Depends(get_object_storage),
):
    """Where one item came from (WEB-04's sources panel): WhatsApp messages
    with sender and time, what the AI read and how sure it was, photos
    (short-lived links), and its draft/confirm/reject history."""
    repo = PostgresFactReviewRepository(conn)
    try:
        located = await repo.locate(auth_context.organization_id, fact_type, fact_id)
    except FactReviewError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if located["project_id"] is None or _site_denied(
        auth_context, located["project_id"], located["site_id"]
    ):
        raise HTTPException(status_code=404, detail="that item was not found")
    sources = await repo.sources(
        organization_id=auth_context.organization_id, fact_type=fact_type, fact_id=fact_id
    )
    for message in sources["messages"]:
        message["media_url"] = await signed_media_url(object_storage, message.pop("media_object_key"))
    for photo in sources["photos"]:
        photo["url"] = await signed_media_url(object_storage, photo.pop("media_object_key"))
    return sources


@router.get("/effects/{kind}/{record_id}")
async def get_effects(
    kind: str,
    record_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """WEB-82: what one saved entry changed (Live's ripple): the stock, the order still to come, the rate against
    last time, what the supplier is owed, the wages due, tonight's report. Cards in the order Live plays them.
    Read-only. The viewer must see the entry's site (the sources rule); money cards only for the roles that see the
    company's spending (SEC-01). An entry taken back has no cards."""
    if kind not in effects.RULES:
        raise HTTPException(status_code=404, detail="that kind of entry has no effects to show")
    sees_money = may_view_expenses(auth_context.role)
    if kind in effects.MONEY_KINDS and not sees_money:
        # WEB-86: a bill is the company's spending (SEC-01): to anyone else it is not there at all.
        raise HTTPException(status_code=404, detail="that item was not found")
    if kind == effects.ANSWER:
        # WEB-87: a question; its record is the message. As the feed: a message that named no project is the
        # company's, seen by those who see every project.
        located = await effects.locate_message(conn, auth_context.organization_id, record_id)
        if located is None or (located["project_id"] is None
                               and not auth_context.project_scope.grants_all_org_projects):
            raise HTTPException(status_code=404, detail="that item was not found")
    elif kind in effects.RECORD_TABLES:
        located = await effects.locate(conn, auth_context.organization_id, kind, record_id)
        if located is None:
            raise HTTPException(status_code=404, detail="that item was not found")
    else:
        try:
            located = await PostgresFactReviewRepository(conn).locate(auth_context.organization_id, kind, record_id)
        except FactReviewError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    if located["project_id"] is None and kind == effects.ANSWER:
        pass  # the company's own question, already checked above
    elif located["project_id"] is None or _site_denied(auth_context, located["project_id"], located["site_id"]):
        raise HTTPException(status_code=404, detail="that item was not found")
    from mesiri.application.dpr import project_day

    today = await project_day.company_today(conn, auth_context.organization_id)
    facts = await effects.READS[kind](conn, auth_context.organization_id, record_id, today, sees_money, auth=auth_context)
    return effects.cards(kind, facts, sees_money)


#: The questions the Live report shows (WEB-37): workflow -> what was asked
#: about. Finance questions are left out: their answers are for admins,
#: owners, finance and project managers only (SEC-01), and Live is open to
#: everyone on the site.
QUESTION_KINDS: dict[str, str] = {
    "material.inventory_query": "stock",
    "labour.query": "manpower",
    "activity.query": "work",
    "project.detail_query": "project",
    "dpr.request": "report",
}
#: WEB-46: the agent's lookup tools -> the same kinds (its lookups leave no
#: workflow row; the turn's traced tool calls say what answered).
#: `query_expenses` is left out, as finance questions are above.
QUESTION_TOOLS: dict[str, str] = {
    "query_labour": "manpower",
    "query_materials": "stock",
    "query_work_log": "work",
    "query_project": "project",
    "request_dpr": "report",
    # TM-41 (2 Nov): v3's lookups are the dashboard's own GET routes (agent_api/tools.py ALLOWED). A v3 turn counts
    # as a question only when it saved and prepared nothing (fact_reviews.questions), since v3 also looks things
    # up while recording an entry. Expenses stay out, as above.
    "labour_attendance": "manpower",
    "stock_levels": "stock",
    "stock_check": "stock",
    "list_receipts": "stock",
    "list_usage": "stock",
    "work_progress": "work",
    "work_item": "work",
    "day_summary": "project",
    "timeline": "project",
    "site_day": "project",
    "list_issues": "project",
}


@router.get("/site-days/{site_id}/questions")
async def list_site_day_questions(
    site_id: uuid.UUID,
    since: datetime.datetime,
    until: datetime.datetime,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """What was asked about this site (or its whole project) between
    `since` and `until` (the viewer's day), and what Mesiri answered, for
    the Live report (WEB-37). Read-only; the site rule is the site day's."""
    site = await PostgresDprRepository(conn).find_site(
        organization_id=auth_context.organization_id, site_id=site_id
    )
    if site is None or site["project_id"] is None:
        raise HTTPException(status_code=404, detail="Site not found")
    if _site_denied(auth_context, site["project_id"], site_id):
        raise HTTPException(status_code=404, detail="Site not found")
    if until <= since or until - since > datetime.timedelta(days=2):
        raise HTTPException(status_code=422, detail="Ask for one day at a time")
    rows = await PostgresFactReviewRepository(conn).questions(
        organization_id=auth_context.organization_id,
        project_id=site["project_id"],
        site_id=site_id,
        since=since,
        until=until,
        workflow_keys=list(QUESTION_KINDS),
        tool_names=list(QUESTION_TOOLS),
    )
    items = []
    for row in rows:
        key = row.pop("workflow_key")
        tools = row.pop("tools", None) or []
        kind = QUESTION_KINDS.get(key or "") or next(
            (QUESTION_TOOLS[t] for t in tools if t in QUESTION_TOOLS), None
        )
        if kind is not None:
            items.append({**row, "kind": kind})
    return {"items": items}


@router.get("/live/feed")
async def list_live_feed(
    since: datetime.datetime,
    until: datetime.datetime,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
    object_storage: ObjectStoragePort = Depends(get_object_storage),
):
    """Every message the company sent Mesiri between `since` and `until`
    (the viewer's day) and what Mesiri did with each, for the company Live
    (WEB-53). Read-only. The viewer sees a message only when they can see
    its site (the site day's rule), its project when it named no site, and
    the whole company when it named neither. Messages about spending are
    left out for roles that may not see it (SEC-01), as on the site Live."""
    if until <= since or until - since > datetime.timedelta(days=2):
        raise HTTPException(status_code=422, detail="Ask for one day at a time")
    rows = await PostgresFactReviewRepository(conn).live_feed(
        organization_id=auth_context.organization_id, since=since, until=until
    )
    sees_money = may_view_expenses(auth_context.role)
    org_wide = auth_context.project_scope.grants_all_org_projects
    items = []
    for row in rows:
        project_id, site_id = row.pop("project_id"), row.pop("site_id")
        if project_id is None:
            if not org_wide:
                continue
        elif _site_denied(auth_context, project_id, site_id):
            continue
        what = live_feed.classify(row)
        if what.pop("money") and not sees_money:
            continue
        row.pop("turns", None)
        key = row.pop("media_object_key", None)
        # Photos only: the screen shows them; a voice note shows as its words.
        is_photo = any(t in str(row.get("type") or "").lower() for t in ("image", "photo"))
        row["media_url"] = await signed_media_url(object_storage, key) if key and is_photo else None
        items.append({
            **row,
            **what,
            "project_id": str(project_id) if project_id else None,
            "site_id": str(site_id) if site_id else None,
        })
    return {"items": items}


@router.get("/live/board")
async def live_owner_board(
    request: Request,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """WEB-83: the owner's board on Live: six questions, each answered in a sentence with the number in it, from
    the modules' own reads (``board.py``). Read-only. Each read keeps its module's scope and role rule, so a
    person sees only the answers their pages would show them; a switched-off module is named, not read."""
    from mesiri.application.dpr import project_day
    from mesiri.domains.organizations import settings as org_settings
    from mesiri.domains.shared.modules import read_enabled_modules

    stored = await read_enabled_modules(request, auth_context.organization_id)
    today = await project_day.company_today(conn, auth_context.organization_id)
    return await live_board.build(conn, auth_context, request, today,
                                  lambda module: org_settings.module_enabled(module, stored))


@router.get("/live/deck")
async def live_demo_deck(
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """WEB-84: the stories a presenter runs on Live (``deck.py``): ready messages and the line to say before each.
    Only for a company marked as a demo (``demo_company``) or switched on for them (``live_ready_messages``, the
    Mesiri team's test company): a ready message is a real entry once sent, so any other company gets none. The last
    story is the test list (one message per kind Live shows). ``reset``: the company can be reset in one tap (a demo).
    The messages name the sites this person can see."""
    from sqlalchemy import text

    from mesiri.domains.dpr import deck
    from mesiri.domains.organizations import settings as org_settings
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )

    repo = PostgresOrganizationSettingsRepository(conn)
    demo = await repo.get(auth_context.organization_id, org_settings.DEMO_COMPANY) is True
    # The Mesiri team's own test company: the same ready messages, without being a demo (no one-tap reset).
    ready = demo or await repo.get(auth_context.organization_id, org_settings.LIVE_READY_MESSAGES) is True
    if not ready:
        return {"demo": False, "reset": False, "stories": []}
    rows = (await conn.execute(text(
        "SELECT s.id, s.project_id, s.name FROM sites s JOIN projects p ON p.id = s.project_id "
        "WHERE s.organization_id = :org AND s.status = 'active' AND p.status != 'archived' "
        "ORDER BY p.created_at, s.created_at"), {"org": auth_context.organization_id})).all()
    names = [r.name for r in rows if not _site_denied(auth_context, r.project_id, r.id)]
    return {"demo": True, "reset": demo, "stories": deck.stories(names, test=True)}


@router.get("/live/stamp")
async def live_feed_stamp(
    since: datetime.datetime,
    until: datetime.datetime,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """WEB-69: a stamp that changes the moment the company's messages do (one came in, Mesiri finished one). Live asks
    every second and reads the feed only when it changed. It says nothing about any message, so no scope rule."""
    if until <= since or until - since > datetime.timedelta(days=2):
        raise HTTPException(status_code=422, detail="Ask for one day at a time")
    stamp = await PostgresFactReviewRepository(conn).live_stamp(
        organization_id=auth_context.organization_id, since=since, until=until
    )
    return {"stamp": stamp}


#: WEB-63: Mesiri's voice on Live. A line is at most this long (a moment's line, never a whole reply).
VOICE_MAX_CHARS = 300
#: SS-61: a walkthrough step's words (its title and text) are at most this long.
GUIDE_VOICE_MAX_CHARS = 700
#: Lines already spoken, kept in this process: the same line ("Saved", the Meet Mesiri narration) costs nothing again.
VOICE_CACHE_MAX = 300
_voice_cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()
_voices: dict[str, Any] = {}
_MALAYALAM = re.compile(r"[\u0D00-\u0D7F]")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def voice_language(text: str) -> str:
    """The voice for a line, by its script: Malayalam letters speak Malayalam, Devanagari Hindi, anything else (English,
    and Manglish, which is Malayalam in English letters) English."""
    if _MALAYALAM.search(text):
        return "ml-IN"
    if _DEVANAGARI.search(text):
        return "hi-IN"
    return "en-IN"


def _voice_for(settings: Settings, who: str = "live") -> Any:
    """Live's voice, or the walkthroughs' narrator (``guide``, SS-61): the same Sarvam model, another speaker."""
    if who not in _voices:
        from mesiri_ai.adapters.sarvam.voice import SarvamVoice

        if who == "guide":
            _voices[who] = SarvamVoice(settings.sarvam, speaker=settings.sarvam.guide_tts_speaker,
                                       model=settings.sarvam.guide_tts_model)
        elif who in GUIDE_SAMPLES:
            model, speaker = GUIDE_SAMPLES[who]
            _voices[who] = SarvamVoice(settings.sarvam, speaker=speaker, model=model)
        else:
            _voices[who] = SarvamVoice(settings.sarvam)
    return _voices[who]


def _narrator_for(settings: Settings) -> Any | None:
    """UX-106: the recordings' ElevenLabs voice for a guide line made on the day, when its key is set; else None."""
    if "narrator" not in _voices:
        from mesiri_ai.adapters.elevenlabs.voice import ElevenLabsVoice

        _voices["narrator"] = ElevenLabsVoice(getattr(settings, "elevenlabs", None))
    narrator = _voices["narrator"]
    return narrator if narrator.configured else None


#: SS-64: the narrator voices to choose from (model, speaker), each reading the same line. A fixed list and a fixed
#: line, so this can't be used to speak anything else. The chosen one is set on the server (guide_tts_model / speaker).
GUIDE_SAMPLES: dict[str, tuple[str, str]] = {
    "shubh": ("bulbul:v3", "shubh"),
    "shubh_en_narration": ("bulbul:v4-flash", "shubh_en_narration"),
    "kalpit_en_edtech": ("bulbul:v4-flash", "kalpit_en_edtech"),
    "sarang_en_narration": ("bulbul:v4-flash", "sarang_en_narration"),
}
GUIDE_SAMPLE_LINE = (
    "Here's how a day on site reaches you. Every evening, Ravi, your site engineer at Green Villa, sends Mesiri one "
    "WhatsApp message, just the way he'd text you. Mesiri reads it and fills this page: who came, what got done, and "
    "anything that went wrong."
)


@router.get("/live/voice/sample")
async def guide_voice_sample(
    which: str = Query(min_length=1, max_length=40),
    _auth: AuthorizationContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
):
    """SS-64: one narrator voice reading the sample line, as MP3, to choose the walkthroughs' narrator. Signed-in
    people only; a fixed list of voices and a fixed line; each made once, then cached."""
    if which not in GUIDE_SAMPLES:
        raise HTTPException(status_code=404, detail="No such voice")
    key = (f"sample:{which}", "en-IN", GUIDE_SAMPLE_LINE)
    audio = _voice_cache.get(key)
    if audio is None:
        voice = _voice_for(settings, which)
        if not voice.configured:
            raise HTTPException(status_code=503, detail="Mesiri's voice is not set up (no Sarvam key)")
        try:
            audio = await voice.speak(GUIDE_SAMPLE_LINE, "en-IN", codec="mp3")
        except Exception as exc:  # noqa: BLE001 -- the sample says it failed, nothing else breaks
            logger.warning("guide_voice_sample.failed which=%s", which, exc_info=True)
            raise HTTPException(status_code=502, detail="That voice is not available right now") from exc
        _voice_cache[key] = audio
        while len(_voice_cache) > VOICE_CACHE_MAX:
            _voice_cache.popitem(last=False)
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/live/voice")
async def live_voice(
    text: str = Query(min_length=1, max_length=GUIDE_VOICE_MAX_CHARS),
    voice_name: Literal["live", "guide"] = Query("live", alias="voice"),
    _auth: AuthorizationContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
):
    """One of Live's lines, spoken (WEB-63): WAV audio from Sarvam, in the line's language. Signed-in people only; one
    short line at a time; a line already spoken comes from the cache (here, and the browser's for a day).

    ``voice=guide`` (SS-61): a walkthrough step, read by the walkthroughs' narrator (``guide_tts_speaker``), as MP3; a
    step's words may be longer (``GUIDE_VOICE_MAX_CHARS``). The words of every step are the same for every company,
    so the cache serves them to everyone after the first."""
    words = " ".join(text.split())
    if not words:
        raise HTTPException(status_code=422, detail="Nothing to say")
    guide = voice_name == "guide"
    voice_name = "guide" if guide else "live"
    if not guide and len(words) > VOICE_MAX_CHARS:
        raise HTTPException(status_code=422, detail=f"A line is at most {VOICE_MAX_CHARS} characters")
    key = (voice_name, voice_language(words), words)
    audio = _voice_cache.get(key)
    if audio is not None:
        _voice_cache.move_to_end(key)
    else:
        if guide and key[1] == "en-IN" and (narrator := _narrator_for(settings)) is not None:
            # UX-106: the same voice as the recorded steps and scenes; Sarvam reads it only if ElevenLabs fails.
            try:
                audio = await narrator.speak(words, key[1], codec="mp3")
            except Exception:  # noqa: BLE001 -- Sarvam reads it instead
                logger.warning("live_voice.narrator_failed chars=%s", len(words), exc_info=True)
        if audio is None:
            voice = _voice_for(settings, voice_name)
            if not voice.configured:
                raise HTTPException(status_code=503, detail="Mesiri's voice is not set up (no Sarvam key)")
            try:
                audio = await voice.speak(words, key[1], codec="mp3" if guide else None)
            except Exception as exc:  # noqa: BLE001 -- Live stays silent, never breaks
                logger.warning("live_voice.failed voice=%s lang=%s chars=%s", voice_name, key[1], len(words),
                               exc_info=True)
                raise HTTPException(status_code=502, detail="Mesiri's voice is not available right now") from exc
        _voice_cache[key] = audio
        while len(_voice_cache) > VOICE_CACHE_MAX:
            _voice_cache.popitem(last=False)
    return Response(content=audio, media_type="audio/mpeg" if guide else "audio/wav",
                    headers={"Cache-Control": "private, max-age=86400"})


class SiteDayConditionsRequest(BaseModel):
    """Only the fields sent are changed; null clears one (BE-14)."""

    # WA-119: the valid values are shown in the schema; validation is unchanged (validate_conditions).
    weather: str | None = Field(default=None, json_schema_extra={"enum": sorted(WEATHER_VALUES)})
    hours_lost: float | None = Field(default=None, json_schema_extra={"minimum": 0, "maximum": MAX_HOURS_LOST})
    site_working: str | None = Field(default=None, json_schema_extra={"enum": sorted(SITE_WORKING_VALUES)})
    tomorrow_plan: str | None = None


@router.patch("/site-days/{site_id}/conditions")
async def set_site_day_conditions(
    site_id: uuid.UUID,
    req: SiteDayConditionsRequest,
    report_date: datetime.date = Query(alias="date"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Weather, hours lost, site working (full/half/none) and tomorrow's
    plan for one site's day. `site_working: "none"` is the "no work today"
    button: the day becomes ready with nothing required."""
    repo = PostgresDprRepository(conn)
    site = await repo.find_site(organization_id=auth_context.organization_id, site_id=site_id)
    if site is None or site["project_id"] is None:
        raise HTTPException(status_code=404, detail="Site not found")
    _, denied = _resolve_project_ids(auth_context, site["project_id"])
    if denied:
        raise HTTPException(status_code=404, detail="Site not found")

    changes = req.model_dump(exclude_unset=True)
    if isinstance(changes.get("tomorrow_plan"), str):
        changes["tomorrow_plan"] = changes["tomorrow_plan"].strip() or None
    try:
        result = await repo.set_site_day_conditions(
            organization_id=auth_context.organization_id,
            project_id=site["project_id"],
            site_id=site_id,
            report_date=report_date,
            changes=changes,
        )
    except InvalidSiteDayTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**result, "daily_report_id": str(result["daily_report_id"])}


@router.post("/projects/{project_id}/send")
async def send_project_dpr_now(
    project_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """"Send now" (BE-16): today's project DPR goes out within about a
    minute, built from the sites confirmed so far; the rest show as "Not
    reported". The WhatsApp side does the sending. Once today's has gone it can
    go again with what was saved after it (WA-279); 409 when nothing has."""
    from mesiri.application.projects.auto_dpr import request_project_dpr_send

    _, denied = _resolve_project_ids(auth_context, project_id)
    if denied:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        report_date = await request_project_dpr_send(
            conn,
            organization_id=auth_context.organization_id,
            project_id=project_id,
            now_utc=datetime.datetime.now(datetime.UTC),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if report_date is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return {"status": "queued", "report_date": report_date.isoformat()}


@router.get("/projects/{project_id}/day")
async def get_project_day(
    project_id: uuid.UUID,
    report_date: datetime.date = Query(alias="date"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """One project's day, for the project DPR page (WEB-05): the project's
    DPR status (as the Today page shows it), each site's day, and the
    project DPR itself -- as it was sent once it has gone out
    (`report_source: "sent"`), otherwise a preview of what would go out now,
    built from the sites confirmed so far (`"preview"`, writes nothing).
    Plus the project report's versions."""
    _, denied = _resolve_project_ids(auth_context, project_id)
    if denied:
        raise HTTPException(status_code=404, detail="Project not found")

    repo = PostgresDprRepository(conn)
    projects = await repo.list_project_days(
        organization_id=auth_context.organization_id,
        project_ids={project_id},
        report_date=report_date,
    )
    if not projects:
        raise HTTPException(status_code=404, detail="Project not found")
    project = projects[0]
    # WA-279: today's report has gone and would read differently now, so it can be sent again.
    project["new_since_sent"] = False
    if project["sent"] and not project["send_requested"]:
        from mesiri.application.projects import auto_dpr

        if await auto_dpr.is_project_today(conn, project_id=project_id, day=report_date):
            project["new_since_sent"] = await auto_dpr.new_since_sent(
                conn,
                organization_id=auth_context.organization_id,
                project_id=project_id,
                report_date=report_date,
            )

    sites = await repo.list_site_days(
        organization_id=auth_context.organization_id,
        project_ids={project_id},
        report_date=report_date,
    )
    drafts = await PostgresFactReviewRepository(conn).draft_counts_by_site(
        organization_id=auth_context.organization_id, report_date=report_date
    )
    for site in sites:
        site["drafts"] = drafts.get(site["site_id"], 0)

    # The cutoff already builds a draft roll-up, so only a frozen one (made
    # ready to send, then sent) is what went out; until then it is previewed.
    report_id = project.get("project_report_id")
    report = (
        await repo.get_current_payload(
            organization_id=auth_context.organization_id, report_id=report_id
        )
        if report_id and project.get("project_report_status") in ("approved", "published")
        else None
    )
    source = "sent"
    if report is None:
        source = "preview"
        report, _ = await repo.assemble_project_report_payload(
            organization_id=auth_context.organization_id,
            project_id=project_id,
            report_date=report_date,
            preview=True,
        )
    # Only versions that went out (approved): the cutoff's draft roll-up was
    # built before the sites were confirmed, so its PDF carries figures that
    # were never sent.
    versions = (
        [
            v
            for v in await repo.list_versions(
                organization_id=auth_context.organization_id, report_id=report_id
            )
            if v["approved_at"]
        ]
        if report_id and source == "sent"
        else []
    )
    # BE-18: the AI summary of the DPR as it went out; none for a preview.
    summary = (
        await repo.get_current_summary(
            organization_id=auth_context.organization_id, report_id=report_id
        )
        if report_id and source == "sent"
        else None
    )
    return {
        "date": report_date.isoformat(),
        "project_id": str(project_id),
        "project": project,
        "sites": sites,
        "report": report,
        "report_source": source,
        "versions": versions,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Recipients and opt-ins (BE-15)
# ---------------------------------------------------------------------------


class AddRecipientRequest(BaseModel):
    """A company user (`user_id`) or an outside contact (`name` + `phone`).
    `opted_in` records, in the same step, that the contact agreed to get
    the DPR on WhatsApp (e.g. in the contract); `opt_in_note` says how."""

    user_id: uuid.UUID | None = None
    name: str | None = None
    phone: str | None = None
    label: str | None = None
    opted_in: bool = False
    opt_in_note: str | None = None


class ConsentRequest(BaseModel):
    note: str | None = None


def _present_recipient(row: dict[str, Any]) -> dict[str, Any]:
    is_user = row["user_id"] is not None
    return {
        "id": str(row["id"]),
        "kind": "user" if is_user else "contact",
        "user_id": str(row["user_id"]) if is_user else None,
        "name": row["name"],
        "phone": row["phone"],
        "label": row["label"],
        "role": row.get("user_role"),
        # "opted_in" / "opted_out" / None. A contact with None is not sent
        # anything yet; a user with None is (joining the company counts).
        "opt_in": row.get("consent_state"),
        "will_receive": _will_receive(row),
    }


def _will_receive(row: dict[str, Any]) -> bool:
    from mesiri.application.dpr.recipients import may_message

    if not row["phone"]:
        return False  # a user with no WhatsApp number on file
    allowed, _ = may_message(
        consent_state=row.get("consent_state"), requires_opt_in=row["user_id"] is None
    )
    return allowed


async def _recipients_scope(
    auth_context: AuthorizationContext, conn: AsyncConnection, project_id: uuid.UUID, *, write: bool
):
    from mesiri.application.dpr.recipients import MANAGER_ROLES
    from mesiri.infrastructure.postgres.repositories.report_recipients import (
        PostgresReportRecipientRepository,
    )

    _, denied = _resolve_project_ids(auth_context, project_id)
    repo = PostgresReportRecipientRepository(conn)
    if denied or not await repo.project_exists(
        organization_id=auth_context.organization_id, project_id=project_id
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    if write and (auth_context.role or "").upper() not in MANAGER_ROLES:
        raise HTTPException(
            status_code=403, detail="Only admins and project managers can change DPR recipients"
        )
    return repo


@router.get("/projects/{project_id}/recipients")
async def list_report_recipients(
    project_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Who gets this project's DPR (BE-15). `using_defaults: true` means no
    list is set and the project's admins and project managers get it."""
    repo = await _recipients_scope(auth_context, conn, project_id, write=False)
    rows = await repo.list_active(organization_id=auth_context.organization_id, project_id=project_id)
    return {
        "project_id": str(project_id),
        "using_defaults": not rows,
        "recipients": [_present_recipient(row) for row in rows],
    }


@router.post("/projects/{project_id}/recipients", status_code=201)
async def add_report_recipient(
    project_id: uuid.UUID,
    req: AddRecipientRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Add a company user or an outside contact to this project's DPR list.
    Adding the first one replaces the default audience (admins + PMs).

    An outside contact added without an opt-in on record is sent one
    WhatsApp invite to opt in (WA-09); `invite_queued` says whether it was."""
    from mesiri.application.dpr.recipients import (
        OPTED_IN,
        RECORDED_BY_ADMIN,
        RecipientError,
        clean_contact,
    )

    repo = await _recipients_scope(auth_context, conn, project_id, write=True)
    org_id = auth_context.organization_id
    invite_queued = False

    if req.user_id is not None:
        if req.name or req.phone:
            raise HTTPException(status_code=422, detail="Send either user_id or name and phone, not both")
        if not await repo.active_user_in_org(organization_id=org_id, user_id=req.user_id):
            raise HTTPException(status_code=422, detail="No active user with that id in this company")
        if await repo.has_active(project_id=project_id, user_id=req.user_id):
            raise HTTPException(status_code=409, detail="Already a recipient")
        recipient_id = await repo.add(
            organization_id=org_id,
            project_id=project_id,
            actor_user_id=auth_context.user_id,
            user_id=req.user_id,
            label=(req.label or "").strip() or None,
        )
    else:
        try:
            contact = clean_contact(name=req.name, phone=req.phone, label=req.label)
        except RecipientError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if await repo.has_active(project_id=project_id, phone=contact["phone"]):
            raise HTTPException(status_code=409, detail="Already a recipient")
        recipient_id = await repo.add(
            organization_id=org_id,
            project_id=project_id,
            actor_user_id=auth_context.user_id,
            **contact,
        )
        if req.opted_in:
            await repo.record_consent(
                organization_id=org_id,
                phone=contact["phone"],
                state=OPTED_IN,
                method=RECORDED_BY_ADMIN,
                note=(req.opt_in_note or "").strip() or None,
                actor_user_id=auth_context.user_id,
            )
        else:
            from mesiri.application.dpr.opt_in_invite import queue_invite

            invite_queued = await queue_invite(
                conn,
                organization_id=org_id,
                project_id=project_id,
                phone=contact["phone"],
                today=clock.today(),
            )

    row = await repo.find_active(organization_id=org_id, project_id=project_id, recipient_id=recipient_id)
    return {**_present_recipient(row), "invite_queued": invite_queued}


@router.delete("/projects/{project_id}/recipients/{recipient_id}", status_code=204)
async def remove_report_recipient(
    project_id: uuid.UUID,
    recipient_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Take someone off the list. Removing the last one brings the default
    audience (admins + PMs) back."""
    repo = await _recipients_scope(auth_context, conn, project_id, write=True)
    removed = await repo.remove(
        organization_id=auth_context.organization_id,
        project_id=project_id,
        recipient_id=recipient_id,
        actor_user_id=auth_context.user_id,
    )
    if not removed:
        raise HTTPException(status_code=404, detail="Recipient not found")
    return Response(status_code=204)


async def _record_recipient_consent(
    project_id: uuid.UUID,
    recipient_id: uuid.UUID,
    req: ConsentRequest,
    auth_context: AuthorizationContext,
    conn: AsyncConnection,
    *,
    state: str,
) -> dict[str, Any]:
    from mesiri.application.dpr.recipients import RECORDED_BY_ADMIN

    repo = await _recipients_scope(auth_context, conn, project_id, write=True)
    org_id = auth_context.organization_id
    row = await repo.find_active(organization_id=org_id, project_id=project_id, recipient_id=recipient_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Recipient not found")
    if not row["phone"]:
        raise HTTPException(status_code=422, detail="This user has no WhatsApp number on file")
    await repo.record_consent(
        organization_id=org_id,
        phone=row["phone"],
        state=state,
        method=RECORDED_BY_ADMIN,
        note=(req.note or "").strip() or None,
        actor_user_id=auth_context.user_id,
    )
    row = await repo.find_active(organization_id=org_id, project_id=project_id, recipient_id=recipient_id)
    return _present_recipient(row)


@router.post("/projects/{project_id}/recipients/{recipient_id}/opt-in")
async def record_recipient_opt_in(
    project_id: uuid.UUID,
    recipient_id: uuid.UUID,
    req: ConsentRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Record that this person agreed to get the DPR on WhatsApp (given
    outside Mesiri, e.g. in the contract or by email); `note` says how."""
    from mesiri.application.dpr.recipients import OPTED_IN

    return await _record_recipient_consent(
        project_id, recipient_id, req, auth_context, conn, state=OPTED_IN
    )


@router.post("/projects/{project_id}/recipients/{recipient_id}/opt-out")
async def record_recipient_opt_out(
    project_id: uuid.UUID,
    recipient_id: uuid.UUID,
    req: ConsentRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Record that this person asked not to get WhatsApp messages from this
    company. Stops every message to that number, not only the DPR."""
    from mesiri.application.dpr.recipients import OPTED_OUT

    return await _record_recipient_consent(
        project_id, recipient_id, req, auth_context, conn, state=OPTED_OUT
    )


class RejectFactRequest(BaseModel):
    reason: str


async def _fact_in_scope(
    repo: PostgresFactReviewRepository,
    auth_context: AuthorizationContext,
    fact_type: str,
    fact_id: uuid.UUID,
) -> None:
    try:
        located = await repo.locate(auth_context.organization_id, fact_type, fact_id)
    except FactReviewError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _, denied = _resolve_project_ids(auth_context, located["project_id"])
    if denied:
        raise HTTPException(status_code=404, detail="that item was not found")


@router.post("/facts/{fact_type}/{fact_id}/confirm")
async def confirm_fact(
    fact_type: str,
    fact_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Confirm one draft (BE-09). fact_type: activity, site_issue,
    labour_report, material_receipt, material_usage."""
    repo = PostgresFactReviewRepository(conn)
    await _fact_in_scope(repo, auth_context, fact_type, fact_id)
    try:
        changed = await repo.confirm(
            organization_id=auth_context.organization_id,
            fact_type=fact_type,
            fact_id=fact_id,
            actor_user_id=auth_context.user_id,
        )
    except FactReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "confirmed", "changed": changed}


@router.post("/facts/{fact_type}/{fact_id}/reject")
async def reject_fact(
    fact_type: str,
    fact_id: uuid.UUID,
    req: RejectFactRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Reject one draft (BE-09): it is withdrawn through its own module's
    undo (activity voided, issue cancelled, attendance withdrawn, material
    reversed) and the reason recorded. Refused for a confirmed day."""
    repo = PostgresFactReviewRepository(conn)
    await _fact_in_scope(repo, auth_context, fact_type, fact_id)
    try:
        await repo.reject(
            organization_id=auth_context.organization_id,
            fact_type=fact_type,
            fact_id=fact_id,
            actor_user_id=auth_context.user_id,
            reason=req.reason,
        )
    except FactReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "rejected"}


@router.get("/daily-reports/{report_id}")
async def get_daily_report_detail(
    report_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    repo = PostgresDprRepository(conn)
    await _report_in_scope(repo, auth_context, report_id)
    report = await repo.get_report(
        organization_id=auth_context.organization_id,
        report_id=report_id,
    )
    if not report:
        raise HTTPException(status_code=404, detail="Daily report not found")
    return report


@router.post("/daily-reports")
async def create_daily_report(
    req: CreateDprRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    if req.project_id is None:
        denied = not auth_context.project_scope.grants_all_org_projects
    else:
        denied = _site_denied(auth_context, req.project_id, req.site_id)
    if denied:
        raise HTTPException(status_code=403, detail="You don't have access to this project or site")
    repo = PostgresDprRepository(conn)
    created = await repo.create_report(
        organization_id=auth_context.organization_id,
        user_id=auth_context.user_id,
        payload=req.model_dump(),
    )
    return created


@router.post("/daily-reports/{report_id}/submit-for-review")
async def submit_daily_report_for_review(
    report_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """DRAFT -> IN_REVIEW."""
    repo = PostgresDprRepository(conn)
    await _report_in_scope(repo, auth_context, report_id)
    success = await repo.submit_for_review(
        organization_id=auth_context.organization_id,
        report_id=report_id,
    )
    if not success:
        raise HTTPException(status_code=404, detail="Report not found or not in DRAFT status")
    return {"status": "success"}


@router.post("/daily-reports/{report_id}/approve")
async def approve_daily_report(
    report_id: uuid.UUID,
    req: ApproveDprRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    repo = PostgresDprRepository(conn)
    await _report_in_scope(repo, auth_context, report_id)
    success = await repo.approve_report(
        organization_id=auth_context.organization_id,
        user_id=auth_context.user_id,
        report_id=report_id,
        notes=req.notes,
    )
    if not success:
        raise HTTPException(status_code=404, detail="Report not found or already approved")
    return {"status": "success"}


@router.post("/daily-reports/{report_id}/publish")
async def publish_daily_report(
    report_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """APPROVED -> PUBLISHED."""
    repo = PostgresDprRepository(conn)
    await _report_in_scope(repo, auth_context, report_id)
    success = await repo.publish_report(
        organization_id=auth_context.organization_id,
        report_id=report_id,
    )
    if not success:
        raise HTTPException(status_code=404, detail="Report not found or not in APPROVED status")
    return {"status": "success"}


@router.post("/daily-reports/{report_id}/revise")
async def revise_daily_report(
    report_id: uuid.UUID,
    req: ReviseDprRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Correct an already APPROVED/PUBLISHED report: re-assembles the
    payload from what's actually recorded now (same composition
    create_version uses) and inserts it as a new version superseding the
    current one, with a stated `revision_reason`. Status resets to DRAFT so
    the correction goes back through submit-for-review/approve/publish.

    Works for both SITE reports (re-assembled from current activities/
    issues/labour/materials) and PROJECT roll-ups (re-assembled from
    whichever SITE versions are current now, ADR-D9/P8 -- a site whose own
    report changed since the roll-up was generated is what a project-level
    revision exists to pick up).

    404s for a report with no live data to re-assemble from at all -- the
    manual-entry path (POST /dpr/daily-reports with a hand-typed payload),
    which never gets composed from real records.
    """
    if not req.revision_reason or not req.revision_reason.strip():
        raise HTTPException(status_code=400, detail="revision_reason is required")

    repo = PostgresDprRepository(conn)
    scope = await _report_in_scope(repo, auth_context, report_id)

    sources: list[tuple[uuid.UUID, uuid.UUID | None]] | None = None
    if scope["level"] == "SITE" and scope["site_id"] is not None:
        payload = await repo.assemble_site_report_payload(
            organization_id=auth_context.organization_id,
            project_id=scope["project_id"],
            site_id=scope["site_id"],
            report_date=scope["report_date"],
        )
    elif scope["level"] == "PROJECT":
        payload, sources = await repo.assemble_project_report_payload(
            organization_id=auth_context.organization_id,
            project_id=scope["project_id"],
            report_date=scope["report_date"],
        )
    else:
        raise HTTPException(
            status_code=400,
            detail="Only a generated site-level or project-level report can be revised",
        )

    try:
        version = await repo.revise_version(
            daily_report_id=report_id,
            payload=payload,
            narrative_summary=req.narrative_summary,
            revision_reason=req.revision_reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if sources is not None:
        await repo.record_project_sources(project_version_id=version["id"], sources=sources)

    return {"status": "success", **{k: str(v) if v is not None else v for k, v in version.items()}}


@router.get("/daily-reports/{report_id}/versions")
async def list_daily_report_versions(
    report_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Every version of one report, newest first (WEB-04)."""
    repo = PostgresDprRepository(conn)
    await _report_in_scope(repo, auth_context, report_id)
    return {
        "items": await repo.list_versions(
            organization_id=auth_context.organization_id, report_id=report_id
        )
    }


@router.get("/daily-reports/{report_id}/pdf")
async def get_daily_report_pdf(
    report_id: uuid.UUID,
    version_id: uuid.UUID | None = None,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
    object_storage: ObjectStoragePort = Depends(get_object_storage),
):
    """Serve one DPR as a downloadable PDF.

    If the nightly cron (runtime/render_pending_dpr_pdfs.py) has already
    rendered this version, that polished Playwright/Jinja artifact is
    fetched from object storage and returned as-is (best fidelity, matches
    what WhatsApp sees). Otherwise a plain-tabular PDF is rendered on the
    spot from the same payload via fpdf2 (see domains/dpr/pdf.py) so the
    dashboard never has to show "come back later" for a report that has a
    real payload but hasn't been picked up by the cron yet.

    404s (not 200-with-empty-body) for a report with no current version at
    all -- the manual-entry creation path (POST /dpr/daily-reports with no
    activities behind it) has nothing real to render.
    """
    repo = PostgresDprRepository(conn)
    await _report_in_scope(repo, auth_context, report_id)
    report = await repo.get_report_for_pdf(
        organization_id=auth_context.organization_id, report_id=report_id, version_id=version_id
    )
    if report is None:
        raise HTTPException(
            status_code=404,
            detail="This report has no generated content yet (no activities recorded, or it "
            "was created manually without a payload).",
        )

    filename = f"{report['code'] or 'DPR'}.pdf"

    if report["rendered_object_key"]:
        stored = await object_storage.get_object(report["rendered_object_key"])
        pdf_bytes = stored.data
    else:
        payload = report["payload"]
        if isinstance(payload, str):
            import json

            payload = json.loads(payload)
        pdf_bytes = render_dpr_pdf_bytes(
            code=report["code"],
            report_date=report["report_date"],
            project_name=report["project_name"],
            site_name=report["site_name"],
            workflow_status=report["workflow_status"],
            payload=payload,
            summary=report.get("narrative_summary"),
        )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
