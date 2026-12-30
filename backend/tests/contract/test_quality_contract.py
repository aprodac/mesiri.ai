"""Contract tests for quality (QC-01): checks before key work, cube tests and snags on Postgres.

Requires a live Postgres reachable via Settings().postgres.dsn() -- run with `pytest -m integration`.
Fixtures mirror test_tasks_contract.py.
"""

from __future__ import annotations

import base64
import datetime
import json
import uuid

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
                        "VALUES (:id, 'Quality Org', 'local', 'default', 'active', now(), now())", id=org_id)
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


PNG = {"content_type": "image/png", "data_base64": base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()}


async def _start(client, co, headers=None, **body):
    return await client.post("/quality/checks", json={"project_id": str(co["project"]), "checklist": "column",
                                                      "site_id": str(co["main"]), **body}, headers=headers or co["arun"])


async def test_a_check_is_answered_put_right_passed_and_locked(client, co):
    check = (await _start(client, co, points=["Anchor bolts in place"])).json()
    assert check["ref"] == "Q-1" and check["state"] == "open" and check["site_name"] == "Main building"
    assert check["items"][-1]["text"] == "Anchor bolts in place"
    url, last = f"/quality/checks/{check['id']}", check["points"] - 1

    for n in range(last):
        assert (await client.post(f"{url}/points/{n}", json={"answer": "ok"}, headers=co["arun"])).status_code == 200
    bad = (await client.post(f"{url}/points/{last}", json={"answer": "not_ok", "note": "2 missing", "file": PNG},
                             headers=co["arun"])).json()
    assert bad["state"] == "not_ok" and bad["items"][last]["note"] == "2 missing"
    assert bad["items"][last]["photo_url"].startswith(f"https://files.test/org/{co['org']}/quality/")
    refused = await client.post(f"{url}/pass", headers=co["arun"])
    assert refused.status_code == 409 and "not OK" in refused.json()["detail"]

    fixed = (await client.post(f"{url}/points/{last}", json={"answer": "ok"}, headers=co["pm"])).json()
    point = fixed["items"][last]
    assert fixed["state"] == "ready" and point["was_not_ok"] and point["note"] == "2 missing" and point["photo_url"]
    assert point["by"] == "Priya PM"
    passed = (await client.post(f"{url}/pass", headers=co["pm"])).json()
    assert passed["state"] == "passed" and passed["passed_by_name"] == "Priya PM"
    for resp in (await client.post(f"{url}/points/0", json={"answer": "not_ok"}, headers=co["pm"]),
                 await client.post(f"{url}/points", json={"text": "late one"}, headers=co["pm"]),
                 await client.delete(url, headers=co["admin"])):
        assert resp.status_code == 409, resp.text


async def test_who_may_check_and_what_a_check_may_name(client, co, test_engine):
    assert (await _start(client, co, headers=co["fin"])).status_code == 403
    assert (await _start(client, co, checklist="own")).status_code == 422
    assert (await _start(client, co, site_id=str(uuid.uuid4()))).status_code == 422
    own = await _start(client, co, checklist="own", title="Lift pit", points=["Pit dry"])
    assert own.status_code == 201 and own.json()["points"] == 1

    # someone kept to the Annex does not see, answer or start a check on the main building
    biju, biju_h = await _user(test_engine, co["org"], "SITE_ENGINEER", "Biju", policy={
        "mode": "custom_projects", "projects": [{"projectId": str(co["project"]),
                                                 "siteAccess": {"mode": "custom_sites", "siteIds": [str(co["annex"])]}}]})
    await _member(test_engine, co["project"], biju, "SITE_ENGINEER", site_id=co["annex"])
    url = f"/quality/checks/{own.json()['id']}"
    assert (await client.get("/quality/checks", headers=biju_h)).json()["items"] == []
    assert (await client.get(url, headers=biju_h)).status_code == 404
    assert (await client.post(f"{url}/points/0", json={"answer": "ok"}, headers=biju_h)).status_code == 404
    assert (await _start(client, co, headers=biju_h)).status_code == 403
    # no site said: the only one they see
    assert (await _start(client, co, headers=biju_h, site_id=None)).json()["site_name"] == "Annex"

    # another company sees nothing of it
    other = await _org(test_engine)
    _, stranger = await _user(test_engine, other, "ADMIN", "Stranger")
    assert (await client.get(url, headers=stranger)).status_code == 404
    assert (await client.get("/quality/checks", headers=stranger)).json()["items"] == []
    assert (await _start(client, co, headers=stranger)).status_code == 404


async def test_cubes_from_casting_to_the_28_day_result(client, co, test_engine):
    from mesiri.application.dpr.project_day import company_today

    async with test_engine.connect() as conn:
        today = await company_today(conn, co["org"])
    base = {"project_id": str(co["project"]), "title": "First floor slab", "grade": 25, "site_id": str(co["main"])}
    ahead = await client.post("/quality/cubes", json={**base, "cast_on": (today + D).isoformat()}, headers=co["arun"])
    assert ahead.status_code == 422
    cube = (await client.post("/quality/cubes", json={**base, "cast_on": (today - 7 * D).isoformat()},
                              headers=co["arun"])).json()
    assert cube["state"] == "due" and cube["due_age"] == 7
    url = f"/quality/cubes/{cube['id']}"
    assert (await client.post(f"{url}/result", json={"age": 28, "strength": "30"}, headers=co["arun"])).status_code == 422
    assert (await client.post(f"{url}/result", json={"age": 7, "strength": "15"}, headers=co["fin"])).status_code == 403
    early = (await client.post(f"{url}/result", json={"age": 7, "strength": "15.50", "file": PNG}, headers=co["arun"])).json()
    assert early["state"] == "early_low" and early["strength_7"] == "15.5" and early["report_7_url"]
    # corrected: the report stays; taken off: it goes with the result
    better = (await client.post(f"{url}/result", json={"age": 7, "strength": "18"}, headers=co["arun"])).json()
    assert better["state"] == "waiting" and better["report_7_url"]
    assert (await client.delete(url, headers=co["admin"])).status_code == 409
    off = (await client.post(f"{url}/result", json={"age": 7, "strength": None}, headers=co["arun"])).json()
    assert off["state"] == "due" and off["report_7_url"] is None
    assert (await client.delete(url, headers=co["fin"])).status_code == 403
    assert (await client.delete(url, headers=co["arun"])).status_code == 200


async def test_a_cube_test_falling_due_is_said_once_to_the_people_of_that_site(client, co, test_engine):
    from mesiri.domains.quality.reminders import RULE, queue_cube_reminders

    today = datetime.date.today()
    biju, _ = await _user(test_engine, co["org"], "SITE_ENGINEER", "Biju")
    await _member(test_engine, co["project"], biju, "SITE_ENGINEER", site_id=co["annex"])
    await client.post("/quality/cubes", json={"project_id": str(co["project"]), "title": "Slab", "grade": 25,
                      "site_id": str(co["main"]), "cast_on": (today - 8 * D).isoformat()}, headers=co["pm"])
    async with test_engine.begin() as conn:
        await conn.execute(sa.text("UPDATE users SET reply_language = 'english' WHERE id = :u"), {"u": co["pm_id"]})
        assert await queue_cube_reminders(conn, co["org"], today) == 2
        assert await queue_cube_reminders(conn, co["org"], today + D) == 0
    rows = (await _exec_read(test_engine, "SELECT recipient_user_id, payload ->> 'message' AS m FROM notifications "
                                          "WHERE organization_id = :o AND rule_key = :r", o=co["org"], r=RULE))
    assert {r.recipient_user_id for r in rows} == {co["pm_id"], co["arun_id"]}
    said = {r.recipient_user_id: r.m for r in rows}  # ST-15: each in their language, none chosen is Manglish
    assert "7-day cube test due since" in said[co["pm_id"]] and "cheyyendathaayirunnu" in said[co["arun_id"]]


async def _exec_read(engine, sql, **params):
    async with engine.connect() as conn:
        return (await conn.execute(sa.text(sql), params)).all()


async def test_a_snag_is_a_task_of_a_kind(client, co, test_engine):
    check = (await _start(client, co)).json()
    base = {"project_id": str(co["project"]), "site_id": str(co["main"])}
    snag = await client.post("/tasks", json={**base, "kind": "snag", "title": "Tile chipped near the door", "file": PNG,
                                             "quality_check_id": check["id"], "assignee": "arun"}, headers=co["pm"])
    assert snag.status_code == 201, snag.text
    snag = snag.json()
    assert snag["kind"] == "snag" and snag["quality_check_id"] == check["id"]
    task = (await client.post("/tasks", json={**base, "title": "Order tiles"}, headers=co["pm"])).json()
    assert task["kind"] == "task"

    async def refs(**params):
        return {t["ref"] for t in (await client.get("/tasks", params=params, headers=co["pm"])).json()["items"]}

    assert await refs(kind="snag") == {snag["ref"]} and await refs(kind="task") == {task["ref"]}
    assert await refs() == {snag["ref"], task["ref"]}
    history = (await client.get(f"/tasks/{snag['id']}", headers=co["pm"])).json()["history"]
    assert history[0]["photo_url"].startswith(f"https://files.test/org/{co['org']}/tasks/")
    assert (await client.get(f"/quality/checks/{check['id']}", headers=co["pm"])).json()["snags_open"] == 1

    # a check of another project is refused, and the snag outlives its check
    other = uuid.uuid4()
    await _exec(test_engine, "INSERT INTO projects (id, organization_id, name, created_at, updated_at) "
                             "VALUES (:id, :org, 'Other', now(), now())", id=other, org=co["org"])
    wrong = await client.post("/tasks", json={"project_id": str(other), "title": "x", "quality_check_id": check["id"]},
                              headers=co["admin"])
    assert wrong.status_code == 422
    assert (await client.delete(f"/quality/checks/{check['id']}", headers=co["arun"])).status_code == 200
    assert (await client.get(f"/tasks/{snag['id']}", headers=co["pm"])).json()["quality_check_id"] is None


async def test_quality_goes_with_the_tasks_module(test_engine, monkeypatch, co):
    app = _app(test_engine, monkeypatch, modules=["dpr"])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        assert (await c.get("/quality/checks", headers=co["pm"])).status_code == 403


async def test_a_check_and_a_cube_set_sent_twice_are_kept_once(client, co):
    """MOB-36: the phone sends again when a reply is lost on a weak signal."""
    key = {**co["arun"], "Idempotency-Key": uuid.uuid4().hex}
    body = {"project_id": str(co["project"]), "site_id": str(co["main"]), "checklist": "slab"}
    first, again = [await client.post("/quality/checks", json=body, headers=key) for _ in range(2)]
    assert (first.status_code, again.status_code) == (201, 200), again.text
    assert first.json()["id"] == again.json()["id"]
    assert len((await client.get("/quality/checks", headers=co["arun"])).json()["items"]) == 1

    key = {**co["arun"], "Idempotency-Key": uuid.uuid4().hex}
    body = {"project_id": str(co["project"]), "site_id": str(co["main"]), "title": "Slab", "grade": 25,
            "cast_on": "2026-01-05"}
    first, again = [await client.post("/quality/cubes", json=body, headers=key) for _ in range(2)]
    assert first.json()["id"] == again.json()["id"]
    assert len((await client.get("/quality/cubes", headers=co["arun"])).json()["items"]) == 1
