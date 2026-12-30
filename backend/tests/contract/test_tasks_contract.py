"""Contract tests for tasks (TSK-01): the `tasks` module's API on Postgres.

Requires a live Postgres reachable via Settings().postgres.dsn() -- run with `pytest -m integration`.
Fixtures mirror test_schedule_contract.py.
"""

from __future__ import annotations

import asyncio
import base64
import datetime
import json
import uuid
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from mesiri.bootstrap.settings import Settings
from mesiri.domains.identity.auth_service import create_access_token
from mesiri.http.app import create_app
from mesiri.infrastructure.objectstorage.dependency import get_object_storage
from mesiri.infrastructure.objectstorage.fake import FakeObjectStorage
from mesiri.infrastructure.postgres.dependency import get_db_conn

pytestmark = pytest.mark.integration
D = datetime.timedelta(days=1)


class _Store(FakeObjectStorage):
    async def generate_presigned_url(self, key, *, expires_in_seconds=900, method="GET"):
        return f"https://files.test/{key}"


@pytest.fixture
async def test_engine():
    engine = create_async_engine(Settings().postgres.dsn(), echo=False)
    yield engine
    await engine.dispose()


def _app(test_engine: AsyncEngine, monkeypatch, modules=None):
    if modules is None:
        monkeypatch.setattr("mesiri.domains.shared.modules._database_for", lambda request: None)
    else:
        async def enabled(request, organization_id):
            return modules

        monkeypatch.setattr("mesiri.domains.shared.modules.read_enabled_modules", enabled)
    app = create_app()

    async def override_get_db_conn():
        async with test_engine.begin() as conn:
            yield conn

    app.dependency_overrides[get_db_conn] = override_get_db_conn
    app.dependency_overrides[get_object_storage] = _Store
    return app


@pytest.fixture
async def client(test_engine: AsyncEngine, monkeypatch):
    async with AsyncClient(transport=ASGITransport(app=_app(test_engine, monkeypatch)), base_url="http://testserver") as c:
        yield c


async def _exec(engine, sql: str, **params):
    async with engine.begin() as conn:
        return await conn.execute(sa.text(sql), params)


async def _org(engine) -> uuid.UUID:
    org_id = uuid.uuid4()
    await _exec(engine, "INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at, updated_at) "
                        "VALUES (:id, 'Tasks Org', 'local', 'default', 'active', now(), now())", id=org_id)
    return org_id


async def _user(engine, org_id, role: str, name: str, policy: dict | None = None) -> tuple[uuid.UUID, dict]:
    user_id = uuid.uuid4()
    await _exec(engine, "INSERT INTO users (id, organization_id, email, hashed_password, full_name, role, status, "
                        "access_policy, whatsapp_number, created_at, updated_at) VALUES (:id, :org, :email, 'hash', "
                        ":name, :role, 'active', CAST(:policy AS jsonb), :wa, now(), now())",
                id=user_id, org=org_id, email=f"{uuid.uuid4().hex[:8]}@example.com", role=role, name=name,
                policy=json.dumps(policy or {"mode": "all_projects", "projects": []}),
                wa=f"+9190{uuid.uuid4().int % 10**8:08d}")
    token = create_access_token(data={"sub": str(user_id), "org": str(org_id), "role": role})
    return user_id, {"Authorization": f"Bearer {token}"}


async def _member(engine, project_id, user_id, role: str, site_id=None) -> None:
    await _exec(engine, "INSERT INTO project_members (id, project_id, user_id, role, site_access_mode) "
                        "VALUES (gen_random_uuid(), :p, :u, :r, :mode)",
                p=project_id, u=user_id, r=role, mode="custom_sites" if site_id else "all_sites")
    if site_id:
        await _exec(engine, "INSERT INTO site_members (id, site_id, user_id) VALUES (gen_random_uuid(), :s, :u)",
                    s=site_id, u=user_id)


async def _site(engine, org_id, project_id, name: str) -> uuid.UUID:
    site_id = uuid.uuid4()
    await _exec(engine, "INSERT INTO sites (id, project_id, organization_id, name, status, created_at, updated_at) "
                        "VALUES (:id, :p, :org, :name, 'active', now(), now())", id=site_id, p=project_id, org=org_id,
                name=name)
    return site_id


@pytest.fixture
async def co(test_engine):
    """A company with one project and two sites; an admin, a PM, an engineer (Arun) and finance on it."""
    org = await _org(test_engine)
    project = uuid.uuid4()
    await _exec(test_engine, "INSERT INTO projects (id, organization_id, name, created_at, updated_at) "
                             "VALUES (:id, :org, 'Villa Kakkanad', now(), now())", id=project, org=org)
    main = await _site(test_engine, org, project, "Main building")
    annex = await _site(test_engine, org, project, "Annex")
    admin, admin_h = await _user(test_engine, org, "ADMIN", "Owner Admin")
    pm, pm_h = await _user(test_engine, org, "PROJECT_MANAGER", "Priya PM")
    arun, arun_h = await _user(test_engine, org, "SITE_ENGINEER", "Arun Kumar")
    fin, fin_h = await _user(test_engine, org, "FINANCE", "Fathima Finance")
    for uid, role in ((pm, "PROJECT_MANAGER"), (arun, "SITE_ENGINEER"), (fin, "FINANCE")):
        await _member(test_engine, project, uid, role)
    return {"org": org, "project": project, "main": main, "annex": annex, "admin": admin_h, "pm": pm_h,
            "pm_id": pm, "arun": arun_h, "arun_id": arun, "fin": fin_h}


async def _give(client, co, headers=None, **body):
    resp = await client.post("/tasks", json={"project_id": str(co["project"]), "title": "Tie steel for grid B",
                                             **body}, headers=headers or co["pm"])
    return resp


async def test_give_a_task_in_words_and_find_it(client, co):
    due = (datetime.date.today() + 3 * D).isoformat()
    resp = await _give(client, co, assignee="arun", site="main", due_date=due, priority="high")
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["ref"] == "T-1" and task["status"] == "open"
    assert task["assignee_user_id"] == str(co["arun_id"]) and task["assigned_to"] == "Arun Kumar"
    assert task["site_name"] == "Main building" and task["priority"] == "high"

    mine = (await client.get("/tasks", params={"assignee": "me"}, headers=co["arun"])).json()["items"]
    assert [t["ref"] for t in mine] == ["T-1"]
    assert (await client.get("/tasks/summary", headers=co["arun"])).json() == {
        "mine_open": 1, "mine_overdue": 0, "overdue": 0}


async def test_numbers_count_per_project_and_never_clash(client, co):
    results = await asyncio.gather(*[_give(client, co, title=f"Job {i}") for i in range(5)])
    assert all(r.status_code == 201 for r in results), [r.text for r in results]
    assert sorted(r.json()["number"] for r in results) == [1, 2, 3, 4, 5]


async def test_words_that_fit_several_or_none_return_the_choices(client, co, test_engine):
    await _user(test_engine, co["org"], "ADMIN", "Arun Das")  # org-wide admin: on every project
    several = await _give(client, co, assignee="arun")
    assert several.status_code == 422
    assert set(several.json()["detail"]["options"]) == {"Arun Kumar", "Arun Das"}
    none = await _give(client, co, site="Block Z")
    assert none.status_code == 422 and "Annex" in none.json()["detail"]["options"]


async def test_finance_cannot_give_tasks_and_links_must_be_of_the_project(client, co, test_engine):
    assert (await _give(client, co, headers=co["fin"])).status_code == 403
    other_org = await _org(test_engine)
    stranger, _ = await _user(test_engine, other_org, "SITE_ENGINEER", "Stranger")
    assert (await _give(client, co, assignee_user_id=str(stranger))).status_code == 422
    assert (await _give(client, co, site_id=str(uuid.uuid4()))).status_code == 422
    assert (await _give(client, co, expected_quantity="20")).status_code == 422  # no BOQ line


async def test_status_moves_and_history(client, co):
    task = (await _give(client, co, assignee="arun")).json()
    tid = task["id"]
    blocked = await client.post(f"/tasks/{tid}/status", json={"status": "blocked"}, headers=co["arun"])
    assert blocked.status_code == 409 and "blocking" in blocked.json()["detail"]
    assert (await client.post(f"/tasks/{tid}/status", json={"status": "blocked", "note": "no shuttering"},
                              headers=co["arun"])).json()["blocked_reason"] == "no shuttering"
    assert (await client.post(f"/tasks/{tid}/status", json={"status": "doing"}, headers=co["arun"])).status_code == 200
    done = (await client.post(f"/tasks/{tid}/status", json={"status": "done"}, headers=co["arun"])).json()
    assert done["status"] == "done" and done["done_at"] and done["blocked_reason"] is None
    again = await client.post(f"/tasks/{tid}/status", json={"status": "doing"}, headers=co["arun"])
    assert again.status_code == 409  # done -> only reopen
    # the doer never cancels; the giver does
    reopened = await client.post(f"/tasks/{tid}/status", json={"status": "open"}, headers=co["arun"])
    assert reopened.json()["done_at"] is None
    assert (await client.post(f"/tasks/{tid}/status", json={"status": "cancelled"},
                              headers=co["arun"])).status_code == 403
    assert (await client.post(f"/tasks/{tid}/status", json={"status": "cancelled"},
                              headers=co["pm"])).status_code == 200

    one = (await client.get(f"/tasks/{tid}", headers=co["pm"])).json()
    moves = [(e["from_status"], e["to_status"]) for e in one["history"] if e["kind"] == "status"]
    assert moves == [("open", "blocked"), ("blocked", "doing"), ("doing", "done"), ("done", "open"),
                     ("open", "cancelled")]
    assert one["history"][0]["kind"] == "created" and one["may"]["cancel"] is True


async def test_only_the_giver_or_a_manager_changes_details(client, co):
    tid = (await _give(client, co, assignee="arun")).json()["id"]
    assert (await client.patch(f"/tasks/{tid}", json={"title": "x"}, headers=co["arun"])).status_code == 403
    changed = await client.patch(f"/tasks/{tid}", json={"due_date": "2026-12-01", "notes": "use 12 mm"},
                                 headers=co["pm"])
    assert changed.status_code == 200 and changed.json()["due_date"] == "2026-12-01"
    history = (await client.get(f"/tasks/{tid}", headers=co["pm"])).json()["history"]
    assert history[-1]["kind"] == "changed" and history[-1]["changes"]["due_date"] == [None, "2026-12-01"]
    assert (await client.patch(f"/tasks/{tid}", json={"title": None}, headers=co["pm"])).status_code == 422


async def test_overdue_and_due_filters(client, co):
    late = (await _give(client, co, assignee="arun", due_date=(datetime.date.today() - 2 * D).isoformat())).json()
    await _give(client, co, assignee="arun", due_date=(datetime.date.today() + 20 * D).isoformat())
    overdue = (await client.get("/tasks", params={"due": "overdue", "project_id": str(co["project"])},
                                headers=co["pm"])).json()["items"]
    assert [t["id"] for t in overdue] == [late["id"]] and overdue[0]["days_late"] >= 1
    summary = (await client.get("/tasks/summary", headers=co["arun"])).json()
    assert summary["mine_open"] == 2 and summary["mine_overdue"] == 1
    # TSK-06: the sidebar counts follow the project picked; another project's tasks are not counted.
    here = (await client.get("/tasks/summary", params={"project_id": str(co["project"])}, headers=co["arun"])).json()
    assert here == summary
    elsewhere = (await client.get("/tasks/summary", params={"project_id": str(uuid.uuid4())}, headers=co["arun"])).json()
    assert elsewhere == {"mine_open": 0, "mine_overdue": 0, "overdue": 0}


async def test_a_site_limited_engineer_sees_only_their_sites_and_their_own(client, co, test_engine):
    biju, biju_h = await _user(test_engine, co["org"], "SITE_ENGINEER", "Biju", policy={
        "mode": "custom_projects", "projects": [{"projectId": str(co["project"]),
                                                 "siteAccess": {"mode": "custom_sites", "siteIds": [str(co["main"])]}}]})
    await _member(test_engine, co["project"], biju, "SITE_ENGINEER", site_id=co["main"])
    on_main = (await _give(client, co, title="Main job", site_id=str(co["main"]))).json()
    on_annex = (await _give(client, co, title="Annex job", site_id=str(co["annex"]))).json()
    his_on_annex = (await _give(client, co, title="Biju at annex", site_id=str(co["annex"]),
                                assignee_user_id=str(biju))).json()
    seen = {t["id"] for t in (await client.get("/tasks", headers=biju_h)).json()["items"]}
    assert seen == {on_main["id"], his_on_annex["id"]}
    assert (await client.get(f"/tasks/{on_annex['id']}", headers=biju_h)).status_code == 403
    assert (await _give(client, co, headers=biju_h, site_id=str(co["annex"]))).status_code == 403


async def test_another_company_never_sees_a_task(client, co, test_engine):
    tid = (await _give(client, co)).json()["id"]
    other = await _org(test_engine)
    _, other_h = await _user(test_engine, other, "ADMIN", "Other admin")
    assert (await client.get(f"/tasks/{tid}", headers=other_h)).status_code == 404
    assert (await client.get("/tasks", headers=other_h)).json()["items"] == []


async def _inbound_photo(test_engine, org_id, key: str) -> None:
    await _exec(test_engine,
                "INSERT INTO inbound_messages (id, correlation_id, sender_wa_id, message_type, raw_payload, "
                "normalized_message, dedup_key, raw_payload_captured, processing_status, organization_id, "
                "received_at, media_object_key) VALUES (:id, :c, '15555550199', 'image', '{}', '{}', :d, true, "
                "'completed', :org, now(), :key)",
                id=uuid.uuid4(), c=f"c-{uuid.uuid4().hex}", d=f"d-{uuid.uuid4().hex}", org=org_id, key=key)


async def test_done_with_a_whatsapp_photo_only_our_own(client, co, test_engine):
    tid = (await _give(client, co, assignee="arun")).json()["id"]
    ours, theirs = f"wa/{uuid.uuid4().hex}.jpg", f"wa/{uuid.uuid4().hex}.jpg"
    await _inbound_photo(test_engine, co["org"], ours)
    await _inbound_photo(test_engine, await _org(test_engine), theirs)
    refused = await client.post(f"/tasks/{tid}/status", json={"status": "done", "media_object_key": theirs,
                                                               "source": "whatsapp"}, headers=co["arun"])
    assert refused.status_code == 404
    done = await client.post(f"/tasks/{tid}/status", json={"status": "done", "media_object_key": ours,
                                                            "source": "whatsapp"}, headers=co["arun"])
    assert done.status_code == 200
    comment = await client.post(f"/tasks/{tid}/comments", json={"text": "cover blocks checked"}, headers=co["pm"])
    assert comment.status_code == 201
    history = (await client.get(f"/tasks/{tid}", headers=co["pm"])).json()["history"]
    photo = [e for e in history if e["kind"] == "status"][-1]
    assert photo["photo_url"] == f"https://files.test/{ours}" and photo["source"] == "whatsapp"
    assert history[-1]["text"] == "cover blocks checked"
    assert (await client.post(f"/tasks/{tid}/comments", json={}, headers=co["pm"])).status_code == 422


async def test_done_with_a_photo_from_the_web_and_a_pdf_in_a_comment(client, co, test_engine):
    """TSK-12: a file sent from the web is checked like an expense bill and kept under the company's own prefix."""
    tid = (await _give(client, co, assignee="arun")).json()["id"]
    jpeg = base64.b64encode(b"\xff\xd8\xff" + b"0" * 64).decode()
    pdf = base64.b64encode(b"%PDF-1.4 drawing").decode()
    lying = await client.post(f"/tasks/{tid}/status", json={"status": "done", "file": {
        "data_base64": pdf, "content_type": "image/jpeg"}}, headers=co["arun"])
    assert lying.status_code == 422 and (await client.get(f"/tasks/{tid}", headers=co["pm"])).json()["status"] == "open"
    both = await client.post(f"/tasks/{tid}/comments", json={"media_object_key": "wa/x.jpg", "file": {
        "data_base64": jpeg, "content_type": "image/jpeg"}}, headers=co["pm"])
    assert both.status_code == 422
    big = await client.post(f"/tasks/{tid}/comments", json={"file": {
        "data_base64": base64.b64encode(b"%PDF-" + b"0" * 800 * 1024).decode(), "content_type": "application/pdf"}},
        headers=co["pm"])
    assert big.status_code == 422 and "photo must be 700 KB" in big.json()["detail"]
    done = await client.post(f"/tasks/{tid}/status", json={"status": "done", "file": {
        "data_base64": jpeg, "content_type": "image/jpeg"}}, headers=co["arun"])
    assert done.status_code == 200
    only_file = await client.post(f"/tasks/{tid}/comments", json={"file": {
        "data_base64": pdf, "content_type": "application/pdf"}}, headers=co["pm"])
    assert only_file.status_code == 201
    history = (await client.get(f"/tasks/{tid}", headers=co["pm"])).json()["history"]
    closed, drawing = history[-2], history[-1]
    assert closed["to_status"] == "done" and closed["source"] == "web" and not closed["photo_is_pdf"]
    assert closed["photo_url"].startswith(f"https://files.test/org/{co['org']}/tasks/{tid}/photo-")
    assert closed["photo_url"].endswith(".jpg")
    assert drawing["kind"] == "comment" and drawing["photo_is_pdf"] and drawing["text"] is None


async def test_switched_off_the_module_refuses(test_engine, co, monkeypatch):
    app = _app(test_engine, monkeypatch, modules=["dpr", "finance"])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as off:
        resp = await off.get("/tasks", headers=co["pm"])
        assert resp.status_code == 403 and resp.json()["detail"]["code"] == "MODULE_DISABLED"
        assert (await _give(off, co)).status_code == 403


async def test_options_list_what_a_task_can_name(client, co, test_engine):
    sub = uuid.uuid4()
    await _exec(test_engine, "INSERT INTO vendors (id, organization_id, name, status, kind, created_by, created_at, "
                             "updated_at) VALUES (:id, :org, 'Ravi Bar Bending', 'active', 'subcontractor', :u, now(), now())",
                id=sub, org=co["org"], u=co["pm_id"])
    await _user(test_engine, co["org"], "ADMIN", "Anu Admin")  # org-wide: on every project, not a member row
    got = (await client.get("/tasks/options", params={"project_id": str(co["project"])}, headers=co["arun"])).json()
    assert {s["name"] for s in got["sites"]} == {"Main building", "Annex"}
    assert {"Arun Kumar", "Priya PM", "Anu Admin"} <= {p["name"] for p in got["people"]}
    assert [s["name"] for s in got["subcontractors"]] == ["Ravi Bar Bending"] and got["may_create"] is True
    fin = (await client.get("/tasks/options", params={"project_id": str(co["project"])}, headers=co["fin"])).json()
    assert fin["may_create"] is False
    assert (await client.get("/tasks/options", params={"project_id": str(uuid.uuid4())},
                             headers=co["pm"])).status_code == 404


# -- TSK-03: links and progress ------------------------------------------------------------------------------------

async def _boq_line(client, co, work: str, qty: str) -> tuple[str, str]:
    r = await client.post(f"/projects/{co['project']}/boq/sections", json={"name": "Structure"}, headers=co["admin"])
    assert r.status_code == 201, r.text
    section = r.json()["id"]
    r = await client.post(f"/projects/{co['project']}/boq/sections/{section}/lines",
                          json={"work": work, "unit": "cum", "planned_quantity": qty}, headers=co["admin"])
    assert r.status_code == 201, r.text
    body = r.json()
    lines = [ln for s in body["sections"] for ln in s["lines"]] if "sections" in body else [body]
    return section, next(ln["id"] for ln in lines if ln["work"] == work)


async def _measure(engine, co, line_id: str, qty: str, day: datetime.date, site_id) -> None:
    """A work update from site counted on a BOQ line (what WhatsApp saves)."""
    act = uuid.uuid4()
    await _exec(engine, "INSERT INTO activities (id, organization_id, project_id, site_id, activity_date, status) "
                        "VALUES (:id, :org, :p, :s, :d, 'COMPLETED')", id=act, org=co["org"], p=co["project"],
                s=site_id, d=day)
    await _exec(engine, "INSERT INTO activity_quantities (id, activity_id, unit_id, quantity, measurement_type, "
                        "planned_item_id) VALUES (gen_random_uuid(), :a, (SELECT unit_id FROM work_package_planned_items "
                        "WHERE id = :l), :q, 'ACHIEVED', :l)", a=act, l=uuid.UUID(line_id), q=qty)


async def test_progress_is_read_from_work_on_the_line_since_the_task_and_at_its_site(client, co, test_engine):
    section, line = await _boq_line(client, co, "PCC 1:4:8", "40")
    # A task's day is India's, which is already tomorrow after 18:30 UTC.
    today = datetime.datetime.now(ZoneInfo("Asia/Kolkata")).date()
    await _measure(test_engine, co, line, "5", today - 3 * D, co["main"])  # before the task: not counted
    task = (await _give(client, co, site_id=str(co["main"]), planned_item_id=line, expected_quantity="20")).json()
    assert task["work_package_id"] == section  # the line's section, filled in
    assert task["line"]["work"] == "PCC 1:4:8" and task["progress"]["done"] == "0"
    await _measure(test_engine, co, line, "6", today, co["main"])
    await _measure(test_engine, co, line, "4", today, co["annex"])  # another site: not this task's
    one = (await client.get(f"/tasks/{task['id']}", headers=co["pm"])).json()
    assert one["progress"]["done"] == "6" and one["progress"]["pct"] == 30 and one["progress"]["unit"] == "cum"
    listed = (await client.get("/tasks", params={"view": "all"}, headers=co["pm"])).json()["items"]
    assert next(t for t in listed if t["id"] == task["id"])["progress"]["done"] == "6"
    # finishing the task records nothing (D-T4): the BOQ still shows only what site recorded
    await client.post(f"/tasks/{task['id']}/status", json={"status": "done"}, headers=co["pm"])
    boq = (await client.get(f"/projects/{co['project']}/boq", headers=co["admin"])).json()
    done = next(ln for s in boq["sections"] for ln in s["lines"] if ln["id"] == line)
    assert float(done["done_quantity"]) == 15.0


async def test_a_task_from_an_issue_names_it(client, co, test_engine):
    issue = uuid.uuid4()
    await _exec(test_engine, "INSERT INTO site_issues (id, organization_id, project_id, site_id, issue_type, severity, "
                             "status, narrative, occurred_at, created_at, updated_at) VALUES (:id, :org, :p, :s, "
                             "'MATERIAL_SHORTAGE', 'HIGH', 'OPEN', 'No shuttering plates', now(), now(), now())",
                id=issue, org=co["org"], p=co["project"], s=co["main"])
    task = (await _give(client, co, title="Bring 60 plates from Annex", site_issue_id=str(issue))).json()
    assert task["issue"]["narrative"] == "No shuttering plates" and task["issue"]["status"] == "OPEN"
    opts = (await client.get("/tasks/options", params={"project_id": str(co["project"])}, headers=co["arun"])).json()
    assert "places" in opts and "lines" in opts and all("client_rate" not in ln for ln in opts["lines"])


async def test_a_boq_line_under_a_task_can_still_be_deleted(client, co):
    """0537: deleting a BOQ line a task expects a quantity of was refused by the task's check (found by the BOQ tests)."""
    _, line = await _boq_line(client, co, "Brickwork 230 mm", "30")
    task = (await _give(client, co, planned_item_id=line, expected_quantity="10")).json()
    gone = await client.delete(f"/projects/{co['project']}/boq/lines/{line}", headers=co["admin"])
    assert gone.status_code in (200, 204), gone.text
    after = (await client.get(f"/tasks/{task['id']}", headers=co["pm"])).json()
    assert after["line"] is None and after["progress"] is None and after["status"] == "open"


async def test_an_answer_sent_twice_from_the_phone_is_kept_once(client, co):
    """MOB-37: the phone sends again when the reply never arrived."""
    tid = (await _give(client, co, assignee="arun")).json()["id"]
    twice = {**co["arun"], "Idempotency-Key": uuid.uuid4().hex}
    codes = [(await client.post(f"/tasks/{tid}/comments", json={"text": "Tiles are short"}, headers=twice)).status_code
             for _ in range(2)]
    history = (await client.get(f"/tasks/{tid}", headers=co["arun"])).json()["history"]
    assert codes == [201, 200] and [e["text"] for e in history].count("Tiles are short") == 1


async def test_the_tasks_i_gave_to_others(client, co):
    """MOB-38: what I gave and is still open; not my own, not what others gave, not what is done."""
    async def given(who):
        return {t["id"] for t in (await client.get("/tasks?given_by=me", headers=co[who])).json()["items"]}

    to_arun = (await _give(client, co, assignee="arun")).json()["id"]
    own = (await _give(client, co, assignee="pm")).json()["id"]
    done = (await _give(client, co, assignee="arun")).json()["id"]
    assert (await client.post(f"/tasks/{done}/status", json={"status": "done"}, headers=co["arun"])).status_code == 200
    mine = await given("pm")
    assert to_arun in mine and own not in mine and done not in mine
    assert to_arun not in await given("arun")
