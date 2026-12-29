"""AIC-06 on a real Postgres and the real API: an entry from an AI app is held, checked, accepted or sent back.

The people: Ravi (site engineer), Priya (project manager on the project), Omar (project manager on another project),
Fay (finance), Ada (admin). The company it makes is deleted after.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import uuid

import httpx
import pytest
from sqlalchemy import text

import ai_connector.mcp as mcp_module
import ai_connector.photos as photos
import ai_connector.router as router_module
from ai_connector import oauth
from ai_connector.entries_router import router as entries_router
from ai_connector.store import PostgresConnectorStore

pytestmark = pytest.mark.integration

PEOPLE = {"ravi": "SITE_ENGINEER", "priya": "PROJECT_MANAGER", "omar": "PROJECT_MANAGER", "fay": "FINANCE",
          "ada": "ADMIN"}


class World:
    def __init__(self, db, app, http) -> None:
        self.db, self.app, self.http = db, app, http
        self.org, self.project, self.other_project, self.site = (uuid.uuid4() for _ in range(4))
        self.users = {n: uuid.uuid4() for n in PEOPLE}
        self.tokens: dict[str, str] = {}

    async def sql(self, statement: str, **params):
        async with self.db.transaction() as conn:
            got = await conn.execute(text(statement), params)
            return got.mappings().all() if got.returns_rows else []

    def me(self, who: str) -> dict[str, str]:
        from mesiri.domains.identity.auth_service import create_access_token

        return {"Authorization": "Bearer " + create_access_token(
            {"sub": str(self.users[who]), "org": str(self.org), "role": PEOPLE[who], "name": who})}

    async def rpc(self, who: str, method: str, params: dict) -> dict:
        return (await self.http.post("/mcp", headers={"Authorization": f"Bearer {self.tokens[who]}"}, json={
            "jsonrpc": "2.0", "id": 1, "method": method, "params": params})).json()["result"]

    async def tool(self, who: str, name: str, /, **arguments) -> dict:
        return await self.rpc(who, "tools/call", {"name": name, "arguments": arguments})

    async def came(self, who: str = "ravi", quantity: float = 50, said: str = "50 bags cement came", **more) -> dict:
        return await self.tool(who, "record_receipt", project_id=str(self.project), site_id=str(self.site),
                               material_id=str(self.cement), unit_id=str(self.bag), quantity=quantity,
                               occurred_date="2026-12-20", said=said, **more)

    async def receipts(self) -> int:
        return (await self.sql("SELECT count(*) AS n FROM material_receipts WHERE organization_id = :o", o=self.org))[0]["n"]

    async def mode(self, value: str) -> None:
        r = await self.http.put("/company/settings", headers=self.me("ada"), json={"key": "ai_app_entries", "value": value})
        assert r.status_code == 200, r.text


def entry_of(result: dict) -> dict:
    assert result["isError"] is False, result
    return result["structuredContent"]["entries"][0]


@pytest.fixture
async def world(monkeypatch):
    from agent_api.app import build_api_app
    from mesiri.bootstrap.settings import Settings
    from mesiri.infrastructure.postgres.database import PostgresDatabase

    monkeypatch.setenv("MESIRI_AI_CONNECTOR", "on")
    db = PostgresDatabase(Settings().postgres)
    await db.connect()
    app = build_api_app(db)
    for r in (router_module.router, mcp_module.router, entries_router):
        app.include_router(r)
    if not any(getattr(r, "path", "") == "/company/settings" for r in app.routes):
        from mesiri.domains.organizations.router import router as company_router

        app.include_router(company_router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.test") as http:
        w = World(db, app, http)
        await w.sql("INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at) "
                    "VALUES (:o, 'AIC-06 Builders', 'local', 'default', 'active', now())", o=w.org)
        for who, role in PEOPLE.items():
            await w.sql("INSERT INTO users (id, organization_id, email, hashed_password, full_name, role, status, "
                        "created_at) VALUES (:u, :o, :e, 'x', :n, :r, 'active', now())",
                        u=w.users[who], o=w.org, e=f"{who}-{w.users[who]}@example.in", n=who.capitalize(), r=role)
        for pid, name in ((w.project, "Green Villa"), (w.other_project, "Lake House")):
            await w.sql("INSERT INTO projects (id, organization_id, name) VALUES (:p, :o, :n)", p=pid, o=w.org, n=name)
        await w.sql("INSERT INTO sites (id, organization_id, project_id, name) VALUES (:s, :o, :p, 'Block A')",
                    s=w.site, o=w.org, p=w.project)
        for who, pid in (("ravi", w.project), ("priya", w.project), ("omar", w.other_project),
                         ("fay", w.project)):
            await w.sql("INSERT INTO project_members (id, project_id, user_id, role, site_access_mode) VALUES "
                        "(gen_random_uuid(), :p, :u, 'member', 'all_sites')", p=pid, u=w.users[who])
        w.bag = (await w.sql("SELECT id FROM units_of_measure WHERE lower(code) IN ('bag', 'bags') LIMIT 1"))[0]["id"]
        w.cement = uuid.uuid4()
        await w.sql("INSERT INTO materials_catalog (id, organization_id, name, default_unit, default_unit_id, is_active, "
                    "created_by) VALUES (:m, :o, 'Cement', 'bags', :u, true, :by)", m=w.cement, o=w.org, u=w.bag,
                    by=w.users["ada"])
        store = PostgresConnectorStore(db)
        cid = f"mc_{uuid.uuid4().hex}"
        await store.add_client(cid, "AIC-06 test", ["https://claude.ai/api/mcp/auth_callback"])
        for who in PEOPLE:
            gid = await store.add_grant(str(w.org), str(w.users[who]), cid, oauth.GRANT_SCOPE)
            w.tokens[who] = oauth.access_token(await store.grant(gid))
        yield w
    async with db.transaction() as conn:
        await conn.execute(text("SET LOCAL session_replication_role = replica"))  # a test company: no order needed
        tables = (await conn.execute(text(
            "SELECT DISTINCT c.table_name FROM information_schema.columns c JOIN information_schema.tables t USING "
            "(table_schema, table_name) WHERE c.column_name = 'organization_id' AND c.table_schema = 'public' "
            "AND t.table_type = 'BASE TABLE'"))).scalars().all()
        await conn.execute(text("DELETE FROM project_members WHERE project_id IN (:a, :b)"),
                           {"a": w.project, "b": w.other_project})
        for table in tables:
            await conn.execute(text(f"DELETE FROM {table} WHERE organization_id = :o"), {"o": w.org})
        await conn.execute(text("DELETE FROM oauth_clients WHERE client_id = :c"), {"c": cid})
        await conn.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": w.org})
    await db.disconnect()


async def test_held_until_accepted_then_saved_once_as_the_person(world) -> None:
    result = await world.came()
    shown = entry_of(result)
    assert shown["status"] == "pending" and shown["counted"] is False and "NOT" in result["content"][0]["text"]
    assert {"label": "Material", "value": "Cement"} in shown["lines"]
    assert await world.receipts() == 0  # not in the stock

    waiting = (await world.http.get("/ai-entries?view=check", headers=world.me("priya"))).json()
    assert [e["id"] for e in waiting["items"]] == [shown["id"]] and waiting["mode"] == "hold"
    inbox = (await world.http.get("/approvals/waiting", headers=world.me("priya"))).json()
    assert [i["id"] for i in inbox["items"] if i["kind"] == "ai_entry"] == [shown["id"]]

    url = f"/ai-entries/{shown['id']}/accept"
    tries = await asyncio.gather(*(world.http.post(url, headers=world.me(w)) for w in ("priya", "ada", "priya")))
    assert sorted(r.status_code for r in tries)[0] == 200 and [r.status_code for r in tries].count(200) == 1
    assert await world.receipts() == 1
    [saved] = await world.sql("SELECT quantity, occurred_date::text AS day, created_by FROM material_receipts "
                              "WHERE organization_id = :o", o=world.org)
    assert float(saved["quantity"]) == 50 and saved["day"] == "2026-12-20" and saved["created_by"] == world.users["ravi"]
    mine = entry_of(await world.tool("ravi", "my_entries"))
    assert mine["status"] == "accepted" and mine["decided_by"] in ("Priya", "Ada")


async def test_who_may_check(world) -> None:
    eid = entry_of(await world.came())["id"]
    # its own person, a manager of another project, finance (a delivery is not theirs), and another company
    assert (await world.http.post(f"/ai-entries/{eid}/accept", headers=world.me("ravi"))).status_code == 403
    for who in ("omar", "fay"):
        assert (await world.http.get(f"/ai-entries/{eid}", headers=world.me(who))).status_code == 404
        assert (await world.http.post(f"/ai-entries/{eid}/accept", headers=world.me(who))).status_code == 404
        assert (await world.http.get("/ai-entries?view=check", headers=world.me(who))).json()["items"] == []
    # the AI app's own token opens nothing here
    r = await world.http.post(f"/ai-entries/{eid}/accept", headers={"Authorization": f"Bearer {world.tokens['priya']}"})
    assert r.status_code in (401, 403) and await world.receipts() == 0


async def test_sent_back_with_a_reason_the_person_sees(world) -> None:
    eid = entry_of(await world.came())["id"]
    assert (await world.http.post(f"/ai-entries/{eid}/send-back", headers=world.me("priya"), json={"reason": " "})
            ).status_code == 422
    r = await world.http.post(f"/ai-entries/{eid}/send-back", headers=world.me("priya"), json={"reason": "It was 40 bags"})
    assert r.status_code == 200 and r.json()["status"] == "sent_back"
    assert (await world.http.post(f"/ai-entries/{eid}/accept", headers=world.me("ada"))).status_code == 409
    text_ = (await world.tool("ravi", "my_entries"))["content"][0]["text"]
    assert "It was 40 bags" in text_ and "Priya" in text_
    inbox = (await world.http.get("/approvals/waiting", headers=world.me("ravi"))).json()["items"]
    assert [i["detail"] for i in inbox if i["kind"] == "ai_entry"] == ["It was 40 bags"]
    assert (await world.http.post(f"/ai-entries/{eid}/seen", headers=world.me("ravi"))).status_code == 200
    inbox = (await world.http.get("/approvals/waiting", headers=world.me("ravi"))).json()["items"]
    assert [i for i in inbox if i["kind"] == "ai_entry"] == []
    assert entry_of(await world.came())["status"] == "pending"  # sending it again after that is a new entry
    assert await world.receipts() == 0


async def test_the_company_can_count_at_once(world) -> None:
    r = await world.http.put("/company/settings", headers=world.me("ada"), json={"key": "ai_app_entries", "value": "maybe"})
    assert r.status_code in (400, 422)
    r = await world.http.put("/company/settings", headers=world.me("ravi"), json={"key": "ai_app_entries", "value": "count"})
    assert r.status_code == 403
    await world.mode("count")
    shown = entry_of(await world.came())
    assert shown["status"] == "unchecked" and shown["counted"] is True and await world.receipts() == 1
    r = await world.http.post(f"/ai-entries/{shown['id']}/accept", headers=world.me("priya"))
    assert r.json()["status"] == "accepted" and await world.receipts() == 1  # checked, not saved again


async def test_someone_who_may_check_it_saves_at_once(world) -> None:
    assert entry_of(await world.came("priya"))["status"] == "saved" and await world.receipts() == 1
    assert (await world.http.get("/ai-entries?view=check", headers=world.me("ada"))).json()["items"] == []


async def test_the_same_entry_twice_is_one(world) -> None:
    both = await asyncio.gather(world.came(), world.came())
    assert entry_of(both[0])["id"] == entry_of(both[1])["id"]
    assert entry_of(await world.came(is_another=True))["id"] != entry_of(both[0])["id"]
    assert entry_of(await world.came(quantity=20, said="20 bags cement came"))["id"] != entry_of(both[0])["id"]


async def test_checks_against_their_words_and_the_lists(world) -> None:
    assert entry_of(await world.came())["flags"] == []
    assert any("60" in f for f in entry_of(await world.came(quantity=60))["flags"])
    assert any("Cement" in f for f in entry_of(await world.came(quantity=70, said="70 loads sand came"))["flags"])
    for wrong in ({"quantity": 0}, {"quantity": "lots"}):
        assert (await world.came(**wrong))["isError"] is True
    near = await world.tool("ada", "add_material", name="Cemant", default_unit_id=str(world.bag))
    assert near["isError"] is True and "Cement" in near["content"][0]["text"]


async def test_a_site_role_cannot_queue_an_office_decision(world) -> None:
    r = await world.tool("ravi", "pay_supplier", vendor_id=str(uuid.uuid4()), amount=5000)
    assert r["isError"] is True and "office" in r["content"][0]["text"]
    r = await world.tool("ravi", "record_receipt", project_id=str(world.other_project), material_id=str(world.cement),
                         unit_id=str(world.bag), quantity=5, occurred_date="2026-12-20", said="5 bags")
    assert r["isError"] is True
    assert await world.sql("SELECT id FROM ai_app_entries WHERE organization_id = :o", o=world.org) == []


async def test_accept_that_cannot_be_saved_keeps_waiting(world) -> None:
    eid = entry_of(await world.came())["id"]
    await world.sql("UPDATE users SET status = 'inactive' WHERE id = :u", u=world.users["ravi"])
    r = await world.http.post(f"/ai-entries/{eid}/accept", headers=world.me("priya"))
    assert r.status_code == 409 and "no longer active" in r.json()["detail"]
    assert (await world.http.get(f"/ai-entries/{eid}", headers=world.me("priya"))).json()["status"] == "pending"


async def test_withdraw_only_ones_own(world) -> None:
    eid = entry_of(await world.came())["id"]
    assert (await world.tool("priya", "withdraw_entry", entry_id=eid))["isError"] is True
    assert entry_of(await world.tool("ravi", "withdraw_entry", entry_id=eid))["status"] == "withdrawn"
    assert (await world.http.post(f"/ai-entries/{eid}/accept", headers=world.me("priya"))).status_code == 409


async def test_a_problem_keeps_the_time_it_was_reported(world) -> None:
    eid = entry_of(await world.tool("ravi", "report_issue", project_id=str(world.project), site_id=str(world.site),
                                    issue_type="WEATHER", severity="LOW", narrative="Rain", said="rain"))["id"]
    await world.sql("UPDATE ai_app_entries SET created_at = now() - interval '2 days' WHERE id = :i", i=uuid.UUID(eid))
    r = await world.http.post(f"/ai-entries/{eid}/accept", headers=world.me("priya"))
    assert r.status_code == 200, r.text
    [issue] = await world.sql("SELECT now() - occurred_at > interval '47 hours' AS old FROM site_issues "
                              "WHERE organization_id = :o", o=world.org)
    assert issue["old"] is True


async def test_an_expense_and_its_bill_photo(world, monkeypatch) -> None:
    from PIL import Image

    from mesiri.infrastructure.objectstorage.dependency import get_object_storage
    from mesiri.infrastructure.objectstorage.fake import FakeObjectStorage

    out = io.BytesIO()
    Image.new("RGB", (3000, 2000), "white").save(out, "PNG")
    class Storage(FakeObjectStorage):  # the API hands out only web addresses
        async def generate_presigned_url(self, *args, **kwargs):
            return "https://files.test/bill"

    kept = Storage()
    world.app.dependency_overrides[get_object_storage] = lambda: kept
    sent = entry_of(await world.tool("ravi", "record_expense", project_id=str(world.project), site_id=str(world.site),
                                     amount=1250, occurred_date="2026-12-20", description="Diesel",
                                     said="diesel 1,250 rupees"))
    assert sent["flags"] == [] and sent["amount"] in ("1250", "1250.0")

    async def fetched(url, **_):
        return out.getvalue()

    monkeypatch.setattr(photos, "fetch", fetched)
    with_photo = entry_of(await world.tool("ravi", "add_entry_photo", entry_id=sent["id"], photo={
        "download_url": "https://files.oaiusercontent.com/x", "file_id": "f"}))
    assert with_photo["has_photo"] is True
    got = await world.http.get(f"/ai-entries/{sent['id']}/photo", headers=world.me("fay"))
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    assert (await world.http.get(f"/ai-entries/{sent['id']}/photo", headers=world.me("omar"))).status_code == 404
    r = await world.http.post(f"/ai-entries/{sent['id']}/accept", headers=world.me("fay"))
    assert r.status_code == 200 and r.json()["note"] is None, r.text
    [bills] = await world.sql("SELECT count(*) AS n FROM expense_attachments a JOIN expenses e ON e.id = a.expense_id "
                              "WHERE e.organization_id = :o", o=world.org)
    assert bills["n"] == 1
    # the dashboard's own upload, on a delivery: kept with the entry
    eid = entry_of(await world.came())["id"]
    small, _ = photos.fit(out.getvalue())
    r = await world.http.post(f"/ai-entries/{eid}/photo", headers=world.me("ravi"), json={
        "data_base64": base64.b64encode(small).decode(), "content_type": "image/jpeg"})
    assert r.status_code == 200 and r.json()["has_photo"] is True, r.text


async def test_every_reviewed_tool_can_be_described(world) -> None:
    """No tool's arguments break the entry (a held one is only read when somebody opens it)."""
    from ai_connector import entries

    async with world.db.transaction() as conn:
        for tool in mcp_module.connector_tools(world.app).values():
            if tool.is_write:
                props = mcp_module._schema(tool)["properties"]
                body = {f: _example(f, props.get(f) or {}) for f in tool.body_fields if f in props}
                lines = await entries.describe(conn, world.org, body, {p: str(uuid.uuid4()) for p in tool.path_params})
                assert all(isinstance(ln["value"], str) for ln in lines), tool.name
                json.dumps(lines)


def _example(name: str, spec: dict):
    if spec.get("enum"):
        return spec["enum"][0]
    kind = spec.get("type")
    if name.endswith("_id"):
        return str(uuid.uuid4())
    if kind in ("number", "integer"):
        return 2
    if kind == "boolean":
        return True
    if kind == "array":
        item = spec.get("items") or {}
        return [{k: _example(k, v) for k, v in item["properties"].items()} if item.get("properties") else "x"]
    return {} if kind == "object" else "text"
