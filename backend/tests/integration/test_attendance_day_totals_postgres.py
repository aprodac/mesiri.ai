"""WA-287 (live check of WA-283, 13 Nov 2026, Mesiri Test Builders): "How many workers at Main Block today?" looked up
`GET /labour/attendance`, which lists each report as sent (16 in the morning: 6 masons, 8 helpers, 2 carpenters; then
4 masons and 6 helpers after a correction), and the model took the newest: 10. The Today page counts 12: a later report
replaces only the same trades, so the morning's 2 carpenters still count.

Fix: the list also gives ``day_totals``, per site and day, by the Today page's own rule. This test holds that the two
agree on a real Postgres, and that a corrected report, a voided one and another site do not leak into a total."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import text

from mesiri.application.organizations.create_company import NewCompany, create_company
from mesiri.authorization.context import AuthorizationContext, ProjectAccessScope, SiteAccessScope
from mesiri.domains.dpr.router import list_site_days
from mesiri.domains.workforce.router import list_attendance

from .test_live_questions_postgres import NOW, conn  # noqa: F401 -- the shared fixture

pytestmark = pytest.mark.integration
DAY = NOW.date()


async def _report(conn, made, site, lines, *, minutes, corrects=None, voided=False):  # noqa: F811
    rid = uuid.uuid4()
    await conn.execute(text(
        "INSERT INTO labour_attendance_reports (id, organization_id, project_id, site_id, occurred_date, recorded_via, "
        "created_at, created_by, corrects_report_id, voided_at) VALUES (:id, :org, :p, :s, :d, 'whatsapp_text', :at, :u, "
        ":c, :v)"),
        {"id": rid, "org": made.organization_id, "p": made.project_id, "s": site, "d": DAY,
         "at": NOW + dt.timedelta(minutes=minutes), "u": made.owner_user_id, "c": corrects,
         "v": NOW if voided else None})
    for trade, heads in lines:
        await conn.execute(text(
            "INSERT INTO labour_attendance_lines (id, report_id, trade, headcount) VALUES (gen_random_uuid(), :r, :t, :h)"),
            {"r": rid, "t": trade, "h": heads})
    return rid


def _auth(made, sites=None):
    project = ProjectAccessScope(mode="all_projects", project_ids=set())
    scope = SiteAccessScope(mode="all_sites", site_ids=set()) if sites is None else SiteAccessScope(
        mode="custom_sites", site_ids=set(sites))
    return AuthorizationContext(user_id=made.owner_user_id, organization_id=made.organization_id, role="ADMIN",
                                status="active", access_policy={},  # type: ignore[arg-type]
                                project_scope=project, site_scopes={made.project_id: scope})


async def _list(conn, auth, **kw):  # noqa: F811
    return await list_attendance(project_id=None, site_id=kw.get("site_id"), date_from=DAY, date_to=DAY, limit=50,
                                 offset=0, auth_context=auth, conn=conn)


async def test_the_reported_day_counts_twelve_as_the_today_page_does(conn) -> None:  # noqa: F811
    made = await create_company(conn, NewCompany(
        name="Day Total Builders", owner_name="Ravi Kumar", owner_phone="+919876500287", project_name="Live Check",
        site_names=("Main Block", "Site B"), auto_dpr=False), now=NOW)
    main, other = made.sites[0].site_id, made.sites[1].site_id
    await _report(conn, made, main, [("mason", 6), ("helper", 8), ("carpenter", 2)], minutes=0)
    first_pm = await _report(conn, made, main, [("mason", 5), ("helper", 6)], minutes=60)
    await _report(conn, made, main, [("mason", 4), ("helper", 6)], minutes=61, corrects=first_pm)  # "alla, 4 mason"
    await _report(conn, made, main, [("mason", 40)], minutes=62, voided=True)  # taken back: never counts
    await _report(conn, made, other, [("mason", 3)], minutes=5)

    auth = _auth(made)
    got = await _list(conn, auth, site_id=main)
    (day,) = got["day_totals"]
    assert day["workers"] == 12
    assert sorted((t["trade"], t["workers"]) for t in day["trades"]) == [("carpenter", 2), ("helper", 6), ("mason", 4)]
    # The reports themselves are still listed as sent (the audit view), so the total cannot be read off them.
    assert sorted(i["total_headcount"] for i in got["items"]) != [12]

    today = await list_site_days(report_date=DAY, project_id=None, auth_context=auth, conn=conn)
    workers = {str(s["site_id"]): s["workers"] for s in today["items"]}
    assert workers[str(main)] == day["workers"]  # the Today page and the attendance list agree
    every = await _list(conn, auth)
    assert {(str(d["site_id"]), d["workers"]) for d in every["day_totals"]} == {(str(main), 12), (str(other), 3)}


async def test_guard_a_person_limited_to_one_site_sees_only_its_total(conn) -> None:  # noqa: F811
    made = await create_company(conn, NewCompany(
        name="Scoped Builders", owner_name="Anu", owner_phone="+919876500288", project_name="Live Check",
        site_names=("Main Block", "Site B"), auto_dpr=False), now=NOW)
    main, other = made.sites[0].site_id, made.sites[1].site_id
    await _report(conn, made, main, [("mason", 6)], minutes=0)
    await _report(conn, made, other, [("helper", 9)], minutes=1)
    got = await _list(conn, _auth(made, sites=[other]))
    assert [(str(d["site_id"]), d["workers"]) for d in got["day_totals"]] == [(str(other), 9)]


async def test_with_lines_gives_each_reports_lines_and_hides_another_sites(conn) -> None:  # noqa: F811
    """UX-109: the Labour page asked for every report on its own (up to 86 requests). ``with_lines`` gives them with the
    list, and only for the reports the person may open: a line carries a name and a wage."""
    made = await create_company(conn, NewCompany(
        name="Lines Builders", owner_name="Ravi Kumar", owner_phone="+919876500289", project_name="Live Check",
        site_names=("Main Block", "Annex")))
    sites = (await conn.execute(text("SELECT id FROM sites WHERE project_id = :p ORDER BY name"),
                                {"p": made.project_id})).scalars().all()
    a = await _report(conn, made, sites[0], [("mason", 4), ("helper", 6)], minutes=0)
    b = await _report(conn, made, sites[1], [("carpenter", 2)], minutes=5)

    async def lines(auth, **kw):
        out = await list_attendance(project_id=None, site_id=None, date_from=DAY, date_to=DAY, limit=50, offset=0,
                                    auth_context=auth, conn=conn, **kw)
        return out["lines"] and {k: sorted((x["trade"], x["headcount"]) for x in v) for k, v in out["lines"].items()}

    assert await lines(_auth(made)) is None                                                    # only when asked for
    assert await lines(_auth(made), with_lines=True) == {a: [("helper", 6), ("mason", 4)], b: [("carpenter", 2)]}
    assert await lines(_auth(made, sites=[sites[0]]), with_lines=True) == {a: [("helper", 6), ("mason", 4)]}


async def test_the_list_says_when_each_report_was_sent(conn) -> None:  # noqa: F811
    """MOB-16: the app's attendance form corrects the day's latest report, so the list must say which one that is (its
    order is by day only)."""
    from mesiri.domains.workforce.router import LabourAttendanceReportsListResponse

    made = await create_company(conn, NewCompany(
        name="Latest Builders", owner_name="Ravi Kumar", owner_phone="+919876500290", project_name="Live Check",
        site_names=("Main Block",), auto_dpr=False), now=NOW)
    site = made.sites[0].site_id
    noon = await _report(conn, made, site, [("mason", 4)], minutes=240)
    await _report(conn, made, site, [("mason", 6), ("helper", 8)], minutes=0)
    sent = LabourAttendanceReportsListResponse(**await _list(conn, _auth(made), site_id=site)).items
    assert max(sent, key=lambda r: r.created_at).id == noon


async def _person(conn, rid, name, trade, status, wage=800):  # noqa: F811
    await conn.execute(text(
        "INSERT INTO labour_attendance_lines (id, report_id, worker_name, trade, headcount, daily_wage, attendance_status) "
        "VALUES (gen_random_uuid(), :r, :n, :t, 1, :w, :s)"), {"r": rid, "n": name, "t": trade, "w": wage, "s": status})


async def test_someone_marked_absent_is_on_no_count_of_the_day(conn) -> None:  # noqa: F811
    """MOB-23: with one present and one absent, the Today page, the attendance list and the DPR said 2 workers."""
    from mesiri.infrastructure.postgres.repositories.dpr import PostgresDprRepository

    made = await create_company(conn, NewCompany(
        name="Absent Builders", owner_name="Ravi Kumar", owner_phone="+919876500291", project_name="Live Check",
        site_names=("Main Block", "Annex"), auto_dpr=False), now=NOW)
    main, annex = made.sites[0].site_id, made.sites[1].site_id
    morning = await _report(conn, made, main, [], minutes=0)
    for name, trade, status in (("Ravi", "mason", "present"), ("Anu", "helper", "absent"), ("Biju", "mason", "half_day"),
                                ("Suni", "mason", "present")):
        await _person(conn, morning, name, trade, status)
    # Told again at noon: Suni went home and was never there. The later line still replaces the morning's "present".
    noon = await _report(conn, made, main, [], minutes=240)
    await _person(conn, noon, "Suni", "mason", "absent")
    nobody = await _report(conn, made, annex, [], minutes=5)
    await _person(conn, nobody, "Joy", "mason", "absent")

    auth = _auth(made)
    totals = {str(d["site_id"]): d for d in (await _list(conn, auth))["day_totals"]}
    assert (totals[str(main)]["workers"], totals[str(main)]["trades"]) == (2, [{"trade": "mason", "workers": 2}])
    assert (totals[str(annex)]["workers"], totals[str(annex)]["trades"]) == (0, [])

    today = await list_site_days(report_date=DAY, project_id=None, auth_context=auth, conn=conn)
    days = {str(s["site_id"]): s for s in today["items"]}
    assert (days[str(main)]["workers"], days[str(main)]["absent"]) == (2, 2)
    # Nobody came, and the site still told us so.
    assert (days[str(annex)]["workers"], days[str(annex)]["absent"]) == (0, 1)
    assert days[str(annex)]["last_update_at"] is not None

    payload, _, items = await PostgresDprRepository(conn).assemble_site_day_with_drafts(
        organization_id=made.organization_id, project_id=made.project_id, site_id=main, report_date=DAY)
    assert (payload["labour"]["headcount"], payload["labour"]["absent_count"]) == (2, 2)
    assert "Anu" not in str(payload["labour"])

    # The WhatsApp assistant's own readings of the same day.
    from contextlib import asynccontextmanager

    from runtime.day_facts import read_site_history
    from runtime.labour_query_service import LabourQueryService
    from runtime.workforce_query import PostgresWorkforceQueryService

    class Db:
        @asynccontextmanager
        async def transaction(self):
            yield conn

    class NoWork:
        async def work(self, **_):
            return []

    org, day = str(made.organization_id), DAY
    said = await LabourQueryService(Db()).summarize_attendance(
        organization_id=org, project_id=str(made.project_id), site_id=str(main), start_date=day, end_date=day)
    assert (said["headcount"], sorted(said["named"]), said["total_cost"]) == (2, ["Biju", "Ravi"], "1200.00")  # Biju's half day: half of 800
    before = await PostgresWorkforceQueryService(Db()).find_existing_report_for_day(
        organization_id=org, project_id=str(made.project_id), site_id=str(main), occurred_date=str(day))
    assert (before["line_count"], before["total_headcount"], before["total_cost"]) == (1, 0, "0")
    # The same reading of a report with half a day in it (MOB-27).
    half = await _report(conn, made, main, [], minutes=300)
    await _person(conn, half, "Biju", "mason", "half_day")
    before = await PostgresWorkforceQueryService(Db()).find_existing_report_for_day(
        organization_id=org, project_id=str(made.project_id), site_id=str(main), occurred_date=str(day))
    assert (before["total_headcount"], before["total_cost"]) == (1, "400.00")
    history = await read_site_history(Db(), NoWork(), organization_id=org, site_id=main, day=day + dt.timedelta(days=1))
    assert history.labour_days == (2,)
