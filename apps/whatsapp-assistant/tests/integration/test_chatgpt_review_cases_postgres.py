"""AIC-04: OpenAI's reviewer signs in to a demo company with an email and password (no phone, so no code and nobody a
message could reach) and runs the listing's cases. Here the same: the demo is made and reset as the guide says
(docs/ops/chatgpt-listing.md), then each case's tools run through /mcp on a real Postgres."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


async def test_the_listing_cases_on_a_reset_demo_company(monkeypatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    import ai_connector.mcp as mcp_module
    import ai_connector.router as router_module
    from admin.demo import reset_demo
    from agent_api.app import build_api_app
    from ai_connector import oauth
    from ai_connector.store import PostgresConnectorStore
    from mesiri.application.organizations.create_company import NewCompany, create_company
    from mesiri.application.organizations.delete_company import delete_company
    from mesiri.bootstrap.settings import Settings
    from mesiri.domains.audit.actions import AuditActor
    from mesiri.infrastructure.postgres.database import PostgresDatabase

    monkeypatch.setenv("MESIRI_AI_CONNECTOR", "on")
    engine, db = create_async_engine(Settings().postgres.dsn()), PostgresDatabase(Settings().postgres)
    await db.connect()
    email, cid = f"review-{uuid.uuid4().hex[:8]}@example.in", f"mc_{uuid.uuid4().hex}"
    org = None
    try:
        async with engine.begin() as conn:
            org = (await create_company(conn, NewCompany(name="Review Builders", owner_name="Reviewer", owner_email=email,
                                                         owner_password="only-for-this-test", project_name="First"))).organization_id
            await conn.execute(text("INSERT INTO organization_settings (id, organization_id, key, value) VALUES "
                                    "(gen_random_uuid(), :o, 'demo_company', 'true'::jsonb)"), {"o": org})
        done = await reset_demo(engine, db, org, actor=AuditActor(kind="platform_admin", label="Test"))
        org = done.organization_id
        assert done.failed == []
        async with engine.connect() as conn:
            user = (await conn.execute(text("SELECT id, hashed_password, whatsapp_number, (SELECT status FROM organizations o "
                                            "WHERE o.id = organization_id) AS company FROM users WHERE email = :e"), {"e": email})).one()
        from mesiri.domains.identity.auth_service import verify_password

        assert verify_password("only-for-this-test", user.hashed_password)  # the login survives the reset
        assert not user.whatsapp_number and user.company == "active"  # not a trial that ends mid-review

        app = build_api_app(db)
        app.include_router(router_module.router)
        app.include_router(mcp_module.router)
        store = PostgresConnectorStore(db)
        await store.add_client(cid, "AIC-04 test", ["https://chatgpt.com/cb"])
        grant = await store.grant(await store.add_grant(str(org), str(user.id), cid, "read write"))
        head = {"Authorization": f"Bearer {oauth.access_token(grant)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.test") as http:
            async def call(name: str, **arguments):
                r = (await http.post("/mcp", headers=head, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                    "name": name, "arguments": arguments}})).json()["result"]
                assert r["isError"] is False, (name, r)
                assert "gstin" not in r["content"][0]["text"].lower()
                return r

            async def data(name: str, **arguments):
                return json.loads((await call(name, **arguments))["content"][0]["text"])

            def rows(found):
                return found if isinstance(found, list) else next(v for v in found.values() if isinstance(v, list))

            projects = {p["name"]: p["id"] for p in rows(await data("list_projects"))}
            assert set(projects) == {"Green Villa", "Lake View Apartments"}
            sites = {s["name"]: s["id"] for s in rows(await data("list_sites", project_id=projects["Green Villa"]))}
            assert set(sites) == {"Main block", "Annex"}
            place = {"project_id": projects["Green Villa"], "site_id": sites["Main block"]}

            assert "ement" in (await call("stock_levels", **place))["content"][0]["text"]
            cement = next(m for m in rows(await data("search_materials", q="cement")) if "ement" in m["name"])
            units = rows(await data("list_units"))
            bag = next(u for u in units if "bag" in json.dumps(u).lower())
            from mesiri.domains.shared import clock

            entry = (await call("record_receipt", **place, material_id=cement["id"], quantity=50, unit_id=bag["id"],
                                supplier="Malabar Cements Agency", occurred_date=clock.today().isoformat(),
                                said="50 bags of cement came to Main block from Malabar Cements Agency"))
            assert entry["structuredContent"]["entries"][0]["status"] == "saved", entry
            issues = (await call("list_issues", project_id=projects["Lake View Apartments"]))["content"][0]["text"]
            assert "open" in issues.lower()
            assert (await call("supplier_payables"))["content"][0]["text"] not in ("", "[]", "{}")
    finally:
        async with engine.begin() as conn:
            if org:
                await delete_company(conn, org)
            await conn.execute(text("DELETE FROM oauth_clients WHERE client_id = :c"), {"c": cid})
        await db.disconnect()
        await engine.dispose()
