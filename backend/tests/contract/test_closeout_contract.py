"""Contract tests for the closeout report (CC-14) and the client's handover pack (DOC-07): what is open and what is
owed, who sees the client's side, and that no restricted paper reaches the pack.

Requires a live Postgres reachable via Settings().postgres.dsn() -- run with `pytest -m integration`.
"""

from __future__ import annotations

import io
import uuid
import zipfile
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

from mesiri.bootstrap.settings import Settings
from mesiri.domains.identity.auth_service import create_access_token
from mesiri.http.app import create_app
from mesiri.infrastructure.objectstorage.dependency import get_object_storage
from mesiri.infrastructure.postgres.dependency import get_db_conn

pytestmark = pytest.mark.integration


class _Storage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def get_object(self, key):
        return SimpleNamespace(data=self.files[key], content_type=None)

    async def generate_presigned_url(self, key, *, expires_in_seconds=900, method="GET"):
        return f"https://files.test/{key}"


@pytest.fixture
async def engine():
    e = create_async_engine(Settings().postgres.dsn(), echo=False)
    yield e
    await e.dispose()


@pytest.fixture
def storage():
    return _Storage()


@pytest.fixture
async def client(engine, monkeypatch, storage):
    monkeypatch.setattr("mesiri.domains.shared.modules._database_for", lambda request: None)
    app = create_app()

    async def conn():
        async with engine.begin() as c:
            yield c

    app.dependency_overrides[get_db_conn] = conn
    app.dependency_overrides[get_object_storage] = lambda: storage
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        yield c


async def _run(engine, sql: str, **params):
    async with engine.begin() as conn:
        return await conn.execute(sa.text(sql), params)


@pytest.fixture
async def ctx(engine):
    org, project, other, site = (uuid.uuid4() for _ in range(4))
    await _run(engine, "INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at, updated_at) "
               "VALUES (:id, 'Close Org', 'local', 'default', 'active', now(), now())", id=org)
    for p, name in ((project, "Green Villa"), (other, "Blue Villa")):
        await _run(engine, "INSERT INTO projects (id, organization_id, name, created_at, updated_at) "
                   "VALUES (:id, :org, :n, now(), now())", id=p, org=org, n=name)
    await _run(engine, "INSERT INTO sites (id, project_id, organization_id, name, status, created_at, updated_at) "
               "VALUES (:id, :p, :org, 'Main', 'active', now(), now())", id=site, p=project, org=org)
    who: dict[str, dict] = {}
    ids = {}
    for role in ("owner", "finance", "project_manager", "site_engineer"):
        uid = ids[role] = uuid.uuid4()
        await _run(engine, "INSERT INTO users (id, organization_id, email, hashed_password, full_name, role, status, "
                   "access_policy, created_at, updated_at) VALUES (:id, :org, :e, 'hash', 'Anu', :r, 'active', "
                   "CAST(:p AS jsonb), now(), now())", id=uid, org=org, e=f"{uid.hex[:8]}@example.com", r=role,
                   p='{"mode": "all_projects", "projects": []}')
        who[role] = {"Authorization": f"Bearer {create_access_token(data={'sub': str(uid), 'org': str(org), 'role': role})}"}
    yield {"org": org, "project": project, "other": other, "site": site, "by": ids["owner"], **who}
    async with engine.begin() as conn:
        await conn.execute(sa.text("DELETE FROM progress_attachments WHERE uploaded_by_user_id IN "
                                   "(SELECT id FROM users WHERE organization_id = :org)"), {"org": org})
        for table in ("project_documents", "daily_reports", "activities", "location_nodes", "tasks", "cube_tests", "quality_checks", "expense_payments", "expenses",
                      "vendors", "expense_categories", "ra_bills", "organizations"):
            col = "id" if table == "organizations" else "organization_id"
            await conn.execute(sa.text(f"DELETE FROM {table} WHERE {col} = :org"), {"org": org})


async def _facts(engine, ctx) -> None:
    """Two snags (one done), a snag on another project, a cube under its grade, a bill owed, a client bill sent."""
    for n, (project, status) in enumerate(((ctx["project"], "open"), (ctx["project"], "done"), (ctx["other"], "open")), 1):
        await _run(engine, "INSERT INTO tasks (id, organization_id, project_id, number, title, status, kind, created_by) "
                   "VALUES (:id, :org, :p, :n, 'Paint patch', :s, 'snag', :by)",
                   id=uuid.uuid4(), org=ctx["org"], p=project, n=n, s=status, by=ctx["by"])
    vendor, cat = uuid.uuid4(), uuid.uuid4()
    await _run(engine, "INSERT INTO vendors (id, organization_id, name, created_by) VALUES (:id, :org, 'Steel House', :by)",
               id=vendor, org=ctx["org"], by=ctx["by"])
    await _run(engine, "INSERT INTO expense_categories (id, organization_id, name, code, cost_centre, created_by) "
               "VALUES (:id, :org, 'Fuel', 'FUEL', 'fuel', :by)", id=cat, org=ctx["org"], by=ctx["by"])
    await _run(engine, "INSERT INTO expenses (id, organization_id, project_id, site_id, amount, occurred_date, created_by, "
               "category_id, vendor_id, workflow_status, payment_status) VALUES (:id, :org, :p, :s, 12000, "
               "current_date - 3, :by, :c, :v, 'confirmed', 'unpaid')", id=uuid.uuid4(), org=ctx["org"], p=ctx["project"],
               s=ctx["site"], by=ctx["by"], c=cat, v=vendor)
    await _run(engine, "INSERT INTO ra_bills (id, organization_id, project_id, number, status, bill_date, period_to, "
               "gross, retention, net, created_by) VALUES (:id, :org, :p, 1, 'submitted', current_date - 5, "
               "current_date - 5, 100000, 5000, 95000, :by)", id=uuid.uuid4(), org=ctx["org"], p=ctx["project"],
               by=ctx["by"])


async def test_the_report_says_what_is_open_and_what_is_owed(client, engine, ctx):
    url = f"/cost/projects/{ctx['project']}/closeout"
    r = await client.get(url, headers=ctx["owner"])
    assert r.status_code == 200, r.text
    assert r.json()["left"] == [] and r.json()["budget"]["budget"] is None  # nothing recorded: nothing open, no zeros

    await _facts(engine, ctx)
    cube = await client.post("/quality/cubes", headers=ctx["owner"], json={
        "project_id": str(ctx["project"]), "site_id": str(ctx["site"]), "title": "Slab", "grade": 25,
        "cast_on": "2026-01-05"})
    assert cube.status_code == 201, cube.text
    got = await client.post(f"/quality/cubes/{cube.json()['id']}/result", headers=ctx["owner"],
                            json={"age": 28, "strength": "21"})
    assert got.status_code < 300, got.text

    b = (await client.get(url, headers=ctx["owner"])).json()
    left = {x["key"]: (x["count"], x["amount"]) for x in b["left"]}
    assert left == {"snags": (1, None), "cubes_low": (1, None), "suppliers": (1, "12000.00"),
                    "client": (1, "95000.00"), "retention": (None, "5000.00")}
    assert b["budget"]["spent"] == "12000.00"
    assert [(s["name"], s["balance"]) for s in b["suppliers"]["rows"]] == [("Steel House", "12000.00")]
    assert (b["client"]["billed"], b["client"]["received"]) == ("100000.00", "0.00")

    pdf = await client.get(url + "/pdf", headers=ctx["owner"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    sheet = await client.get(url + "/xlsx", headers=ctx["owner"])
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(sheet.content))
    assert book.sheetnames == ["Summary", "Still open", "BOQ", "Materials", "Leftover stock", "Suppliers"]
    assert ["Suppliers still to pay", 1, 12000] in [[c.value for c in row] for row in book["Still open"].rows]


async def test_a_manager_gets_no_client_figures_and_site_gets_none(client, engine, ctx):
    await _facts(engine, ctx)
    url = f"/cost/projects/{ctx['project']}/closeout"
    pm = (await client.get(url, headers=ctx["project_manager"])).json()
    assert pm["client"] is None and {x["key"] for x in pm["left"]} == {"snags", "suppliers"}
    book = await client.get(url + "/xlsx", headers=ctx["project_manager"])
    from openpyxl import load_workbook

    labels = [row[0].value for row in load_workbook(io.BytesIO(book.content))["Summary"].rows]
    assert "Leftover stock" in labels
    assert not {"Contract value", "Billed to the client, before GST", "Retention with the client"} & set(labels)
    for tail in ("", "/pdf", "/xlsx"):
        assert (await client.get(url + tail, headers=ctx["site_engineer"])).status_code == 403
    for tail in ("", "/zip"):
        r = await client.get(f"/projects/{ctx['project']}/handover-pack{tail}", headers=ctx["site_engineer"])
        assert r.status_code == 403
    gone = uuid.uuid4()
    assert (await client.get(f"/cost/projects/{gone}/closeout", headers=ctx["owner"])).status_code == 404
    assert (await client.get(f"/projects/{gone}/handover-pack/zip", headers=ctx["owner"])).status_code == 404


async def test_the_pack_holds_the_clients_papers_and_never_a_restricted_one(client, engine, ctx, storage):
    async def doc(project, folder, title, *, number=None, revision=None, status="current", restricted=False, kept=True):
        key = f"documents/{uuid.uuid4().hex}.pdf"
        if kept:
            storage.files[key] = title.encode()
        await _run(engine, "INSERT INTO project_documents (id, organization_id, project_id, folder, number, title, "
                   "revision, status, restricted, object_key, file_name, content_type, size_bytes, sha256, uploaded_by) VALUES "
                   "(:id, :org, :p, :f, :n, :t, :rev, :st, :r, :k, 'scan.pdf', 'application/pdf', 10, :k, :by)",
                   id=uuid.uuid4(), org=ctx["org"], p=project, f=folder, n=number, t=title, rev=revision, st=status,
                   r=restricted, k=key, by=ctx["by"])

    here = ctx["project"]
    await doc(here, "drawing", "Ground / plan", number="A-101", revision="B")
    await doc(here, "drawing", "Old plan", number="A-101", revision="A", status="superseded")
    await doc(here, "handover", "Pump warranty")
    await doc(here, "handover", "Pump warranty", number=None)
    await doc(here, "handover", "Settlement note", restricted=True)
    await doc(here, "test_report", "Lost report", kept=False)
    for folder in ("contract", "boq", "work_order", "other"):
        await doc(here, folder, f"Private {folder}")
    await doc(ctx["other"], "drawing", "Another project")

    o = (await client.get(f"/projects/{here}/handover-pack", headers=ctx["project_manager"])).json()
    assert {f["key"]: f["count"] for f in o["folders"]} == {"drawing": 1, "approval": 0, "test_report": 1, "handover": 2}
    r = await client.get(f"/projects/{here}/handover-pack/zip", headers=ctx["project_manager"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    pack = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(pack.namelist()) == [
        "1 Drawings/A-101 Ground - plan (Rev B).pdf", "4 Warranties and handover papers/Pump warranty (2).pdf",
        "4 Warranties and handover papers/Pump warranty.pdf", "Not included.txt", "Quality record.pdf"]
    assert "Lost report" in pack.read("Not included.txt").decode()
    assert pack.read("Quality record.pdf").startswith(b"%PDF")


async def test_the_pack_has_a_folder_of_photos_for_each_room(client, engine, ctx, storage):
    """Only photos of days whose site report was approved, the rule the client view keeps."""
    floor, room = uuid.uuid4(), uuid.uuid4()
    for place, parent, name, path in ((floor, None, "Ground Floor", f"{floor}"), (room, floor, "Kitchen", f"{floor}/{room}")):
        await _run(engine, "INSERT INTO location_nodes (id, organization_id, project_id, parent_id, level_label, name, "
                   "path) VALUES (:id, :org, :p, :up, 'Place', :n, :path)", id=place, org=ctx["org"],
                   p=ctx["project"], up=parent, n=name, path=path)

    async def photo(key, days_ago, place):
        act = uuid.uuid4()
        storage.files[key] = key.encode()
        await _run(engine, "INSERT INTO activities (id, organization_id, project_id, site_id, activity_date, work_type, "
                   "location_id, reported_by_user_id, status) VALUES (:id, :org, :p, :s, current_date - CAST(:d AS int), "
                   "'plastering', :l, :by, 'IN_PROGRESS')", id=act, org=ctx["org"], p=ctx["project"], s=ctx["site"],
                   d=days_ago, l=place, by=ctx["by"])
        await _run(engine, "INSERT INTO progress_attachments (id, parent_type, parent_id, media_object_key, "
                   "attachment_type, uploaded_by_user_id, created_at) VALUES (:id, 'ACTIVITY', :a, :k, 'site_photo', "
                   ":by, now() - make_interval(days => :d))", id=uuid.uuid4(), a=act, k=key, by=ctx["by"], d=days_ago)

    for days_ago, status in ((2, "APPROVED"), (4, "DRAFT")):
        await _run(engine, "INSERT INTO daily_reports (id, organization_id, project_id, site_id, level, status, "
                   "report_date) SELECT :id, :org, :p, :s, 'SITE', CAST(:st AS daily_report_status), "
                   "((now() - make_interval(days => :d)) AT TIME ZONE 'Asia/Kolkata')::date", id=uuid.uuid4(),
                   org=ctx["org"], p=ctx["project"], s=ctx["site"], st=status, d=days_ago)
    await photo("media/room.jpg", 2, room)
    await photo("media/anywhere.jpg", 2, None)
    await photo("media/not-approved.jpg", 4, room)

    url = f"/projects/{ctx['project']}/handover-pack"
    o = (await client.get(url, headers=ctx["owner"])).json()
    assert (o["photos"], o["rooms"], o["more_photos"]) == (2, 1, 0)
    pack = zipfile.ZipFile(io.BytesIO((await client.get(url + "/zip", headers=ctx["owner"])).content))
    photos = {n.rsplit("/", 1)[0]: pack.read(n) for n in pack.namelist() if n.startswith("5 ")}
    assert photos == {"5 Site photos/Ground Floor/Kitchen": b"media/room.jpg",
                      "5 Site photos/Other site work": b"media/anywhere.jpg"}
    assert "Not included.txt" not in pack.namelist()
