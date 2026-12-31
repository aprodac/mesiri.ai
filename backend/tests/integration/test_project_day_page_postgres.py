"""WEB-05: what the project DPR page reads, against a real Postgres
(integration): each site's day, the project DPR as it would go out now
(a preview that writes nothing) and as it was sent, its versions, and who
may see it. Each test runs in a transaction that is rolled back.
"""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from mesiri.application.organizations.create_company import NewCompany, create_company
from mesiri.application.projects import auto_dpr
from mesiri.authorization.context import (
    AuthorizationContext,
    ProjectAccessScope,
    SiteAccessScope,
)
from mesiri.domains.dpr import router as dpr_router
from mesiri.infrastructure.postgres.repositories.dpr import PostgresDprRepository

pytestmark = pytest.mark.integration

DAY = dt.date(2026, 10, 16)
EVENING_UTC = dt.datetime(2026, 10, 16, 13, 30, tzinfo=dt.UTC)


@pytest.fixture
async def conn():
    from sqlalchemy.ext.asyncio import create_async_engine

    from mesiri.bootstrap.settings import Settings

    engine = create_async_engine(Settings().postgres.dsn())
    async with engine.connect() as connection:
        tx = await connection.begin()
        yield connection
        await tx.rollback()
    await engine.dispose()


def _auth(created, *, project_ids: set[uuid.UUID] | None = None) -> AuthorizationContext:
    """Org-wide by default; `project_ids` = a member limited to those projects."""
    if project_ids is None:
        project_scope = ProjectAccessScope(mode="all_projects", project_ids=set())
    else:
        project_scope = ProjectAccessScope(mode="custom_projects", project_ids=project_ids)
    return AuthorizationContext(
        user_id=created.owner_user_id,
        organization_id=created.organization_id,
        role="ADMIN",
        status="active",
        access_policy={},  # type: ignore[arg-type]
        project_scope=project_scope,
        site_scopes={created.project_id: SiteAccessScope(mode="all_sites", site_ids=set())},
    )


async def _project(conn, phone: str):
    """Two sites: Block A logged work and 8 masons and was confirmed by the engineer;
    Block B logged 3 helpers but nobody confirmed it."""
    created = await create_company(
        conn,
        NewCompany(
            name=f"Roll-up Builders {phone[-4:]}",
            owner_name="Suresh",
            owner_phone=phone,
            project_name="Green Towers",
            site_names=("Block A", "Block B"),
            auto_dpr=True,
        ),
        now=EVENING_UTC,
    )
    org, project, by = created.organization_id, created.project_id, created.owner_user_id
    sites = {
        row["name"]: row["id"]
        for row in (
            await conn.execute(
                text("SELECT id, name FROM sites WHERE project_id = :p"), {"p": project}
            )
        ).mappings()
    }
    for name, trade, count in (("Block A", "mason", 8), ("Block B", "helper", 3)):
        report = uuid.uuid4()
        await conn.execute(
            text(
                "INSERT INTO labour_attendance_reports (id, organization_id, project_id,"
                " site_id, occurred_date, recorded_via, created_by)"
                " VALUES (:id, :org, :project, :site, :day, 'whatsapp_text', :by)"
            ),
            {"id": report, "org": org, "project": project, "site": sites[name], "day": DAY,
             "by": by},
        )
        await conn.execute(
            text(
                "INSERT INTO labour_attendance_lines (id, report_id, trade, headcount)"
                " VALUES (gen_random_uuid(), :report, :trade, :count)"
            ),
            {"report": report, "trade": trade, "count": count},
        )
    await conn.execute(
        text(
            "INSERT INTO activities (id, organization_id, project_id, site_id, activity_date,"
            " work_type, narrative) VALUES (gen_random_uuid(), :org, :project, :site, :day,"
            " 'plastering', 'wall 2')"
        ),
        {"org": org, "project": project, "site": sites["Block A"], "day": DAY},
    )
    await auto_dpr.generate_project_dpr(
        conn, organization_id=org, project_id=project, report_date=DAY
    )
    repo = PostgresDprRepository(conn)
    block_a = await repo.find_site_report(
        organization_id=org, project_id=project, site_id=sites["Block A"], report_date=DAY
    )
    assert await repo.approve_report(org, by, block_a["id"], None)
    return created, sites


async def _report_rows(conn, project_id) -> tuple[int, int]:
    """Reports and versions on record for the project: a preview adds neither."""
    row = (
        await conn.execute(
            text(
                "SELECT count(DISTINCT dr.id), count(v.id) FROM daily_reports dr"
                " LEFT JOIN daily_report_versions v ON v.daily_report_id = dr.id"
                " WHERE dr.project_id = :p"
            ),
            {"p": project_id},
        )
    ).one()
    return int(row[0]), int(row[1])


async def test_before_sending_the_page_previews_the_rollup_and_writes_nothing(conn) -> None:
    created, _ = await _project(conn, "9876500051")
    reports_before = await _report_rows(conn, created.project_id)

    day = await dpr_router.get_project_day(
        created.project_id, report_date=DAY, auth_context=_auth(created), conn=conn
    )

    assert day["report_source"] == "preview"
    assert day["project"]["project_name"] == "Green Towers"
    assert day["project"]["sent"] is False
    by_site = {s["site_name"]: s for s in day["report"]["sites"]}
    # 7 Nov 2026: the unconfirmed site is in the DPR too, from its saved
    # entries (it used to be "not reported" until the engineer confirmed it).
    assert by_site["Block A"]["reported"] is True
    assert by_site["Block A"]["headcount"] == 8
    assert by_site["Block B"]["reported"] is True
    assert by_site["Block B"]["headcount"] == 3
    assert day["report"]["labour"]["headcount"] == 8 + 3
    assert (day["report"]["reported_site_count"], day["report"]["total_site_count"]) == (2, 2)
    # Every site's live day is listed, confirmed or not.
    live = {s["site_name"]: s for s in day["sites"]}
    assert live["Block A"]["status"] == "approved"
    assert live["Block B"]["workers"] == 3
    # The cutoff's draft roll-up is not offered: its PDF never goes out.
    assert day["versions"] == []
    assert await _report_rows(conn, created.project_id) == reports_before


async def test_once_sent_the_page_shows_the_dpr_as_it_went_out(conn) -> None:
    created, _ = await _project(conn, "9876500052")
    sent = await auto_dpr.finalize_project_dpr(
        conn,
        organization_id=created.organization_id,
        project_id=created.project_id,
        report_date=DAY,
    )
    await auto_dpr.mark_project_dpr_sent(
        conn,
        project_id=created.project_id,
        report_date=DAY,
        daily_report_id=sent["daily_report_id"],
    )

    day = await dpr_router.get_project_day(
        created.project_id, report_date=DAY, auth_context=_auth(created), conn=conn
    )

    assert day["report_source"] == "sent"
    assert day["project"]["sent"] is True
    assert day["project"]["project_report_status"] == "published"
    assert day["report"]["level"] == "PROJECT"
    # Block A confirmed (8) + Block B's saved but unconfirmed 3 (7 Nov 2026).
    assert day["report"]["labour"]["headcount"] == 8 + 3
    # Only what went out: the cutoff's unapproved draft (version 1) is left off.
    assert [v["version_no"] for v in day["versions"]] == [2]
    assert day["versions"][0]["is_current"] is True


async def _send(conn, created, *, again: bool = False):
    target = await auto_dpr.finalize_project_dpr(
        conn, organization_id=created.organization_id, project_id=created.project_id, report_date=DAY, again=again
    )
    await auto_dpr.mark_project_dpr_sent(
        conn, project_id=created.project_id, report_date=DAY, daily_report_id=target["daily_report_id"]
    )
    return target


async def _new(conn, created) -> bool:
    return await auto_dpr.new_since_sent(
        conn, organization_id=created.organization_id, project_id=created.project_id, report_date=DAY
    )


async def _more_labour(conn, created, site_id, *, trade: str, count: int) -> None:
    report = uuid.uuid4()
    await conn.execute(
        text(
            "INSERT INTO labour_attendance_reports (id, organization_id, project_id, site_id, occurred_date,"
            " recorded_via, created_by, created_at)"
            " VALUES (:id, :org, :project, :site, :day, 'whatsapp_text', :by, now() + interval '1 hour')"
        ),
        {"id": report, "org": created.organization_id, "project": created.project_id, "site": site_id,
         "day": DAY, "by": created.owner_user_id},
    )
    await conn.execute(
        text(
            "INSERT INTO labour_attendance_lines (id, report_id, trade, headcount)"
            " VALUES (gen_random_uuid(), :report, :trade, :count)"
        ),
        {"report": report, "trade": trade, "count": count},
    )


@pytest.mark.parametrize("late_step_first", [True, False])
async def test_a_sent_report_goes_again_with_what_was_saved_after_it(conn, late_step_first) -> None:
    """WA-279 (Ilan, 12 Nov: "no need such rule of dpr only once")."""
    from mesiri.application.dpr import late_entries

    created, sites = await _project(conn, "9876500056")
    first = await _send(conn, created)
    assert await _new(conn, created) is False  # nothing new: Send now is refused
    noon = dt.datetime.combine(DAY, dt.time(6, 30), tzinfo=dt.UTC)
    with pytest.raises(ValueError):
        await auto_dpr.request_project_dpr_send(
            conn, organization_id=created.organization_id, project_id=created.project_id, now_utc=noon
        )

    # The confirmed site and the one nobody confirmed both got more people.
    await _more_labour(conn, created, sites["Block A"], trade="carpenter", count=2)
    await _more_labour(conn, created, sites["Block B"], trade="mason", count=4)
    if late_step_first:
        await late_entries.process_late_entries(conn, today=DAY)
    assert await _new(conn, created) is True

    def mine(due):
        return [d for d in due if d["id"] == created.project_id]

    # It never goes again by itself, only when a person asks.
    assert mine(await auto_dpr.due_project_sends(conn, now_utc=noon + dt.timedelta(hours=10))) == []
    assert await auto_dpr.request_project_dpr_send(
        conn, organization_id=created.organization_id, project_id=created.project_id, now_utc=noon
    ) == DAY
    due = mine(await auto_dpr.due_project_sends(conn, now_utc=noon))
    assert [(d["again"], d["reason"]) for d in due] == [(True, "requested")]

    again = await _send(conn, created, again=True)
    assert again == first  # the same report, a new version
    day = await dpr_router.get_project_day(
        created.project_id, report_date=DAY, auth_context=_auth(created), conn=conn
    )
    assert day["report"]["labour"]["headcount"] == 8 + 3 + 2 + 4
    assert day["report_source"] == "sent"
    assert len(day["versions"]) == 2 and sum(v["is_current"] for v in day["versions"]) == 1
    assert await _new(conn, created) is False
    assert mine(await auto_dpr.due_project_sends(conn, now_utc=noon)) == []
    # Its late entries went out in their own day's report: the next one does not list them.
    if late_step_first:
        waiting = await conn.execute(
            text("SELECT count(*) FROM late_entries WHERE project_id = :p AND shown_in_report_id IS NULL"),
            {"p": created.project_id},
        )
        assert waiting.scalar() == 0


async def test_a_single_site_projects_report_goes_again(conn) -> None:
    from mesiri.application.dpr import late_entries

    created, sites = await _project(conn, "9876500057")
    await conn.execute(text("UPDATE sites SET status = 'archived' WHERE id = :id"), {"id": sites["Block B"]})
    first = await _send(conn, created)
    assert first["level"] == "SITE"
    assert await _new(conn, created) is False
    await _more_labour(conn, created, sites["Block A"], trade="carpenter", count=2)
    await late_entries.process_late_entries(conn, today=DAY)
    assert await _new(conn, created) is True
    assert await _send(conn, created, again=True) == first
    report = await PostgresDprRepository(conn).get_report_for_pdf(
        organization_id=created.organization_id, report_id=first["daily_report_id"]
    )
    assert report["payload"]["labour"]["headcount"] == 8 + 2
    assert await _new(conn, created) is False


async def test_a_member_without_the_project_gets_not_found(conn) -> None:
    created, _ = await _project(conn, "9876500053")

    with pytest.raises(HTTPException) as denied:
        await dpr_router.get_project_day(
            created.project_id,
            report_date=DAY,
            auth_context=_auth(created, project_ids={uuid.uuid4()}),
            conn=conn,
        )
    assert denied.value.status_code == 404

    with pytest.raises(HTTPException) as missing:
        await dpr_router.get_project_day(
            uuid.uuid4(), report_date=DAY, auth_context=_auth(created), conn=conn
        )
    assert missing.value.status_code == 404


# --- WEB-06: the Daily Reports history -------------------------------------


async def test_history_lists_each_report_once_with_its_figures(conn) -> None:
    created, _ = await _project(conn, "9876500054")
    # A second user in the company: the old query listed every report once
    # per user.
    await conn.execute(
        text(
            "INSERT INTO users (id, organization_id, email, hashed_password, full_name, role,"
            " status, created_at) VALUES (gen_random_uuid(), :org, :email, 'x', 'Ravi',"
            " 'SITE_ENGINEER', 'active', now())"
        ),
        {"org": created.organization_id, "email": f"{uuid.uuid4()}@example.test"},
    )

    history = await dpr_router.list_daily_reports(
        project_id=created.project_id,
        site_id=None,
        status=None,
        level=None,
        category=None,
        date_from=DAY,
        date_to=DAY,
        limit=50,
        offset=0,
        auth_context=_auth(created),
        conn=conn,
    )

    rows = {(r["level"], r["site_name"]): r for r in history["items"]}
    assert history["total"] == len(history["items"]) == 3  # project + 2 sites
    block_a = rows[("site", "Block A")]
    assert block_a["workflow_status"] == "approved"
    assert (block_a["workers"], block_a["work_items"]) == (8, 1)
    assert block_a["approved_by"] == "Suresh"
    assert block_a["approved_at"] is not None
    # Block B logged labour only: no version yet, so no figures to show.
    assert rows[("site", "Block B")]["version_no"] is None
    assert rows[("project", None)]["total_sites"] == 2

    sites_only = await dpr_router.list_daily_reports(
        project_id=created.project_id,
        site_id=None,
        status="approved",
        level="site",
        category=None,
        date_from=None,
        date_to=None,
        limit=50,
        offset=0,
        auth_context=_auth(created),
        conn=conn,
    )
    assert [(r["level"], r["site_name"]) for r in sites_only["items"]] == [("site", "Block A")]


# --- BE-41: a site that sent only labour ------------------------------------


async def test_a_labour_only_site_confirmed_is_in_the_project_dpr(conn) -> None:
    """Block B sent only labour, so the cutoff built it no version. Confirming
    it must freeze one, so the sent DPR keeps the confirmed figures (before
    7 Nov the project DPR also showed it "Not reported" without one)."""
    created, sites = await _project(conn, "9876500055")
    repo = PostgresDprRepository(conn)
    block_b = await repo.find_site_report(
        organization_id=created.organization_id,
        project_id=created.project_id,
        site_id=sites["Block B"],
        report_date=DAY,
    )
    before = (
        await conn.execute(
            text("SELECT current_version_id FROM daily_reports WHERE id = :id"),
            {"id": block_b["id"]},
        )
    ).scalar_one()
    assert before is None

    assert await repo.approve_report(
        created.organization_id, created.owner_user_id, block_b["id"], None
    )

    day = await dpr_router.get_project_day(
        created.project_id, report_date=DAY, auth_context=_auth(created), conn=conn
    )
    by_site = {s["site_name"]: s for s in day["report"]["sites"]}
    assert by_site["Block B"]["reported"] is True
    assert by_site["Block B"]["headcount"] == 3
    assert day["report"]["labour"]["headcount"] == 8 + 3
    versions = await repo.list_versions(
        organization_id=created.organization_id, report_id=block_b["id"]
    )
    assert [(v["version_no"], v["is_current"]) for v in versions] == [(1, True)]
    assert versions[0]["approved_by"] == "Suresh"
