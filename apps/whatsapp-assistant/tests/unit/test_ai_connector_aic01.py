"""AIC-01 / AIC-02: Mesiri in ChatGPT, Claude and Gemini (MCP + OAuth sign-in, look up and record).

The whole sign-in as an AI app runs it (register -> authorize -> consent -> token -> /mcp), against an app with one
real-shaped route (``GET /projects``, as ``ALLOWED`` names it) that answers from the token it is called with, so
the tests show the call is made as the signed-in person. Plus: off by default, redirect hosts, PKCE, one-time codes,
refresh rotation, disconnect, the company's module, a person no longer active, writes (as the person, marked
``via = ai_app``, with an idempotency key; refused on an older read-only grant), and that a connector token
opens nothing on the dashboard's API.
"""

from __future__ import annotations

import base64
import hashlib
import uuid
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

import ai_connector.mcp as mcp_module
import ai_connector.router as router_module
from ai_connector import oauth
from ai_connector.store import MemoryConnectorStore
from mesiri.domains.identity.auth_service import ALGORITHM, SECRET_KEY, create_access_token

ORG_A, ORG_B = str(uuid.uuid4()), str(uuid.uuid4())
USER_A, USER_B = str(uuid.uuid4()), str(uuid.uuid4())
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()


class AliasIn(BaseModel):
    alias: str


def _app(store: MemoryConnectorStore) -> FastAPI:
    app = FastAPI()
    app.include_router(router_module.router)
    app.include_router(mcp_module.router)

    @app.get("/projects")
    async def list_projects(authorization: str | None = Header(None)):  # the dashboard's way of reading a token
        try:
            claims = jwt.decode((authorization or "")[7:], SECRET_KEY, algorithms=[ALGORITHM])
        except jwt.PyJWTError as exc:
            raise HTTPException(status_code=401, detail="Could not validate credentials") from exc
        return [{"name": f"Project of {claims['org']}", "seen_by": claims["sub"], "role": claims["role"]}]

    @app.post("/materials/{material_id}/aliases", status_code=201)
    async def add_material_alias(material_id: str, body: AliasIn, authorization: str | None = Header(None),
                                 idempotency_key: str | None = Header(None)):  # the shape ALLOWED names
        claims = jwt.decode((authorization or "")[7:], SECRET_KEY, algorithms=[ALGORITHM])
        app.state.saved.append({"material_id": material_id, "alias": body.alias, "via": claims.get("via"),
                                "sub": claims["sub"], "key": idempotency_key})
        return {"id": "a1", "alias": body.alias}

    app.state.saved = []
    app.state.ai_connector_store = store
    return app


@pytest.fixture
def store(monkeypatch) -> MemoryConnectorStore:
    monkeypatch.setenv("MESIRI_AI_CONNECTOR", "on")
    monkeypatch.setenv("MESIRI_PUBLIC_API_URL", "https://api.example.test")
    monkeypatch.setenv("MESIRI_DASHBOARD_URL", "https://app.example.test")
    s = MemoryConnectorStore()
    s.users[USER_A] = {"id": USER_A, "organization_id": ORG_A, "role": "SITE_ENGINEER", "full_name": "Ravi",
                       "status": "active", "organization_name": "Acme Builders"}
    s.users[USER_B] = {"id": USER_B, "organization_id": ORG_B, "role": "ADMIN", "full_name": "Meera",
                       "status": "active", "organization_name": "Other Co"}
    on = {ORG_A, ORG_B}

    async def module_on(_request, org: str) -> bool:
        return org in on

    monkeypatch.setattr(router_module, "module_on", module_on)
    monkeypatch.setattr(mcp_module, "module_on", module_on)
    s.modules_on = on  # type: ignore[attr-defined]
    return s


def _client(store: MemoryConnectorStore, app: FastAPI | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app or _app(store)), base_url="https://api.example.test")


def _dashboard_token(user: str, org: str, **extra) -> str:
    return create_access_token({"sub": user, "org": org, "role": "SITE_ENGINEER", "name": "x", **extra})


async def _register(http: httpx.AsyncClient, uri: str = CALLBACK) -> httpx.Response:
    return await http.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [uri]})


async def _sign_in(http: httpx.AsyncClient, user: str = USER_A, org: str = ORG_A) -> tuple[str, dict]:
    client_id = (await _register(http)).json()["client_id"]
    consent = await http.post("/oauth/consent", headers={"Authorization": f"Bearer {_dashboard_token(user, org)}"},
                              json={"client_id": client_id, "redirect_uri": CALLBACK, "allow": True,
                                    "code_challenge": CHALLENGE, "code_challenge_method": "S256", "state": "s1"})
    assert consent.status_code == 200, consent.text
    back = parse_qs(urlsplit(consent.json()["redirect_to"]).query)
    assert back["state"] == ["s1"]
    tokens = await http.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": back["code"][0], "redirect_uri": CALLBACK,
        "client_id": client_id, "code_verifier": VERIFIER})
    assert tokens.status_code == 200, tokens.text
    return client_id, tokens.json()


async def _rpc(http: httpx.AsyncClient, token: str, method: str, params: dict | None = None) -> httpx.Response:
    return await http.post("/mcp", headers={"Authorization": f"Bearer {token}"},
                           json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


# -- off by default ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("method,path", [
    ("POST", "/mcp"), ("GET", "/.well-known/oauth-protected-resource"),
    ("GET", "/.well-known/oauth-authorization-server"), ("POST", "/oauth/register"), ("GET", "/oauth/authorize"),
    ("POST", "/oauth/token"), ("POST", "/oauth/consent")])
async def test_everything_is_404_until_switched_on(monkeypatch, method, path) -> None:
    monkeypatch.delenv("MESIRI_AI_CONNECTOR", raising=False)
    async with _client(MemoryConnectorStore()) as http:
        assert (await http.request(method, path)).status_code == 404


async def test_ai_apps_page_says_not_available_when_off(monkeypatch) -> None:
    monkeypatch.delenv("MESIRI_AI_CONNECTOR", raising=False)
    async with _client(MemoryConnectorStore()) as http:
        assert (await http.get("/me/ai-apps")).json()["available"] is False


# -- discovery -------------------------------------------------------------------------------------------------
async def test_no_token_points_the_app_at_the_sign_in(store) -> None:
    async with _client(store) as http:
        r = await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert r.status_code == 401
        assert 'resource_metadata="https://api.example.test/.well-known/oauth-protected-resource"' in \
            r.headers["www-authenticate"]
        resource = (await http.get("/.well-known/oauth-protected-resource")).json()
        assert resource["resource"] == "https://api.example.test/mcp"
        server = (await http.get("/.well-known/oauth-authorization-server")).json()
        assert server["code_challenge_methods_supported"] == ["S256"]
        assert server["registration_endpoint"] == "https://api.example.test/oauth/register"


# -- registration and authorize ---------------------------------------------------------------------------------
@pytest.mark.parametrize("uri", ["https://evil.example.com/cb", "http://claude.ai/cb", "https://claude.ai.evil.com/cb",
                                 "javascript:alert(1)", "https://user@claude.ai/cb"])
async def test_redirect_outside_the_ai_apps_is_refused(store, uri) -> None:
    async with _client(store) as http:
        r = await _register(http, uri)
        assert r.status_code == 400 and r.json()["error"] == "invalid_redirect_uri"


@pytest.mark.parametrize("uri", [CALLBACK, "https://chatgpt.com/connector_platform_oauth_redirect",
                                 "https://platform.openai.com/apps-manage/oauth",
                                 "http://localhost:7777/oauth/callback", "http://127.0.0.1:33418/callback"])
def test_ai_app_and_local_redirects_are_allowed(store, uri) -> None:
    assert oauth.redirect_allowed(uri)


def test_extra_redirect_host_from_env(store, monkeypatch) -> None:
    assert not oauth.redirect_allowed("https://vertexaisearch.cloud.google.com/oauth-redirect")
    monkeypatch.setenv("MESIRI_AI_CONNECTOR_REDIRECT_HOSTS", "vertexaisearch.cloud.google.com")
    assert oauth.redirect_allowed("https://vertexaisearch.cloud.google.com/oauth-redirect")


async def test_authorize_hands_over_to_the_dashboard(store) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        r = await http.get("/oauth/authorize", params={
            "response_type": "code", "client_id": cid, "redirect_uri": CALLBACK, "code_challenge": CHALLENGE,
            "code_challenge_method": "S256", "state": "abc"})
        assert r.status_code == 302
        assert r.headers["location"].startswith("https://app.example.test/connect?")
        assert "state=abc" in r.headers["location"]


async def test_authorize_never_redirects_to_an_unregistered_address(store) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        r = await http.get("/oauth/authorize", params={
            "response_type": "code", "client_id": cid, "redirect_uri": "https://claude.ai/other",
            "code_challenge": CHALLENGE, "code_challenge_method": "S256"})
        assert r.status_code == 400 and "location" not in r.headers


async def test_authorize_without_pkce_goes_back_with_an_error(store) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        r = await http.get("/oauth/authorize", params={"response_type": "code", "client_id": cid,
                                                        "redirect_uri": CALLBACK, "state": "z"})
        assert r.status_code == 302 and "error=invalid_request" in r.headers["location"]


# -- consent ---------------------------------------------------------------------------------------------------
async def test_consent_page_says_who_and_what(store) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        r = await http.get("/oauth/consent", params={"client_id": cid, "redirect_uri": CALLBACK},
                           headers={"Authorization": f"Bearer {_dashboard_token(USER_A, ORG_A)}"})
        assert r.json() | {} == {"client_name": "Claude", "redirect_host": "claude.ai", "person": "Ravi",
                                 "company": "Acme Builders", "allowed": True, "scope": "read write",
                                 "can": "look things up and record updates, as you (it asks you before saving)"}


@pytest.mark.parametrize("token", [
    "", "not-a-jwt", _dashboard_token(USER_A, ORG_A, sandbox="sample"),  # a sample company's token
    _dashboard_token(USER_A, ORG_B),  # the token's company is not the person's
])
async def test_consent_needs_the_persons_own_login(store, token) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        r = await http.post("/oauth/consent", headers={"Authorization": f"Bearer {token}"}, json={
            "client_id": cid, "redirect_uri": CALLBACK, "allow": True, "code_challenge": CHALLENGE,
            "code_challenge_method": "S256"})
        assert r.status_code == 401


async def test_deny_goes_back_with_access_denied_and_no_grant(store) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        r = await http.post("/oauth/consent", headers={"Authorization": f"Bearer {_dashboard_token(USER_A, ORG_A)}"},
                            json={"client_id": cid, "redirect_uri": CALLBACK, "allow": False, "state": "q"})
        assert "error=access_denied" in r.json()["redirect_to"] and "state=q" in r.json()["redirect_to"]
        assert store.grants == {}


async def test_company_without_the_module_cannot_connect(store) -> None:
    store.modules_on.discard(ORG_A)  # type: ignore[attr-defined]
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        r = await http.post("/oauth/consent", headers={"Authorization": f"Bearer {_dashboard_token(USER_A, ORG_A)}"},
                            json={"client_id": cid, "redirect_uri": CALLBACK, "allow": True,
                                  "code_challenge": CHALLENGE, "code_challenge_method": "S256"})
        assert r.status_code == 403


# -- token -----------------------------------------------------------------------------------------------------
async def test_wrong_verifier_fails_and_ends_the_grant(store) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        consent = await http.post(
            "/oauth/consent", headers={"Authorization": f"Bearer {_dashboard_token(USER_A, ORG_A)}"},
            json={"client_id": cid, "redirect_uri": CALLBACK, "allow": True, "code_challenge": CHALLENGE,
                  "code_challenge_method": "S256"})
        code = parse_qs(urlsplit(consent.json()["redirect_to"]).query)["code"][0]
        r = await http.post("/oauth/token", data={"grant_type": "authorization_code", "code": code,
                                                  "redirect_uri": CALLBACK, "client_id": cid,
                                                  "code_verifier": "w" * 64})
        assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
        assert all(g["revoked_at"] is not None for g in store.grants.values())


async def test_a_code_works_once(store) -> None:
    async with _client(store) as http:
        cid = (await _register(http)).json()["client_id"]
        consent = await http.post(
            "/oauth/consent", headers={"Authorization": f"Bearer {_dashboard_token(USER_A, ORG_A)}"},
            json={"client_id": cid, "redirect_uri": CALLBACK, "allow": True, "code_challenge": CHALLENGE,
                  "code_challenge_method": "S256"})
        code = parse_qs(urlsplit(consent.json()["redirect_to"]).query)["code"][0]
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK, "client_id": cid,
                "code_verifier": VERIFIER}
        assert (await http.post("/oauth/token", data=form)).status_code == 200
        assert (await http.post("/oauth/token", data=form)).status_code == 400


async def test_refresh_token_is_replaced_each_time(store) -> None:
    async with _client(store) as http:
        cid, tokens = await _sign_in(http)
        first = await http.post("/oauth/token", data={"grant_type": "refresh_token",
                                                      "refresh_token": tokens["refresh_token"], "client_id": cid})
        assert first.status_code == 200 and first.json()["refresh_token"] != tokens["refresh_token"]
        again = await http.post("/oauth/token", data={"grant_type": "refresh_token",
                                                      "refresh_token": tokens["refresh_token"], "client_id": cid})
        assert again.status_code == 400


def test_pkce_rfc7636_example() -> None:
    assert oauth.pkce_matches("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
                              "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
    assert not oauth.pkce_matches("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXl",
                                  "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")


# -- /mcp ------------------------------------------------------------------------------------------------------
async def test_initialize_and_the_tool_list(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        init = (await _rpc(http, tokens["access_token"], "initialize", {"protocolVersion": "2025-06-18"})).json()
        assert init["result"]["protocolVersion"] == "2025-06-18"
        assert "wait for the person's yes" in init["result"]["instructions"]
        listed = {t["name"]: t for t in
                  (await _rpc(http, tokens["access_token"], "tools/list")).json()["result"]["tools"]}
        assert set(listed) == {"list_projects", "add_material_alias"}  # the two ALLOWED routes this app serves
        assert listed["list_projects"]["annotations"]["readOnlyHint"] is True
        write = listed["add_material_alias"]
        assert write["annotations"]["readOnlyHint"] is False  # the host asks the person before calling it
        assert write["description"].startswith("Remembering another name") and "Saves at once" in write["description"]
        assert set(write["inputSchema"]["properties"]) == {"material_id", "alias"}  # no confirm_line, no material_said
        assert set(write["inputSchema"]["required"]) == {"material_id", "alias"}


def test_on_the_real_tool_list_every_route_but_the_photo_ones(store) -> None:
    """Every ALLOWED route on the v3 API app (the same routers the live app mounts), but the ones that need a photo."""
    from agent_api.app import build_api_app
    from agent_api.tools import ALLOWED

    app = build_api_app(database=None)
    tools = mcp_module.connector_tools(app)
    assert set(tools) == {a.name for a in ALLOWED} - mcp_module.NOT_HERE
    assert sum(t.is_write for t in tools.values()) > 60
    for tool in tools.values():  # no tool asks the AI app for a field the WhatsApp code fills itself
        listing = mcp_module._tool_listing(tool)
        assert not set(tool.hidden) & set(listing["inputSchema"]["properties"])
        assert "Saved only after the person confirms" not in listing["description"]


async def test_a_call_is_made_as_the_person_who_signed_in(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        r = (await _rpc(http, tokens["access_token"], "tools/call",
                        {"name": "list_projects", "arguments": {}})).json()["result"]
        assert r["isError"] is False
        assert f"Project of {ORG_A}" in r["content"][0]["text"] and USER_A in r["content"][0]["text"]
        assert ORG_B not in r["content"][0]["text"]
        # the person's role comes from the database, not from anything the AI app sent
        assert "SITE_ENGINEER" in r["content"][0]["text"]


async def test_two_companies_each_see_their_own(store) -> None:
    async with _client(store) as http:
        _, a = await _sign_in(http, USER_A, ORG_A)
        _, b = await _sign_in(http, USER_B, ORG_B)
        text_b = (await _rpc(http, b["access_token"], "tools/call",
                             {"name": "list_projects", "arguments": {}})).json()["result"]["content"][0]["text"]
        assert ORG_B in text_b and ORG_A not in text_b


async def test_a_write_saves_as_the_person_marked_as_an_ai_app(store) -> None:
    app = _app(store)
    async with _client(store, app) as http:
        _, tokens = await _sign_in(http)
        r = (await _rpc(http, tokens["access_token"], "tools/call", {"name": "add_material_alias", "arguments": {
            "material_id": "m-1", "alias": "kambi", "confirm_line": "x", "smuggled": "y"}})).json()["result"]
        assert r["isError"] is False and '"alias": "kambi"' in r["content"][0]["text"]
        [saved] = app.state.saved
        assert saved["material_id"] == "m-1" and saved["alias"] == "kambi"
        assert saved["sub"] == USER_A and saved["via"] == "ai_app"
        assert saved["key"].startswith("ai-app-")


async def test_a_grant_made_before_writes_only_looks_up(store) -> None:
    app = _app(store)
    async with _client(store, app) as http:
        _, tokens = await _sign_in(http)
        for grant in store.grants.values():
            grant["scope"] = "read"
        listed = (await _rpc(http, tokens["access_token"], "tools/list")).json()["result"]["tools"]
        assert [t["name"] for t in listed] == ["list_projects"]
        r = (await _rpc(http, tokens["access_token"], "tools/call", {"name": "add_material_alias", "arguments": {
            "material_id": "m-1", "alias": "kambi"}})).json()["result"]
        assert r["isError"] is True and "connect it again" in r["content"][0]["text"]
        assert app.state.saved == []


async def test_unknown_tool_and_missing_id(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        r = (await _rpc(http, tokens["access_token"], "tools/call", {"name": "no_such_tool", "arguments": {}})).json()
        assert r["result"]["isError"] is True
        r = (await _rpc(http, tokens["access_token"], "tools/call",
                        {"name": "add_material_alias", "arguments": {"alias": "kambi"}})).json()
        assert r["result"]["isError"] is True and "material_id" in r["result"]["content"][0]["text"]


def test_activity_log_names_an_ai_apps_change() -> None:
    from mesiri.http.activity import _source

    assert _source({"via": "ai_app"}, "web") == "ai_app"
    assert _source({}, "web") == "web" and _source({"via": "something"}, "whatsapp") == "whatsapp"


async def test_connector_token_opens_nothing_on_the_dashboard_api(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        r = await http.get("/projects", headers={"Authorization": f"Bearer {tokens['access_token']}"})
        assert r.status_code == 401
        # nor can an AI app approve another one with it
        assert oauth.read_dashboard_token(tokens["access_token"]) is None


async def test_dashboard_token_does_not_open_mcp(store) -> None:
    async with _client(store) as http:
        r = await _rpc(http, _dashboard_token(USER_A, ORG_A), "tools/list")
        assert r.status_code == 401


async def test_disconnect_stops_the_next_call(store) -> None:
    async with _client(store) as http:
        cid, tokens = await _sign_in(http)
        me = {"Authorization": f"Bearer {_dashboard_token(USER_A, ORG_A)}"}
        apps = (await http.get("/me/ai-apps", headers=me)).json()
        assert apps["available"] and apps["connect_url"] == "https://api.example.test/mcp"
        assert [a["name"] for a in apps["apps"]] == ["Claude"]
        # someone else cannot disconnect it
        other = {"Authorization": f"Bearer {_dashboard_token(USER_B, ORG_B)}"}
        assert (await http.delete(f"/me/ai-apps/{apps['apps'][0]['id']}", headers=other)).status_code == 404
        assert (await http.delete(f"/me/ai-apps/{apps['apps'][0]['id']}", headers=me)).status_code == 204
        assert (await _rpc(http, tokens["access_token"], "tools/list")).status_code == 401
        refresh = await http.post("/oauth/token", data={"grant_type": "refresh_token",
                                                        "refresh_token": tokens["refresh_token"], "client_id": cid})
        assert refresh.status_code == 400
        assert (await http.get("/me/ai-apps", headers=me)).json()["apps"] == []


async def test_revoke_endpoint_ends_the_grant(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        assert (await http.post("/oauth/revoke", data={"token": tokens["refresh_token"]})).status_code == 200
        assert (await _rpc(http, tokens["access_token"], "tools/list")).status_code == 401


async def test_person_no_longer_active_is_stopped(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        store.users[USER_A]["status"] = "inactive"
        assert (await _rpc(http, tokens["access_token"], "tools/list")).status_code == 401


async def test_module_switched_off_later_is_stopped(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        store.modules_on.discard(ORG_A)  # type: ignore[attr-defined]
        assert (await _rpc(http, tokens["access_token"], "tools/list")).status_code == 403


async def test_notifications_and_unknown_methods(store) -> None:
    async with _client(store) as http:
        _, tokens = await _sign_in(http)
        auth = {"Authorization": f"Bearer {tokens['access_token']}"}
        note = await http.post("/mcp", headers=auth, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert note.status_code == 202
        assert (await _rpc(http, tokens["access_token"], "ping")).json()["result"] == {}
        assert (await _rpc(http, tokens["access_token"], "nope")).json()["error"]["code"] == -32601
        assert (await http.get("/mcp", headers=auth)).status_code == 405


# -- the app that runs in production --------------------------------------------------------------------------
async def test_mounted_on_the_production_app_with_every_tool(store) -> None:
    """runtime/lifecycle.py's create_app (infra/mesiri.service) serves the connector and every ALLOWED route."""
    from agent_api.tools import ALLOWED
    from runtime.dependencies import Settings
    from runtime.lifecycle import create_app

    app = create_app(settings=Settings(verify_token="x", app_secret="x", access_token="x"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.example.test") as http:
        assert (await http.get("/.well-known/oauth-protected-resource")).status_code == 200
        assert (await http.post("/mcp", json={})).status_code == 401
    assert set(mcp_module.connector_tools(app)) == {a.name for a in ALLOWED} - mcp_module.NOT_HERE


async def test_openai_domain_check(store, monkeypatch) -> None:
    async with _client(store) as http:
        assert (await http.get("/.well-known/openai-apps-challenge")).status_code == 404
        monkeypatch.setenv("MESIRI_OPENAI_APPS_CHALLENGE", "tok-123")
        r = await http.get("/.well-known/openai-apps-challenge")
        assert r.status_code == 200 and r.text == "tok-123" and r.headers["content-type"].startswith("text/plain")
