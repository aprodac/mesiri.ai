"""AIC-01: ``/mcp``, the Model Context Protocol endpoint ChatGPT, Claude and Gemini call (Streamable HTTP).

Stateless: every ``POST`` is one JSON-RPC message answered with one JSON response (no session id, no event
stream: the spec lets a server answer a request with plain JSON). ``GET`` / ``DELETE`` are 405.

The tools are v3's (``agent_api.tools.ALLOWED``), built from this app's own OpenAPI document by v3's own
``build_tools``, so a route added for WhatsApp is here too with no change in this file. **Read only:** only ``GET``
routes are listed, and ``tools/call`` refuses anything else. Each call goes into this same app in process
(``agent_api.client.ApiClient``) as the signed-in person, with a 5-minute token made for that call, so the API's
own login, role, project / site access and company checks decide what they see.
"""

from __future__ import annotations

import json
import logging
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

- Read only for now: you can look things up, not record or change anything. To record an update, the person sends
  it to Mesiri on WhatsApp or uses the Mesiri web app. Say so plainly when they ask you to record something.
- Start from list_projects (and list_sites) to find the project and site they mean; never ask for an id.
- Answer in the person's own language. Never show ids, tool names or error codes. Money is in Indian rupees (₹).
- Never make up a figure: every number comes from a tool. When a tool has nothing, say so.
- Structural or safety questions: answer as an experienced site engineer, and end with "a structural engineer must
  check it on site".
"""


def _unauthorized(description: str = "Sign in to Mesiri") -> JSONResponse:
    meta = f"{oauth.public_api_url()}/.well-known/oauth-protected-resource"
    return JSONResponse(
        {"error": "invalid_token", "error_description": description}, status_code=401,
        headers={"WWW-Authenticate": f'Bearer resource_metadata="{meta}", error="invalid_token"'})


def read_tools(app: Any) -> dict[str, Any]:
    """The GET tools of ``ALLOWED`` this app serves, built once per app. A route missing here is skipped (and
    logged), never an error for every call."""
    cached = getattr(app.state, "ai_connector_tools", None)
    if cached is not None:
        return cached
    from agent_api.tools import ALLOWED, ToolBuildError, build_tools

    openapi = app.openapi()
    tools: dict[str, Any] = {}
    for item in ALLOWED:
        if item.method != "GET":
            continue
        try:
            tools.update(build_tools(openapi, (item,)))
        except ToolBuildError as exc:
            _log.warning("ai_connector.tool_missing tool=%s reason=%s", item.name, exc)
    app.state.ai_connector_tools = tools
    return tools


def _tool_listing(tool: Any) -> dict[str, Any]:
    return {
        "name": tool.name,
        "title": tool.name.replace("_", " ").capitalize(),
        "description": tool.spec.description,
        "inputSchema": tool.spec.parameters,
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                        "openWorldHint": False},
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
    tool = read_tools(request.app).get(name)
    if tool is None:
        return _result(f"There is no tool named {name}. Read only: Mesiri can look things up here, not record.",
                       error=True)
    if tool.is_write:  # never listed; kept as the last line of the read-only rule
        return _result("Read only: record this on WhatsApp or in the Mesiri web app.", error=True)
    missing = [p for p in tool.path_params if arguments.get(p) in (None, "")]
    if missing:
        return _result(f"Missing {', '.join(missing)}: look it up first (for a project or site, list_projects).",
                       error=True)
    path = tool.path
    for p in tool.path_params:
        path = path.replace("{" + p + "}", quote(str(arguments[p]), safe=""))
    params = {q: arguments[q] for q in tool.query_params if arguments.get(q) not in (None, "")}
    from agent_api.client import Actor, ApiClient

    actor = Actor(user_id=str(grant["user_id"]), organization_id=str(grant["organization_id"]),
                  role=str(grant["role"]), name=str(grant.get("full_name") or ""))
    client = ApiClient(actor, app=request.app, timeout_seconds=30.0)
    try:
        response = await client.call("GET", path, params=params)
    finally:
        await client.close()
    _log.info("ai_connector.call client=%s user=%s org=%s tool=%s status=%s", grant["client_id"],
              grant["user_id"], grant["organization_id"], name, response.status)
    if not response.ok:
        return _result(_plain_error(response.status, response.body), error=True)
    body = response.body
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, default=str)
    return _result(text)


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
        return _reply(msg_id, {"tools": [_tool_listing(t) for t in read_tools(request.app).values()]})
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
