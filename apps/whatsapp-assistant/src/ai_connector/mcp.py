"""AIC-01: ``/mcp``, the Model Context Protocol endpoint ChatGPT, Claude and Gemini call (Streamable HTTP).

Stateless: every ``POST`` is one JSON-RPC message answered with one JSON response (no session id, no event
stream: the spec lets a server answer a request with plain JSON). ``GET`` / ``DELETE`` are 405.

The tools are v3's (``agent_api.tools.ALLOWED``), built from this app's own OpenAPI document by v3's own
``build_tools``, so a route added for WhatsApp is here too with no change in this file. Reads (``GET``) for every
grant; writes (AIC-02, asked 29 Nov 2026: "now write power also") for a grant with the ``write`` scope, saved at
once with an idempotency key, after the host's own approve dialog (write tools are not marked read only). Each call
goes into this same app in process (``agent_api.client.ApiClient``) as the signed-in person, with a 5-minute token
made for that call and marked ``via = ai_app``, so the API's own login, role, project / site access, company checks
and business rules decide, and the Activity log says "AI app".
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from ai_connector import oauth
from ai_connector.router import grant_usable, module_on, require_on, store_for

_log = logging.getLogger(__name__)

router = APIRouter(tags=["ai-connector"])

#: Newest first; an app asking for one of these gets it, any other gets the newest.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
SERVER_INFO = {"name": "mesiri", "title": "Mesiri", "version": "1.0.0"}
#: A tool's answer is cut here: a model gains nothing from a page of JSON it cannot read in one go.
MAX_RESULT_CHARS = 60_000

INSTRUCTIONS = """\
Mesiri is a construction company's site records: projects and sites, daily progress (DPR), labour and attendance,
materials (received, used, stock, requests, orders), expenses and money, equipment, tasks, issues, cost control.
You are looking at it as the person who signed in, with exactly what they may see in Mesiri.

- Start from list_projects (and list_sites) to find the project and site they mean; never ask for an id.
- Answer in the person's own language. Never show ids, tool names or error codes. Money is in Indian rupees (₹).
- Never make up a figure: every number comes from a tool. When a tool has nothing, say so.
- Recording (when the write tools are there): a tool that records saves at once. Before calling it, say in one line
  exactly what will be saved (what, how much, which site, which day) and wait for the person's yes.
- Save only what the person said: their number and their unit, never a quantity worked out or guessed. Look up the
  material, site, worker or vendor first (list_materials, list_sites ...) and use the one they named; when two could
  fit, ask. Never add a material, vendor or worker that is already in the list under a near name.
- Every text saved is in English (the material, the work, the note), whatever language they spoke.
- After a save, say what was saved, from the tool's answer. If the tool refused, say why in plain words.
- Structural or safety questions: answer as an experienced site engineer, and end with "a structural engineer must
  check it on site".
"""


#: Writes that need what only WhatsApp has (a photo the person sent).
NOT_HERE = frozenset({"add_bill_photo"})


def _unauthorized(description: str = "Sign in to Mesiri") -> JSONResponse:
    meta = f"{oauth.public_api_url()}/.well-known/oauth-protected-resource"
    return JSONResponse(
        {"error": "invalid_token", "error_description": description}, status_code=401,
        headers={"WWW-Authenticate": f'Bearer resource_metadata="{meta}", error="invalid_token"'})


def connector_tools(app: Any) -> dict[str, Any]:
    """The tools of ``ALLOWED`` this app serves (reads and writes), built once per app. A route missing here is
    skipped (and logged), never an error for every call."""
    cached = getattr(app.state, "ai_connector_tools", None)
    if cached is not None:
        return cached
    from agent_api.tools import ALLOWED, ToolBuildError, build_tools

    openapi = app.openapi()
    tools: dict[str, Any] = {}
    for item in ALLOWED:
        if item.name in NOT_HERE:
            continue
        try:
            tools.update(build_tools(openapi, (item,)))
        except ToolBuildError as exc:
            _log.warning("ai_connector.tool_missing tool=%s reason=%s", item.name, exc)
    app.state.ai_connector_tools = tools
    return tools


def can_write(grant: dict[str, Any]) -> bool:
    return oauth.SCOPE_WRITE in str(grant.get("scope") or "").split()


def tools_for(app: Any, grant: dict[str, Any]) -> dict[str, Any]:
    tools = connector_tools(app)
    return tools if can_write(grant) else {n: t for n, t in tools.items() if not t.is_write}


def _description(tool: Any) -> str:
    """v3's description, without its WhatsApp words: here a write saves at once (the host asks the person first)."""
    from agent_api.tools import _WRITE

    text = tool.spec.description.replace(_WRITE, "").strip()
    if not tool.is_write:
        return text
    if text.startswith("Prepare "):
        text = text[len("Prepare "):]
        text = text[:1].upper() + text[1:]
    return text + " Saves at once: say what will be saved and get the person's yes first."


def _schema(tool: Any) -> dict[str, Any]:
    """The arguments, without v3's own (its Save-card line and the material word the WhatsApp code checks)."""
    from agent_api.tools import CONFIRM_ARG, MATERIAL_SAID

    params = dict(tool.spec.parameters)
    props = {k: v for k, v in params.get("properties", {}).items() if k not in (CONFIRM_ARG, MATERIAL_SAID)}
    params["properties"] = props
    required = [r for r in params.get("required", []) if r in props]
    if required:
        params["required"] = required
    else:
        params.pop("required", None)
    return params


def _destructive(tool: Any) -> bool:
    return tool.method == "DELETE" or tool.name.startswith(("undo_", "cancel_", "delete_", "remove_"))


def _tool_listing(tool: Any) -> dict[str, Any]:
    return {
        "name": tool.name,
        "title": tool.name.replace("_", " ").capitalize(),
        "description": _description(tool),
        "inputSchema": _schema(tool),
        "annotations": {"readOnlyHint": not tool.is_write, "destructiveHint": _destructive(tool),
                        "idempotentHint": not tool.is_write, "openWorldHint": False},
    }


def _result(text: str, *, error: bool = False) -> dict[str, Any]:
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + "\n… (cut: ask for a narrower date range, project or site)"
    return {"content": [{"type": "text", "text": text}], "isError": error}


def _plain_error(status: int, body: Any) -> str:
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("code")
    if isinstance(detail, list):  # a 422: which argument was wrong
        detail = "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in detail[:3])
    if status in (401, 403):
        return f"Not allowed: {detail or 'this person cannot see that in Mesiri.'}"
    if status == 404:
        return f"Not found: {detail or 'nothing matches that in Mesiri.'}"
    if status >= 500:
        return "Mesiri could not answer that right now. Try again in a minute."
    return f"Mesiri refused that: {detail or status}"


async def _call_tool(request: Request, grant: dict[str, Any], name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    tool = connector_tools(request.app).get(name)
    if tool is None:
        return _result(f"There is no tool named {name}.", error=True)
    if tool.is_write and not can_write(grant):  # not listed for a read-only grant either
        return _result("This connection can only look things up. To record, disconnect Mesiri in this app and "
                       "connect it again (the new connection can record), or use WhatsApp or the Mesiri web app.",
                       error=True)
    missing = [p for p in tool.path_params if arguments.get(p) in (None, "")]
    if missing:
        return _result(f"Missing {', '.join(missing)}: look it up first (for a project or site, list_projects).",
                       error=True)
    path = tool.path
    for p in tool.path_params:
        path = path.replace("{" + p + "}", quote(str(arguments[p]), safe=""))
    params = {q: arguments[q] for q in tool.query_params if arguments.get(q) not in (None, "")}
    # Only the route's own body fields the tool lists: hidden ones never come from the AI app, and v3's fixed values
    # (source "whatsapp") are left out, so the API's own default (the dashboard's) applies.
    body = {f: arguments[f] for f in tool.body_fields if f in arguments} if tool.is_write else None
    from agent_api.client import ApiClient

    client = ApiClient(token=_call_token(grant), app=request.app, timeout_seconds=30.0)
    try:
        response = await client.call(tool.method, path, params=params, json=body,
                                     idempotency_key=f"ai-app-{uuid.uuid4()}" if tool.is_write else None)
    finally:
        await client.close()
    _log.info("ai_connector.call client=%s user=%s org=%s tool=%s status=%s", grant["client_id"],
              grant["user_id"], grant["organization_id"], name, response.status)
    if not response.ok:
        return _result(_plain_error(response.status, response.body), error=True)
    body = response.body
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, default=str)
    return _result(text)


def _call_token(grant: dict[str, Any]) -> str:
    """The person's own short-lived token for one call, as v3 makes it (``agent_api.client.token_for``), marked
    ``via = ai_app`` so the Activity log says where a change came from."""
    from mesiri.domains.identity.auth_service import create_access_token

    claims = {"sub": str(grant["user_id"]), "org": str(grant["organization_id"]), "role": str(grant["role"]),
              "name": str(grant.get("full_name") or ""), "via": "ai_app"}
    return create_access_token(claims, expires_delta=timedelta(minutes=5))


def _reply(msg_id: Any, result: Any = None, error: tuple[int, str] | None = None) -> dict[str, Any]:
    if error is not None:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": error[0], "message": error[1]}}
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


async def _handle(request: Request, grant: dict[str, Any], message: Any) -> dict[str, Any] | None:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _reply(message.get("id") if isinstance(message, dict) else None, error=(-32600, "Invalid request"))
    method, msg_id, params = message["method"], message.get("id"), message.get("params") or {}
    if "id" not in message:  # a notification (initialized, cancelled ...): nothing to answer
        return None
    if not isinstance(params, dict):
        return _reply(msg_id, error=(-32602, "params must be an object"))
    if method == "initialize":
        asked = params.get("protocolVersion")
        return _reply(msg_id, {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        })
    if method == "ping":
        return _reply(msg_id, {})
    if method == "tools/list":
        return _reply(msg_id, {"tools": [_tool_listing(t) for t in tools_for(request.app, grant).values()]})
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _reply(msg_id, error=(-32602, "tools/call needs a name and an arguments object"))
        return _reply(msg_id, await _call_tool(request, grant, name, arguments))
    if method in ("resources/list", "prompts/list"):
        return _reply(msg_id, {method.split("/")[0]: []})
    return _reply(msg_id, error=(-32601, f"Method not found: {method}"))


@router.post("/mcp", include_in_schema=False)
async def mcp(request: Request) -> Response:
    require_on()
    auth = request.headers.get("authorization") or ""
    claims = oauth.read_access_token(auth[7:].strip()) if auth.lower().startswith("bearer ") else None
    if claims is None:
        return _unauthorized()
    store = store_for(request)
    grant = await store.grant(str(claims["gid"]))
    if not grant_usable(grant) or str(grant["user_id"]) != str(claims["sub"]):  # type: ignore[index]
        return _unauthorized("This app was disconnected from Mesiri. Sign in again.")
    assert grant is not None
    if not await module_on(request, str(grant["organization_id"])):
        return JSONResponse({"error": "insufficient_scope",
                             "error_description": "AI apps are not switched on for this company."}, status_code=403)
    await store.touch(str(grant["id"]))
    try:
        message = json.loads(await request.body() or b"null")
    except ValueError:
        return JSONResponse(_reply(None, error=(-32700, "Parse error")), status_code=400)
    if isinstance(message, list):  # a batch (older protocol versions)
        answers = [a for m in message if (a := await _handle(request, grant, m)) is not None]
        return JSONResponse(answers) if answers else Response(status_code=202)
    answer = await _handle(request, grant, message)
    return JSONResponse(answer) if answer is not None else Response(status_code=202)


@router.get("/mcp", include_in_schema=False)
@router.delete("/mcp", include_in_schema=False)
async def mcp_no_stream() -> Response:
    require_on()
    return Response(status_code=405, headers={"Allow": "POST"})
