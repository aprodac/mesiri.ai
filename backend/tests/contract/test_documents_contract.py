"""Contract tests for the documents and drawings register (DOC-01, DOC-05 find, DR-07 facts kept, DR-08 facts).

Requires a live Postgres reachable via Settings().postgres.dsn() -- run with `pytest -m integration`. Files go to
the in-memory object storage.
"""

from __future__ import annotations

import uuid

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from mesiri.bootstrap.settings import Settings
from mesiri.domains.identity.auth_service import create_access_token
from mesiri.http.app import create_app
from mesiri.infrastructure.objectstorage.dependency import get_object_storage
from mesiri.infrastructure.postgres.dependency import get_db_conn

pytestmark = pytest.mark.integration


def _drawing(number="S-101", rev="B", title="GROUND FLOOR PLAN", extra="") -> bytes:
    from fpdf import FPDF

    pdf = FPDF(unit="pt", format="A4")
    pdf.add_page()
    pdf.set_font("Helvetica", size=6)
    for x, y, text in [(340, 300, "ROOM-1"), (334, 307, "1740 x 590"), (336, 314, "1217 Sq.ft"),
                       (340, 420, "KITCHEN"), (334, 427, "400 x 300"),
                       (409, 722, "DWG.TITLE:"), (469, 734, title), (458, 771, "1:100"),
                       (300, 722, "DWG.NO"), (300, 734, number), (250, 722, "REV"), (250, 734, rev),
                       (100, 100, extra)]:
        pdf.text(x, y, text)
    return bytes(pdf.output())


class _Storage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def put_object(self, key, data, *, content_type=None):
        self.files[key] = data

    async def get_object(self, key):
        from types import SimpleNamespace

        return SimpleNamespace(data=self.files[key], content_type=None)

    async def generate_presigned_url(self, key, *, expires_in_seconds=900, method="GET"):
        return f"https://files.test/{key}"


@pytest.fixture
async def test_engine():
    engine = create_async_engine(Settings().postgres.dsn(), echo=False)
    yield engine
    await engine.dispose()


@pytest.fixture
def storage():
    return _Storage()


@pytest.fixture
async def client(test_engine: AsyncEngine, monkeypatch, storage):
    monkeypatch.setattr("mesiri.domains.shared.modules._database_for", lambda request: None)
    app = create_app()

    async def override_get_db_conn():
        async with test_engine.begin() as conn:
            yield conn

    app.dependency_overrides[get_db_conn] = override_get_db_conn
    app.dependency_overrides[get_object_storage] = lambda: storage
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        yield c


async def _user(engine, org_id, role: str) -> str:
    user_id = uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(sa.text(
            "INSERT INTO users (id, organization_id, email, hashed_password, full_name, role, status, access_policy, "
            "created_at, updated_at) VALUES (:id, :org, :email, 'hash', 'Anu', :role, 'active', "
            "CAST('{\"mode\": \"all_projects\", \"projects\": []}' AS jsonb), now(), now())"),
            {"id": user_id, "org": org_id, "email": f"{uuid.uuid4().hex[:8]}@example.com", "role": role})
    return create_access_token(data={"sub": str(user_id), "org": str(org_id), "role": role})


@pytest.fixture
async def ctx(test_engine):
    org, project = uuid.uuid4(), uuid.uuid4()
    async with test_engine.begin() as conn:
        await conn.execute(sa.text(
            "INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at, updated_at) "
            "VALUES (:id, 'Docs Org', 'local', 'default', 'active', now(), now())"), {"id": org})
        await conn.execute(sa.text("INSERT INTO projects (id, organization_id, name, created_at, updated_at) "
                                   "VALUES (:id, :org, 'Green Villa', now(), now())"), {"id": project, "org": org})
    yield {"org": org, "project": project, "pm": await _user(test_engine, org, "project_manager"),
            "engineer": await _user(test_engine, org, "site_engineer")}
    # Leave nothing behind for the suites after this one (they delete users; places and documents point at them).
    async with test_engine.begin() as conn:
        await conn.execute(sa.text("DELETE FROM project_documents WHERE organization_id = :org"), {"org": org})
        await conn.execute(sa.text("DELETE FROM organizations WHERE id = :org"), {"org": org})


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _up(client, ctx, name, data, who="pm", **form):
    return await client.post(f"/projects/{ctx['project']}/documents", headers=_h(ctx[who]),
                             files={"file": (name, data, "application/octet-stream")},
                             data={k: str(v) for k, v in form.items()})


async def test_a_drawing_pdf_is_kept_with_its_title_block_and_facts(client, ctx, storage):
    # An architect's plan (A- number): its rooms are read. (An S- sheet is structural: no rooms, DR-09.)
    r = await _up(client, ctx, "ground floor.pdf", _drawing(number="A-101"))
    assert r.status_code == 201, r.text
    doc = r.json()
    assert (doc["folder"], doc["number"], doc["revision"], doc["discipline"]) == ("drawing", "A-101", "B",
                                                                                  "architectural")
    assert set(doc["guessed"]) >= {"folder", "number", "revision", "title"} and doc["has_facts"] is True
    assert doc["checks"] >= 1  # ROOM-1 labelled 1217 sq ft, drawn 1,105
    assert any(k.startswith(f"documents/{ctx['org']}/{ctx['project']}/") for k in storage.files)

    detail = (await client.get(f"/documents/{doc['id']}", headers=_h(ctx["engineer"]))).json()
    assert detail["url"].startswith("https://files.test/documents/") and detail["facts"]["checks"]

    facts = (await client.get(f"/projects/{ctx['project']}/drawing-facts", params={"q": "kitchen"},
                              headers=_h(ctx["engineer"]))).json()
    assert [r["label"] for r in facts["rooms"]] == ["KITCHEN"] and facts["rooms"][0]["floor"] == "Ground floor" and facts["rooms"][0]["revision"] == "B"


async def test_same_file_twice_is_refused(client, ctx):
    data = _drawing()
    assert (await _up(client, ctx, "a.pdf", data)).status_code == 201
    r = await _up(client, ctx, "copy of a.pdf", data)
    assert r.status_code == 409 and "already kept" in r.json()["detail"]["message"]


async def test_a_new_revision_supersedes_the_old_and_find_sends_the_current(client, ctx):
    old = (await _up(client, ctx, "s101.pdf", _drawing(rev="B"))).json()
    # Site may not issue a revision.
    r = await _up(client, ctx, "s101 c.pdf", _drawing(rev="C", extra="x"), who="engineer")
    assert r.status_code == 403 and "rev B is current" in r.json()["detail"]
    r = await _up(client, ctx, "s101 c.pdf", _drawing(rev="C", extra="x"))
    assert r.status_code == 201 and r.json()["superseded"]["revision"] == "B"
    new = r.json()
    hist = (await client.get(f"/documents/{new['id']}", headers=_h(ctx["pm"]))).json()["history"]
    assert [(h["revision"], h["status"]) for h in hist] == [("C", "current"), ("B", "superseded")]

    found = (await client.get(f"/projects/{ctx['project']}/documents/find", params={"q": "latest S-101 drawing"},
                              headers=_h(ctx["engineer"]))).json()
    assert [d["revision"] for d in found["documents"]] == ["C"]

    # Archiving the current revision brings the one before back.
    assert (await client.delete(f"/documents/{new['id']}", headers=_h(ctx["engineer"]))).status_code == 403
    assert (await client.delete(f"/documents/{new['id']}", headers=_h(ctx["pm"]))).status_code == 200
    again = (await client.get(f"/projects/{ctx['project']}/documents", headers=_h(ctx["pm"]))).json()
    assert [(d["id"], d["status"]) for d in again["documents"]] == [(old["id"], "current")]

    # The explicit route: a new revision of that document.
    r = await client.post(f"/documents/{old['id']}/revisions", headers=_h(ctx["pm"]), data={"revision": "D"},
                          files={"file": ("any name.pdf", _drawing(rev="B", extra="y"), "application/pdf")})
    assert r.status_code == 201 and r.json()["revision"] == "D" and r.json()["number"] == "S-101"


async def test_money_papers_only_reach_the_office(client, ctx):
    r = await _up(client, ctx, "Building agreement signed.pdf", _drawing(number="", title="", extra="agreement"))
    assert r.status_code == 201 and r.json()["folder"] == "contract"
    permit = await _up(client, ctx, "Building permit.jpg", b"\xff\xd8\xff fake jpeg", valid_until="2026-11-20")
    assert permit.status_code == 201 and permit.json()["folder"] == "approval"

    site = (await client.get(f"/projects/{ctx['project']}/documents", headers=_h(ctx["engineer"]))).json()
    assert [d["folder"] for d in site["documents"]] == ["approval"] and site["sees_restricted"] is False
    assert site["expiring"][0]["title"] == "Building permit"
    office = (await client.get(f"/projects/{ctx['project']}/documents", headers=_h(ctx["pm"]))).json()
    assert {d["folder"] for d in office["documents"]} == {"approval", "contract"}
    contract_id = next(d["id"] for d in office["documents"] if d["folder"] == "contract")
    assert (await client.get(f"/documents/{contract_id}", headers=_h(ctx["engineer"]))).status_code == 404
    found = (await client.get(f"/projects/{ctx['project']}/documents/find", params={"q": "agreement"},
                              headers=_h(ctx["engineer"]))).json()
    assert found["documents"] == []
    found = (await client.get(f"/projects/{ctx['project']}/documents/find", params={"q": "building permit evide"},
                              headers=_h(ctx["engineer"]))).json()
    assert [d["title"] for d in found["documents"]] == ["Building permit"]


async def test_unknown_kinds_and_bad_pdfs_are_refused(client, ctx):
    assert (await _up(client, ctx, "virus.exe", b"MZ")).status_code == 415
    assert (await _up(client, ctx, "plan.pdf", b"not a pdf")).status_code == 422


async def test_uploader_corrects_details_but_cannot_restrict(client, ctx):
    doc = (await _up(client, ctx, "Cube test report.pdf", _drawing(number="", title="", extra="cube"),
                     who="engineer")).json()
    url = f"/documents/{doc['id']}"
    assert (await client.patch(url, json={"title": "Cube test 28 days"}, headers=_h(ctx["engineer"]))).status_code \
        == 200
    assert (await client.patch(url, json={"restricted": True}, headers=_h(ctx["engineer"]))).status_code == 403
    r = await client.patch(url, json={"restricted": True}, headers=_h(ctx["pm"]))
    assert r.status_code == 200 and r.json()["restricted"] is True
    listed = (await client.get(f"/projects/{ctx['project']}/documents", headers=_h(ctx["engineer"]))).json()
    assert listed["documents"] == []


async def test_the_file_route_names_the_revision_and_keeps_money_papers_in(client, ctx):
    drawing = (await _up(client, ctx, "s101.pdf", _drawing(rev="C"))).json()
    r = await client.get(f"/documents/{drawing['id']}/file", headers=_h(ctx["engineer"]))
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert (r.headers["x-document-status"], r.headers["x-document-revision"], r.headers["x-document-number"]) == \
        ("current", "C", "S-101")
    assert 'filename="s101.pdf"' in r.headers["content-disposition"]
    contract = (await _up(client, ctx, "Agreement.pdf", _drawing(number="", title="", extra="agreement"))).json()
    assert (await client.get(f"/documents/{contract['id']}/file", headers=_h(ctx["engineer"]))).status_code == 404
    assert (await client.get(f"/documents/{contract['id']}/file", headers=_h(ctx["pm"]))).status_code == 200


async def test_a_drawing_set_is_kept_as_a_set_and_found_by_any_sheet(client, ctx):
    """UX-82, with the Learn kit's own 8-sheet set."""
    from pathlib import Path

    kit = Path(__file__).resolve().parents[3] / "apps/dashboard/public/learn/kit/Green Villa - drawing set rev A.pdf"
    data = kit.read_bytes()
    doc = (await _up(client, ctx, kit.name, data)).json()
    assert (doc["number"], doc["title"], doc["revision"]) == ("A-101 to P-101", "Drawing set, 8 sheets", "A")
    assert [s["number"] for s in doc["sheets"]][:4] == ["A-101", "A-102", "A-201", "A-301"]

    h = _h(ctx["engineer"])
    found = (await client.get(f"/projects/{ctx['project']}/documents/find", params={"q": "send me A-301"}, headers=h)).json()
    assert found["documents"][0]["id"] == doc["id"]
    assert found["documents"][0]["sheet"] == {"page": 4, "number": "A-301", "title": "Section A-A"}
    for q, n in (("A-301", 1), ("plumbing", 1), ("S-999", 0)):
        got = (await client.get(f"/projects/{ctx['project']}/documents", params={"q": q}, headers=h)).json()
        assert len(got["documents"]) == n, q

    # A sheet on its own is another drawing, not a new revision of the set.
    single = await _up(client, ctx, "ground.pdf", _drawing(number="A-101", rev="B"))
    assert single.status_code == 201 and single.json()["superseded"] is None


async def test_a_set_kept_before_under_its_first_sheet_gets_its_new_revision(client, ctx):
    from pathlib import Path

    kit = Path(__file__).resolve().parents[3] / "apps/dashboard/public/learn/kit/Green Villa - drawing set rev A.pdf"
    old = (await _up(client, ctx, "set.pdf", kit.read_bytes(), number="A-101", title="Ground Floor Plan")).json()
    new = await _up(client, ctx, "set B.pdf", kit.read_bytes() + b"\n%b\n", revision="B")
    assert new.status_code == 201, new.text
    assert new.json()["superseded"]["id"] == old["id"] and new.json()["number"] == "A-101 to P-101"


async def test_the_owner_hears_twice_before_a_permit_runs_out(client, ctx, test_engine):
    """DOC-06: 15 and 3 days before, once each; again when the date changes; not once archived; owner and admins only."""
    import datetime as dt

    from mesiri.domains.documents.reminders import RULE, queue_document_reminders

    await _user(test_engine, ctx["org"], "owner")
    today = dt.date(2026, 11, 18)
    doc = (await _up(client, ctx, "Building permit.pdf", _drawing(number="", title="x"), folder="approval",
                     title="Building permit", valid_until="2026-12-03")).json()

    async def run(day):
        async with test_engine.begin() as conn:
            return await queue_document_reminders(conn, ctx["org"], day)

    async with test_engine.begin() as conn:
        await conn.execute(sa.text("UPDATE users SET whatsapp_number = '+91' || (9000000000 + floor(random() * 999999999))::text "
                                   "WHERE organization_id = :org"), {"org": ctx["org"]})
    days = [today - dt.timedelta(days=1), today, today, today + dt.timedelta(days=5), dt.date(2026, 11, 30),
            dt.date(2026, 12, 1), dt.date(2026, 12, 4)]
    assert [await run(d) for d in days] == [0, 1, 0, 0, 1, 0, 0]
    async with test_engine.begin() as conn:
        told = (await conn.execute(sa.text("SELECT DISTINCT u.role FROM notifications n JOIN users u ON u.id = n.recipient_user_id "
                                           "WHERE n.organization_id = :org AND n.rule_key = :rule"),
                                   {"org": ctx["org"], "rule": RULE})).scalars().all()
    assert told == ["owner"]

    r = await client.patch(f"/documents/{doc['id']}", headers=_h(ctx["pm"]), json={"valid_until": "2026-12-10"})
    assert r.status_code == 200, r.text
    assert await run(dt.date(2026, 11, 30)) == 1
    await client.delete(f"/documents/{doc['id']}", headers=_h(ctx["pm"]))
    assert await run(dt.date(2026, 12, 8)) == 0


async def test_the_site_hears_of_a_new_revision_and_never_gets_an_old_one(client, ctx, test_engine):
    """DOC-02: the project's engineers and managers, not the uploader, with the PDF; a message still waiting when the
    drawing is replaced again or archived is dropped; other papers say nothing."""
    from mesiri.domains.documents.revisions import RULE

    async with test_engine.begin() as conn:
        await conn.execute(sa.text("UPDATE users SET whatsapp_number = '+91' || (9000000000 + floor(random() * 999999999))::text "
                                   "WHERE organization_id = :org"), {"org": ctx["org"]})
        await conn.execute(sa.text("INSERT INTO project_members (id, project_id, user_id) "
                                   "SELECT gen_random_uuid(), :p, id FROM users WHERE organization_id = :org"),
                           {"org": ctx["org"], "p": ctx["project"]})

    async def told():
        async with test_engine.begin() as conn:
            return (await conn.execute(sa.text(
                "SELECT u.role, n.status, n.payload FROM notifications n JOIN users u ON u.id = n.recipient_user_id "
                "WHERE n.organization_id = :org AND n.rule_key = :rule ORDER BY n.created_at"),
                {"org": ctx["org"], "rule": RULE})).all()

    assert (await _up(client, ctx, "S-101 B.pdf", _drawing(rev="B"))).status_code == 201
    assert await told() == []  # the first one replaces nothing

    c = (await _up(client, ctx, "S-101 C.pdf", _drawing(rev="C"))).json()
    [(role, status, payload)] = await told()
    assert (role, status) == ("site_engineer", "pending")
    assert "S-101" in payload["message"] and "Rev B ini upayogikkaruthu: rev C upayogikkuka." in payload["message"]
    assert payload["document_filename"] == "S-101 rev C.pdf" and c["id"] in payload["document_object_key"]

    d = (await _up(client, ctx, "S-101 D.pdf", _drawing(rev="D"))).json()
    assert [r.status for r in await told()] == ["skipped", "pending"]
    await client.delete(f"/documents/{d['id']}", headers=_h(ctx["pm"]))
    assert [r.status for r in await told()] == ["skipped", "skipped"]

    a = (await _up(client, ctx, "Permit.pdf", _drawing(number="", title="x"), folder="approval", number="BP-1", revision="1")).json()
    r = await client.post(f"/documents/{a['id']}/revisions", headers=_h(ctx["pm"]), data={"revision": "2"},
                          files={"file": ("Permit 2.pdf", _drawing(number="", title="y"), "application/pdf")})
    assert r.status_code == 201, r.text
    assert len(await told()) == 2


async def _activity(test_engine, ctx, project=None):
    wp = uuid.uuid4()
    async with test_engine.begin() as conn:
        await conn.execute(sa.text("INSERT INTO work_packages (id, organization_id, project_id, name, created_at, updated_at) "
                                   "VALUES (:id, :org, :p, 'Columns', now(), now())"),
                           {"id": wp, "org": ctx["org"], "p": project or ctx["project"]})
    return wp


async def test_a_paper_sits_on_its_activity_through_a_new_revision(client, ctx, test_engine):
    """DOC-03: listed on the activity, kept there by the next revision, taken off, and never on another project's."""
    wp, other = await _activity(test_engine, ctx), uuid.uuid4()
    async with test_engine.begin() as conn:
        await conn.execute(sa.text("INSERT INTO projects (id, organization_id, name, created_at, updated_at) "
                                   "VALUES (:id, :org, 'Other', now(), now())"), {"id": other, "org": ctx["org"]})
    theirs = await _activity(test_engine, ctx, other)

    async def on_it():
        r = await client.get(f"/projects/{ctx['project']}/documents", headers=_h(ctx["engineer"]), params={"work_package_id": str(wp)})
        return [d["revision"] for d in r.json()["documents"]]

    assert (await _up(client, ctx, "S-101 B.pdf", _drawing(rev="B"), work_package_id=wp)).status_code == 201
    assert await on_it() == ["B"]
    c = (await _up(client, ctx, "S-101 C.pdf", _drawing(rev="C"))).json()
    assert await on_it() == ["C"]

    r = await client.patch(f"/documents/{c['id']}", headers=_h(ctx["pm"]), json={"work_package_id": str(theirs)})
    assert r.status_code == 422, r.text
    r = await client.patch(f"/documents/{c['id']}", headers=_h(ctx["pm"]), json={"work_order_id": str(uuid.uuid4())})
    assert r.status_code == 422, r.text
    assert (await _up(client, ctx, "S-102.pdf", _drawing(number="S-102"), work_package_id=theirs)).status_code == 422
    r = await client.patch(f"/documents/{c['id']}", headers=_h(ctx["pm"]), json={"work_package_id": None})
    assert r.status_code == 200 and await on_it() == []


async def test_the_estimate_behind_the_boq_is_kept_once(client, ctx, storage, monkeypatch):
    """DOC-03: importing keeps the Excel (office only), a second import of the same file keeps no copy, a preview keeps
    nothing, and storage being down does not stop the import."""
    import base64
    import io

    from openpyxl import Workbook

    def sheet(work):
        book, out = Workbook(), io.BytesIO()
        for row in (["Work", "Unit", "Qty"], [work, "cum", 10]):
            book.active.append(row)
        book.save(out)
        return {"file_base64": base64.b64encode(out.getvalue()).decode(), "file_name": "Villa estimate.xlsx"}

    async def kept(who="pm"):
        r = await client.get(f"/projects/{ctx['project']}/documents", headers=_h(ctx[who]), params={"folder": "boq"})
        return [d["title"] for d in r.json()["documents"]]

    url, body = f"/projects/{ctx['project']}/boq/import", sheet("PCC")
    assert (await client.post(f"{url}/preview", json=body, headers=_h(ctx["pm"]))).status_code == 200
    assert await kept() == []
    first = (await client.post(url, json=body, headers=_h(ctx["pm"]))).json()
    again = (await client.post(url, json=body, headers=_h(ctx["pm"]))).json()
    assert first["source_document_id"] and first["source_document_id"] == again["source_document_id"]
    assert await kept() == ["Villa estimate"] and await kept("engineer") == []

    async def down(*a, **k):
        raise OSError("storage is down")

    monkeypatch.setattr(storage, "put_object", down)
    r = await client.post(url, json=sheet("Brickwork"), headers=_h(ctx["pm"]))
    assert r.status_code == 200 and r.json()["lines_added"] == 1 and r.json()["source_document_id"] is None


async def test_project_start_asks_for_the_contract_and_drawings(client, ctx):
    """DOC-03: done with both; an engineer hears of the drawings only."""
    async def step(who="pm"):
        r = (await client.get(f"/projects/{ctx['project']}/start", headers=_h(ctx[who]))).json()
        assert ("contract_papers" in r["counts"]) is (who == "pm")
        return next(s for s in r["steps"] if s["key"] == "documents")

    s = await step()
    assert s["done"] is False and s["optional"] is True and "signed contract and the drawings" in s["detail"]
    await _up(client, ctx, "S-101.pdf", _drawing())
    assert (await step())["detail"] == "1 drawing kept; still to add: the signed contract"
    eng = await step("engineer")
    assert eng["done"] is True and "contract" not in (eng["title"] + eng["detail"]).lower()
    await _up(client, ctx, "Agreement.pdf", _drawing(number="", title="x"), folder="contract", number="AG-1")
    s = await step()
    assert s["done"] is True and s["detail"] == "The contract and 1 drawing kept"
