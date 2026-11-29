"""AIC-01: the connector's store against a real Postgres (migration 0567): register, grant, one-time code, refresh
rotation, last used, revoke (only by its own person), and the person's list. The company it makes is deleted after.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from ai_connector import oauth
from ai_connector.store import PostgresConnectorStore

pytestmark = pytest.mark.integration


@pytest.fixture
async def setup():
    from mesiri.bootstrap.settings import Settings
    from mesiri.infrastructure.postgres.database import PostgresDatabase

    db = PostgresDatabase(Settings().postgres)
    await db.connect()
    org, user, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    async with db.transaction() as conn:
        await conn.execute(text(
            "INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at)"
            " VALUES (:id, 'AIC-01 Builders', 'local', 'default', 'active', now())"), {"id": org})
        for uid, email in ((user, f"aic01-{user}@example.in"), (other, f"aic01-{other}@example.in")):
            await conn.execute(text(
                "INSERT INTO users (id, organization_id, email, hashed_password, full_name, role, status, created_at)"
                " VALUES (:id, :org, :email, 'x', 'Ravi', 'SITE_ENGINEER', 'active', now())"),
                {"id": uid, "org": org, "email": email})
    yield db, str(org), str(user), str(other)
    async with db.transaction() as conn:
        await conn.execute(text("DELETE FROM oauth_clients WHERE client_name = 'AIC-01 test'"))
        await conn.execute(text("DELETE FROM users WHERE organization_id = :org"), {"org": org})
        await conn.execute(text("DELETE FROM organizations WHERE id = :org"), {"org": org})
    await db.disconnect()


async def test_the_whole_life_of_a_grant(setup) -> None:
    db, org, user, other = setup
    store = PostgresConnectorStore(db)
    cid = f"mc_{uuid.uuid4().hex}"
    await store.add_client(cid, "AIC-01 test", ["https://claude.ai/api/mcp/auth_callback"])
    assert (await store.client(cid))["redirect_uris"] == ["https://claude.ai/api/mcp/auth_callback"]
    assert (await store.user(user))["organization_name"] == "AIC-01 Builders"

    gid = await store.add_grant(org, user, cid, "read")
    code = oauth.digest("the-code")
    await store.add_code(code, gid, "https://claude.ai/api/mcp/auth_callback", "ch",
                         datetime.now(UTC) + timedelta(minutes=5))
    taken = await store.take_code(code)
    assert taken["grant_id"] == gid and taken["code_challenge"] == "ch"
    assert await store.take_code(code) is None  # once

    await store.set_refresh(gid, oauth.digest("r1"))
    grant = await store.grant_by_refresh(oauth.digest("r1"))
    assert grant["id"] == gid and grant["role"] == "SITE_ENGINEER" and grant["user_status"] == "active"
    assert grant["user_organization_id"] == org and grant["client_name"] == "AIC-01 test"
    await store.set_refresh(gid, oauth.digest("r2"))
    assert await store.grant_by_refresh(oauth.digest("r1")) is None  # rotated

    await store.touch(gid)
    assert (await store.grant(gid))["last_used_at"] is not None
    assert [g["id"] for g in await store.grants_of(user)] == [gid]

    assert await store.revoke(gid, user_id=other) is False  # not theirs
    assert await store.revoke(gid, user_id=user) is True
    assert (await store.grant(gid))["revoked_at"] is not None
    assert await store.grant_by_refresh(oauth.digest("r2")) is None
    assert await store.grants_of(user) == []
    assert await store.grant("not-a-uuid") is None


async def test_sign_in_and_look_up_end_to_end_on_the_real_api(setup, monkeypatch) -> None:
    """The real routers (agent_api's API app, as v3 uses it) on a real database: the company's module decides, and a
    connected app sees its own company's project and not another company's."""
    import base64
    import hashlib
    import json as _json
    from urllib.parse import parse_qs, urlsplit

    import httpx

    import ai_connector.mcp as mcp_module
    import ai_connector.router as router_module
    from agent_api.app import build_api_app
    from mesiri.domains.identity.auth_service import create_access_token

    db, org, user, _ = setup
    monkeypatch.setenv("MESIRI_AI_CONNECTOR", "on")
    other_org = uuid.uuid4()
    async with db.transaction() as conn:
        await conn.execute(text(
            "INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at)"
            " VALUES (:id, 'AIC-01 Other', 'local', 'default', 'active', now())"), {"id": other_org})
        await conn.execute(text("INSERT INTO projects (id, organization_id, name) VALUES (gen_random_uuid(), :o, :n)"),
                           [{"o": org, "n": "Green Villa AIC"}, {"o": other_org, "n": "Not Yours AIC"}])
        # An admin sees every project of the company (a site engineer only theirs: the API's own access rule).
        await conn.execute(text("UPDATE users SET role = 'ADMIN' WHERE id = :u"), {"u": user})
    try:
        app = build_api_app(db)
        app.include_router(router_module.router)
        app.include_router(mcp_module.router)
        verifier = "q" * 50
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        cb = "https://claude.ai/api/mcp/auth_callback"
        me = {"Authorization": "Bearer " + create_access_token(
            {"sub": user, "org": org, "role": "SITE_ENGINEER", "name": "Ravi"})}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.test") as http:
            cid = (await http.post("/oauth/register", json={"client_name": "AIC-01 test",
                                                            "redirect_uris": [cb]})).json()["client_id"]
            ask = {"client_id": cid, "redirect_uri": cb, "allow": True, "code_challenge": challenge,
                   "code_challenge_method": "S256"}
            # module switched off for the company: refused (on by default since migration 0569)
            async with db.transaction() as conn:
                await conn.execute(text(
                    "INSERT INTO organization_settings (id, organization_id, key, value) VALUES "
                    "(gen_random_uuid(), :o, 'enabled_modules', CAST(:v AS jsonb))"),
                    {"o": org, "v": _json.dumps(["dpr", "materials"])})
            assert (await http.post("/oauth/consent", headers=me, json=ask)).status_code == 403
            async with db.transaction() as conn:
                await conn.execute(text(
                    "UPDATE organization_settings SET value = CAST(:v AS jsonb) "
                    "WHERE organization_id = :o AND key = 'enabled_modules'"),
                    {"o": org, "v": _json.dumps(["dpr", "materials", "ai_apps"])})
            back = (await http.post("/oauth/consent", headers=me, json=ask)).json()["redirect_to"]
            code = parse_qs(urlsplit(back).query)["code"][0]
            tokens = (await http.post("/oauth/token", data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": cb, "client_id": cid,
                "code_verifier": verifier})).json()
            auth = {"Authorization": f"Bearer {tokens['access_token']}"}
            listed = (await http.post("/mcp", headers=auth, json={
                "jsonrpc": "2.0", "id": 1, "method": "tools/list"})).json()["result"]["tools"]
            assert "list_projects" in {t["name"] for t in listed} and len(listed) > 40
            got = (await http.post("/mcp", headers=auth, json={
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "list_projects", "arguments": {}}})).json()["result"]
            assert got["isError"] is False, got
            assert "Green Villa AIC" in got["content"][0]["text"]
            assert "Not Yours AIC" not in got["content"][0]["text"]

            # AIC-02: a save, as the person, through the real route and its checks, logged as an AI app's change
            async with db.transaction() as conn:
                pid = (await conn.execute(text("SELECT id FROM projects WHERE organization_id = :o"),
                                          {"o": org})).scalar_one()
            saved = (await http.post("/mcp", headers=auth, json={
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "add_site", "arguments": {"project_id": str(pid), "name": "Block AIC"}}})).json()
            assert saved["result"]["isError"] is False, saved
            other_pid = None
            async with db.transaction() as conn:
                assert (await conn.execute(text("SELECT count(*) FROM sites WHERE project_id = :p AND name = 'Block AIC'"),
                                           {"p": pid})).scalar_one() == 1
                rows = (await conn.execute(text("SELECT source, route FROM activity_log WHERE organization_id = :o"),
                                           {"o": org})).all()
                # the site, as the AI app's change; the person's own Allow is logged as theirs (this app's source)
                assert sorted((r.source, r.route) for r in rows) == [
                    ("ai_app", "/projects/{project_id}/sites"), ("whatsapp", "/oauth/consent")]
                other_pid = (await conn.execute(text("SELECT id FROM projects WHERE organization_id = :o"),
                                                {"o": other_org})).scalar_one()
            # another company's project: the API refuses, nothing saved there
            refused = (await http.post("/mcp", headers=auth, json={
                "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                "params": {"name": "add_site", "arguments": {"project_id": str(other_pid), "name": "Sneaky"}}})).json()
            assert refused["result"]["isError"] is True
            async with db.transaction() as conn:
                assert (await conn.execute(text("SELECT count(*) FROM sites WHERE name = 'Sneaky'"))).scalar_one() == 0
    finally:
        async with db.transaction() as conn:
            await conn.execute(text("DELETE FROM organization_settings WHERE organization_id = :o"), {"o": org})
            await conn.execute(text("DELETE FROM activity_log WHERE organization_id = :o"), {"o": org})
            await conn.execute(text("DELETE FROM sites WHERE project_id IN (SELECT id FROM projects "
                                    "WHERE organization_id IN (:a, :b))"), {"a": org, "b": other_org})
            await conn.execute(text("DELETE FROM projects WHERE organization_id IN (:a, :b)"),
                               {"a": org, "b": other_org})
            await conn.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": other_org})
