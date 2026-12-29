"""AIC-01 / AIC-02: OAuth 2.1 sign-in for AI apps, and the person's own list of connected apps.

The flow, as ChatGPT / Claude / Gemini run it:

1. ``POST /mcp`` with no token -> 401 naming ``/.well-known/oauth-protected-resource``, which names this server.
2. ``POST /oauth/register``: the app registers itself (dynamic client registration), redirect hosts limited.
3. ``GET /oauth/authorize`` -> the dashboard's ``/connect`` page: the person signs in the usual way (WhatsApp
   code or password) and sees "ChatGPT wants to use Mesiri as <name> at <company>: look things up and record
   updates (it asks you before saving)". A grant's scope is ``read write``; one made before writes stays ``read``.
4. Allow -> ``POST /oauth/consent`` (with their dashboard login) -> a one-time code back to the app.
5. ``POST /oauth/token``: code + PKCE verifier -> access token (1 h, ``/mcp`` only) + refresh token.

Settings -> AI apps lists the person's grants (``GET /me/ai-apps``) and disconnects one (``DELETE``).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ai_connector import oauth
from ai_connector.store import ConnectorStore, PostgresConnectorStore

_log = logging.getLogger(__name__)

router = APIRouter(tags=["ai-connector"])

MODULE = "ai_apps"
#: What a connected app can do, as the consent page and Settings say it.
CAN = "look things up and send entries, as you (it asks you first; the office may check them)"
_ACTIVE = "active"


def require_on() -> None:
    """Off until ``MESIRI_AI_CONNECTOR=on``: every connector path answers 404, as if it did not exist."""
    if not oauth.enabled():
        raise HTTPException(status_code=404, detail="Not Found")


def store_for(request: Request) -> ConnectorStore:
    store = getattr(request.app.state, "ai_connector_store", None)
    if store is not None:
        return store
    from mesiri.domains.shared.modules import database_for

    database = database_for(request)
    if database is None:
        raise HTTPException(status_code=503, detail="No database")
    return PostgresConnectorStore(database)


async def module_on(request: Request, organization_id: str) -> bool:
    """The company's ``ai_apps`` module (control panel, off by default)."""
    from mesiri.domains.organizations import settings as org_settings
    from mesiri.domains.shared.modules import read_enabled_modules

    try:
        org = uuid.UUID(organization_id)
    except ValueError:
        return False
    return org_settings.module_enabled(MODULE, await read_enabled_modules(request, org))


def grant_usable(grant: dict[str, Any] | None) -> bool:
    """Not revoked, and the person is still active in the same company. Checked on every refresh and every call,
    so removing someone from the company (or disconnecting the app) stops it at once."""
    return bool(grant and grant.get("revoked_at") is None and grant.get("user_status") == _ACTIVE
                and str(grant.get("user_organization_id") or "") == str(grant.get("organization_id"))
                and grant.get("role"))


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        return ""
    return authorization[7:].strip()


async def _dashboard_person(request: Request, authorization: str | None) -> dict[str, Any]:
    """The signed-in dashboard person, re-read from the database (active, same company as the token)."""
    claims = oauth.read_dashboard_token(_bearer(authorization))
    if claims is None:
        raise HTTPException(status_code=401, detail="Sign in to Mesiri first.")
    person = await store_for(request).user(str(claims["sub"]))
    if (person is None or person.get("status") != _ACTIVE
            or str(person.get("organization_id") or "") != str(claims["org"])):
        raise HTTPException(status_code=401, detail="Sign in to Mesiri first.")
    return person


def _oauth_error(error: str, description: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": error, "error_description": description}, status_code=status,
                        headers={"Cache-Control": "no-store"})


def _with_query(uri: str, params: dict[str, str]) -> str:
    parts = urlsplit(uri)
    query = "&".join(q for q in (parts.query, urlencode(params)) if q)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


# ---------------------------------------------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------------------------------------------
@router.get("/.well-known/oauth-protected-resource", include_in_schema=False)
@router.get("/.well-known/oauth-protected-resource/mcp", include_in_schema=False)
async def protected_resource() -> JSONResponse:
    require_on()
    return JSONResponse(oauth.protected_resource_metadata())


@router.get("/.well-known/oauth-authorization-server", include_in_schema=False)
@router.get("/.well-known/oauth-authorization-server/mcp", include_in_schema=False)
@router.get("/.well-known/openid-configuration", include_in_schema=False)
async def authorization_server() -> JSONResponse:
    require_on()
    return JSONResponse(oauth.authorization_server_metadata())


@router.get("/.well-known/openai-apps-challenge", include_in_schema=False)
async def openai_domain_check() -> Any:
    """ChatGPT's app review checks Mesiri owns the domain: the token OpenAI's portal gives, as plain text, from
    ``MESIRI_OPENAI_APPS_CHALLENGE`` (not a secret: it is shown to anyone who asks, as OpenAI requires)."""
    import os

    from fastapi.responses import PlainTextResponse

    require_on()
    value = (os.environ.get("MESIRI_OPENAI_APPS_CHALLENGE") or "").strip()
    if not value:
        raise HTTPException(status_code=404, detail="Not Found")
    return PlainTextResponse(value)


# ---------------------------------------------------------------------------------------------------------------
# Registration, authorize, consent, token, revoke
# ---------------------------------------------------------------------------------------------------------------
@router.post("/oauth/register", include_in_schema=False)
async def register(request: Request) -> JSONResponse:
    require_on()
    try:
        body = await request.json()
    except ValueError:
        return _oauth_error("invalid_client_metadata", "The body must be JSON.")
    if not isinstance(body, dict):
        return _oauth_error("invalid_client_metadata", "The body must be a JSON object.")
    uris = body.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > 10 or not all(isinstance(u, str) for u in uris):
        return _oauth_error("invalid_redirect_uri", "Give 1 to 10 redirect_uris.")
    refused = [u for u in uris if not oauth.redirect_allowed(u)]
    if refused:
        return _oauth_error("invalid_redirect_uri", f"Redirect not allowed: {refused[0]}")
    method = body.get("token_endpoint_auth_method") or "none"
    if method != "none":
        return _oauth_error("invalid_client_metadata", "Only public clients (token_endpoint_auth_method none).")
    name = str(body.get("client_name") or "").strip()[:80] or oauth.redirect_host(uris[0])
    client_id = f"mc_{uuid.uuid4().hex}"
    await store_for(request).add_client(client_id, name, uris)
    _log.info("ai_connector.register client=%s name=%r hosts=%s", client_id, name,
              sorted({oauth.redirect_host(u) for u in uris}))
    return JSONResponse(status_code=201, content={
        "client_id": client_id,
        "client_id_issued_at": int(datetime.now(UTC).timestamp()),
        "client_name": name,
        "redirect_uris": uris,
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "scope": oauth.GRANT_SCOPE,
    })


def _error_page(message: str) -> HTMLResponse:
    from html import escape

    return HTMLResponse(status_code=400, content=(
        "<!doctype html><meta charset=utf-8><title>Mesiri</title>"
        "<body style='font-family:system-ui;max-width:32rem;margin:4rem auto;padding:0 1rem'>"
        f"<h1>Mesiri could not connect this app</h1><p>{escape(message)}</p></body>"))


async def _checked_client(request: Request, client_id: str, redirect_uri: str) -> dict[str, Any] | None:
    client = await store_for(request).client(client_id) if client_id else None
    if client is None:
        return None
    uris = client.get("redirect_uris") or []
    if isinstance(uris, str):
        uris = json.loads(uris)
    return client if redirect_uri in uris else None


@router.get("/oauth/authorize", include_in_schema=False)
async def authorize(request: Request) -> Any:
    """Checks the request, then hands it to the dashboard's ``/connect`` page, which signs the person in."""
    require_on()
    q = request.query_params
    client_id, redirect_uri = q.get("client_id", ""), q.get("redirect_uri", "")
    if await _checked_client(request, client_id, redirect_uri) is None:
        # Never redirect to an address that is not the app's own registered one.
        return _error_page("This app is not registered with Mesiri, or its return address does not match.")
    state = q.get("state")
    back = {"state": state} if state else {}
    if q.get("response_type") != "code":
        return RedirectResponse(_with_query(redirect_uri, {"error": "unsupported_response_type", **back}), 302)
    if q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
        return RedirectResponse(_with_query(redirect_uri, {
            "error": "invalid_request", "error_description": "PKCE S256 is required", **back}), 302)
    keep = {k: v for k, v in q.items() if k in (
        "client_id", "redirect_uri", "code_challenge", "code_challenge_method", "state", "scope")}
    return RedirectResponse(f"{oauth.dashboard_url()}/connect?{urlencode(keep)}", 302)


@router.get("/oauth/consent", include_in_schema=False)
async def consent_info(request: Request, client_id: str = "", redirect_uri: str = "",
                       authorization: str | None = Header(None)) -> dict[str, Any]:
    """What the consent page shows: which app, where it sends them back, as whom, and whether it is allowed."""
    require_on()
    client = await _checked_client(request, client_id, redirect_uri)
    if client is None:
        raise HTTPException(status_code=400, detail="This app is not registered with Mesiri.")
    person = await _dashboard_person(request, authorization)
    return {
        "client_name": client.get("client_name") or "",
        "redirect_host": oauth.redirect_host(redirect_uri),
        "person": person.get("full_name") or "",
        "company": person.get("organization_name") or "",
        "allowed": await module_on(request, str(person["organization_id"])),
        "scope": oauth.GRANT_SCOPE,
        "can": CAN,
    }


@router.post("/oauth/consent", include_in_schema=False)
async def consent(request: Request, authorization: str | None = Header(None)) -> dict[str, str]:
    """Allow or deny. Answers where the browser goes next (the app's own address, with the code or the refusal)."""
    require_on()
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Bad request.")
    client_id, redirect_uri = str(body.get("client_id") or ""), str(body.get("redirect_uri") or "")
    if await _checked_client(request, client_id, redirect_uri) is None:
        raise HTTPException(status_code=400, detail="This app is not registered with Mesiri.")
    person = await _dashboard_person(request, authorization)
    state = body.get("state")
    back = {"state": str(state)} if state else {}
    if not body.get("allow"):
        return {"redirect_to": _with_query(redirect_uri, {"error": "access_denied", **back})}
    if not await module_on(request, str(person["organization_id"])):
        raise HTTPException(status_code=403, detail="AI apps are not switched on for your company.")
    challenge = str(body.get("code_challenge") or "")
    if body.get("code_challenge_method") != "S256" or not challenge:
        raise HTTPException(status_code=400, detail="PKCE S256 is required.")
    store = store_for(request)
    grant_id = await store.add_grant(str(person["organization_id"]), str(person["id"]), client_id, oauth.GRANT_SCOPE)
    code = oauth.new_secret("mcode")
    await store.add_code(oauth.digest(code), grant_id, redirect_uri, challenge, oauth.code_expiry())
    _log.info("ai_connector.grant user=%s org=%s client=%s grant=%s", person["id"], person["organization_id"],
              client_id, grant_id)
    return {"redirect_to": _with_query(redirect_uri, {"code": code, **back})}


async def _form(request: Request) -> dict[str, str]:
    raw = await request.body()
    if "json" in (request.headers.get("content-type") or ""):
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            return {}
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    from urllib.parse import parse_qsl

    return dict(parse_qsl(raw.decode("utf-8", "replace"), keep_blank_values=True))


async def _tokens(store: ConnectorStore, grant: dict[str, Any]) -> JSONResponse:
    refresh = oauth.new_secret("mrt")
    await store.set_refresh(str(grant["id"]), oauth.digest(refresh))
    return JSONResponse({
        "access_token": oauth.access_token(grant),
        "token_type": "Bearer",
        "expires_in": oauth.ACCESS_MINUTES * 60,
        "refresh_token": refresh,
        "scope": str(grant.get("scope") or oauth.SCOPE_READ),
    }, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


@router.post("/oauth/token", include_in_schema=False)
async def token(request: Request) -> JSONResponse:
    require_on()
    form = await _form(request)
    store = store_for(request)
    kind = form.get("grant_type")
    if kind == "authorization_code":
        row = await store.take_code(oauth.digest(form.get("code", "")))
        if row is None:
            return _oauth_error("invalid_grant", "The code is wrong or already used.")
        expires = row["expires_at"]
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        grant = await store.grant(str(row["grant_id"]))
        if (expires < datetime.now(UTC) or row["redirect_uri"] != form.get("redirect_uri")
                or grant is None or grant["client_id"] != form.get("client_id")
                or not oauth.pkce_matches(form.get("code_verifier", ""), row["code_challenge"])):
            if grant is not None:
                await store.revoke(str(grant["id"]))
            return _oauth_error("invalid_grant", "The code does not match this request.")
        if not grant_usable(grant):
            return _oauth_error("invalid_grant", "This sign-in is no longer valid.")
        return await _tokens(store, grant)
    if kind == "refresh_token":
        grant = await store.grant_by_refresh(oauth.digest(form.get("refresh_token", "")))
        if grant is None or grant["client_id"] != form.get("client_id") or not grant_usable(grant):
            return _oauth_error("invalid_grant", "Sign in to Mesiri again.")
        return await _tokens(store, grant)
    return _oauth_error("unsupported_grant_type", "Use authorization_code or refresh_token.")


@router.post("/oauth/revoke", include_in_schema=False)
async def revoke(request: Request) -> JSONResponse:
    """RFC 7009: always 200. A refresh token or an access token ends its grant."""
    require_on()
    form = await _form(request)
    value = form.get("token", "")
    store = store_for(request)
    grant = await store.grant_by_refresh(oauth.digest(value)) if value else None
    if grant is not None:
        await store.revoke(str(grant["id"]))
    elif (claims := oauth.read_access_token(value)) is not None:
        await store.revoke(str(claims["gid"]))
    return JSONResponse({}, status_code=200)


# ---------------------------------------------------------------------------------------------------------------
# Settings -> AI apps
# ---------------------------------------------------------------------------------------------------------------
@router.get("/me/ai-apps", include_in_schema=False)
async def my_ai_apps(request: Request, authorization: str | None = Header(None)) -> dict[str, Any]:
    if not oauth.enabled():
        return {"available": False, "allowed": False, "connect_url": "", "apps": []}
    person = await _dashboard_person(request, authorization)
    grants = await store_for(request).grants_of(str(person["id"]))
    return {
        "available": True,
        "allowed": await module_on(request, str(person["organization_id"])),
        "connect_url": f"{oauth.public_api_url()}/mcp",
        "can": CAN,
        "apps": [{
            "id": g["id"],
            "name": g.get("client_name") or "AI app",
            "can_record": oauth.SCOPE_WRITE in str(g.get("scope") or "").split(),
            "connected_at": g["created_at"].isoformat() if g.get("created_at") else None,
            "last_used_at": g["last_used_at"].isoformat() if g.get("last_used_at") else None,
        } for g in grants],
    }


@router.delete("/me/ai-apps/{grant_id}", include_in_schema=False, status_code=204)
async def disconnect_ai_app(grant_id: str, request: Request, authorization: str | None = Header(None)) -> None:
    require_on()
    person = await _dashboard_person(request, authorization)
    if not await store_for(request).revoke(grant_id, user_id=str(person["id"])):
        raise HTTPException(status_code=404, detail="Not connected.")
    _log.info("ai_connector.disconnect user=%s grant=%s", person["id"], grant_id)
