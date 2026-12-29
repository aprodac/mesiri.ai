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

AIC-06: a write goes through ``entries.submit``: checked, kept as an entry, and held for someone in the office to accept
(or counted at once, as the company chose). Its answer is a card (MCP Apps, ``card.py``) and the same in words.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from ai_connector import card, entries, oauth, photos
from ai_connector.router import grant_usable, module_on, require_on, store_for
from mesiri.domains.ai_entries import rules, store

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
- Recording (when the write tools are there): before calling a tool that records, say in one line exactly what will be
  sent (what, how much, which site, which day) and wait for the person's yes. Put their own words in `said`.
- What they send may first have to be accepted by someone in the office. The answer says which: "waiting to be accepted"
  is NOT saved, so never say it is. Never send the same entry twice; my_entries shows what happened to each.
- When a person starts recording, look at my_entries once: tell them about any entry that was sent back, and why.
- A bill or a photo: add_entry_photo when the app can hand over files, else give them the entry's own link to add it.
- Save only what the person said: their number and their unit, never a quantity worked out or guessed. Look up the
  material, site, worker or vendor first (list_materials, list_sites ...) and use the one they named; when two could
  fit, ask. Never add a material, vendor or worker that is already in the list under a near name.
- Every text saved is in English (the material, the work, the note), whatever language they spoke.
- After sending, say what happened, from the tool's answer. If the tool refused, say why in plain words.
- Structural or safety questions: answer as an experienced site engineer, and end with "a structural engineer must
  check it on site".
"""


#: Writes that need what only WhatsApp has (a photo the person sent).
NOT_HERE = frozenset({"add_bill_photo", "add_work_photo"})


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
    if tool.name in MONEY_WORDS:
        text += _BOOKS_ONLY
    return text + " Say what will be sent and get the person's yes first; the answer says if it is saved or waiting."


def _schema(tool: Any) -> dict[str, Any]:
    """The arguments, without v3's own (its Save-card line and the material word the WhatsApp code checks)."""
    from agent_api.tools import CONFIRM_ARG, MATERIAL_SAID

    params = dict(tool.spec.parameters)
    props = {k: v for k, v in params.get("properties", {}).items() if k not in (CONFIRM_ARG, MATERIAL_SAID)}
    if tool.is_write and tool.name not in rules.NOT_REVIEWED:
        props |= entries.EXTRA_ARGS
    params["properties"] = props
    required = [r for r in params.get("required", []) if r in props]
    if required:
        params["required"] = required
    else:
        params.pop("required", None)
    return params


#: AIC-04: what a write does to what is already there, as the hosts' reviewers read it. These only add a record;
#: every other write (a change, a decision, a payment, a cancel, a message to people) is marked destructive, so a new
#: tool is the careful kind until someone says otherwise here.
ONLY_ADDS = frozenset({
    "record_receipt", "record_usage", "record_transfer", "ask_for_material", "record_quote", "record_work",
    "report_issue", "record_expense", "record_client_receipt", "add_machine", "create_work_order", "measure_work",
    "record_subcontract_bill", "add_material", "add_standard_categories", "add_expense_category", "add_material_alias",
    "create_project", "add_site", "add_project_member", "start_stock_count", "log_machines",
})
#: These reach people outside the company's own records: a WhatsApp message goes to someone.
REACHES_OUT = frozenset({"send_dpr", "send_report_to", "schedule_report", "add_person"})
#: Mesiri keeps the books and never moves money: said on each tool that sounds like it does.
_BOOKS_ONLY = " This only writes down a payment in Mesiri; it does not move any money."
MONEY_WORDS = frozenset({"pay_wages", "pay_expense", "pay_supplier", "give_labour_advance", "give_subcontract_advance"})

#: AIC-04: tax and bank numbers never go to an AI app (a GSTIN has the PAN inside it): its rules forbid government ids,
#: and no question about a site needs one. They stay in Mesiri itself.
_PRIVATE_KEYS = frozenset({"pan", "ifsc", "ifsc_code", "account_last4", "account_number_last4", "account_number"})


def without_private(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: without_private(v) for k, v in value.items()
                if not (str(k).lower() in _PRIVATE_KEYS or str(k).lower().endswith("gstin"))}
    if isinstance(value, list):
        return [without_private(v) for v in value]
    return value


def _destructive(tool: Any) -> bool:
    return tool.is_write and tool.name not in ONLY_ADDS


#: AIC-06: the connector's own tools, about entries (the rest are the dashboard's API).
_ENTRY_ID = {"type": "string", "description": "The entry's id, from my_entries or the answer that made it."}
_FILE = {"type": "object", "properties": {"download_url": {"type": "string"}, "file_id": {"type": "string"},
                                          "mime_type": {"type": "string"}, "file_name": {"type": "string"}},
         "required": ["download_url", "file_id"], "additionalProperties": False}
OWN_TOOLS: dict[str, dict[str, Any]] = {
    "my_entries": {
        "description": "What this person sent from an AI app lately, and what happened to each: waiting to be accepted, "
                       "accepted, or sent back with the reason. Read it before sending something they may have sent.",
        "inputSchema": {"type": "object", "properties": {}}, "readOnlyHint": True, "card": True},
    "withdraw_entry": {
        "description": "Take back an entry that is still waiting to be accepted (the person made a mistake). Get their "
                       "yes first. One that is already saved is undone with its own undo tool.",
        "inputSchema": {"type": "object", "properties": {"entry_id": _ENTRY_ID}, "required": ["entry_id"]},
        "readOnlyHint": False, "card": True},
    "add_entry_photo": {
        "description": "Add the person's photo or PDF (a bill, a delivery note, the work) to an entry they sent. A bill "
                       "goes on its expense when the expense is saved.",
        "inputSchema": {"type": "object", "properties": {"entry_id": _ENTRY_ID, "photo": _FILE},
                        "required": ["entry_id", "photo"]},
        "readOnlyHint": False, "card": True, "_meta": {"openai/fileParams": ["photo"]}},
}


def _own_listing(name: str) -> dict[str, Any]:
    tool = OWN_TOOLS[name]
    return {"name": name, "title": name.replace("_", " ").capitalize(), "description": tool["description"],
            "inputSchema": tool["inputSchema"],
            "annotations": {"readOnlyHint": tool["readOnlyHint"], "destructiveHint": name == "withdraw_entry",
                            "idempotentHint": True, "openWorldHint": False},
            "_meta": {**card.TOOL_META, **tool.get("_meta", {})}}


#: Ready-made starts, shown by the apps that list prompts.
PROMPTS: dict[str, tuple[str, str]] = {
    "daily_update": ("Send today's site update",
                     "I want to send today's update for my site. Ask me, one at a time and in my language: the work done, "
                     "who came (by trade), materials that came and were used, and any problem. Skip what I say there is "
                     "none of. Show me each entry in one line before you send it."),
    "material_came": ("Record a delivery", "Material came to my site. Ask me what, how much, from whom and which site, only "
                                           "what I have not said, then show me the entry before you send it."),
    "record_expense": ("Record an expense", "I spent money for the site. Ask me how much, on what, for which site and who "
                                            "was paid, only what I have not said, then show me the entry before you send it."),
    "my_entries": ("What happened to my entries", "Show my entries: which are waiting, accepted or sent back, and what I "
                                                   "need to fix."),
}


def _tool_listing(tool: Any) -> dict[str, Any]:
    reviewed = tool.is_write and tool.name not in rules.NOT_REVIEWED
    return {
        **({"_meta": card.TOOL_META} if reviewed else {}),
        "name": tool.name,
        "title": tool.name.replace("_", " ").capitalize(),
        "description": _description(tool),
        "inputSchema": _schema(tool),
        "annotations": {"readOnlyHint": not tool.is_write, "destructiveHint": _destructive(tool),
                        "idempotentHint": not tool.is_write, "openWorldHint": tool.name in REACHES_OUT},
    }


def _entries_result(note: str, shown: list[dict[str, Any]], *, error: bool = False) -> dict[str, Any]:
    """Entries as words (every app reads these) and as data for the card."""
    text = "\n\n".join([note, *(f"{entries.as_text(c)}\n- id: {c['id']}\n- link: {c['url']}" for c in shown)])
    return {**_result(text, error=error), "structuredContent": {"note": note, "entries": shown}}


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


def _database(request: Request) -> Any:
    from mesiri.domains.shared.modules import database_for

    return database_for(request)


async def _own_tool(request: Request, grant: dict[str, Any], name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    from ai_connector import entries_router

    if not OWN_TOOLS[name]["readOnlyHint"] and not can_write(grant):
        return _result("This connection can only look things up. Disconnect Mesiri in this app and connect it again.",
                       error=True)
    db = _database(request)
    org, user = uuid.UUID(str(grant["organization_id"])), uuid.UUID(str(grant["user_id"]))
    entry_id = str(arguments.get("entry_id") or "")
    if name == "my_entries":
        async with db.transaction() as conn:
            rows = await store.mine(conn, org, user, limit=12)
        return _entries_result("The person's latest entries, newest first." if rows else "No entries sent yet.",
                               [entries.card(e) for e in rows])
    if name == "withdraw_entry":
        if not await entries_router.withdraw(db, org, user, entry_id):
            return _result("Not withdrawn: only their own entry that is still waiting can be taken back.", error=True)
        note = "Taken back. Nothing was saved."
    else:
        photo = arguments.get("photo")
        try:
            data, kind = photos.fit(await photos.fetch(str(photo.get("download_url") if isinstance(photo, dict) else "")))
            await entries_router.keep_photo(request.app, db, org, user, str(grant["role"]), entry_id, data, kind)
        except ValueError as exc:
            return _result(f"Not added: {exc}", error=True)
        except HTTPException as exc:
            return _result(f"Not added: {exc.detail}", error=True)
        note = "Photo added."
    async with db.transaction() as conn:
        entry = await store.get(conn, org, entry_id)
    return _entries_result(note, [entries.card(entry)] if entry else [])


async def _call_tool(request: Request, grant: dict[str, Any], name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name in OWN_TOOLS:
        if _database(request) is None:
            return _result("Mesiri is not reachable just now. Try again in a minute.", error=True)
        return await _own_tool(request, grant, name, arguments)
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
    if tool.is_write and name not in rules.NOT_REVIEWED:
        if _database(request) is None:
            return _result("Not saved: Mesiri is not reachable just now. Try again in a minute.", error=True)
        try:
            entry, note = await entries.submit(request.app, _database(request), grant, tool, schema=_schema(tool),
                                               path=path, params=params, body=body or {}, arguments=arguments,
                                               plain_error=_plain_error)
        except entries.Refused as exc:
            return _result(str(exc), error=True)
        _log.info("ai_connector.entry client=%s user=%s org=%s tool=%s entry=%s status=%s", grant["client_id"],
                  grant["user_id"], grant["organization_id"], name, entry["id"], entry["status"])
        return _entries_result(note, [entries.card(entry)])
    from agent_api.client import ApiClient

    client = ApiClient(token=entries.token_for(
        grant["user_id"], grant["organization_id"], grant["role"], grant.get("full_name")), app=request.app, timeout_seconds=30.0)
    try:
        response = await client.call(tool.method, path, params=params, json=body,
                                     idempotency_key=f"ai-app-{uuid.uuid4()}" if tool.is_write else None)
    finally:
        await client.close()
    _log.info("ai_connector.call client=%s user=%s org=%s tool=%s status=%s", grant["client_id"],
              grant["user_id"], grant["organization_id"], name, response.status)
    if not response.ok:
        return _result(_plain_error(response.status, response.body), error=True)
    body = without_private(response.body)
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
            "capabilities": {"tools": {"listChanged": False}, "resources": {}, "prompts": {}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        })
    if method == "ping":
        return _reply(msg_id, {})
    if method == "tools/list":
        return _reply(msg_id, {"tools": [
            *(_tool_listing(t) for t in tools_for(request.app, grant).values()),
            *(_own_listing(n) for n, t in OWN_TOOLS.items() if t["readOnlyHint"] or can_write(grant))]})
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _reply(msg_id, error=(-32602, "tools/call needs a name and an arguments object"))
        return _reply(msg_id, await _call_tool(request, grant, name, arguments))
    if method == "resources/list":
        return _reply(msg_id, {"resources": [card.LISTING]})
    if method == "resources/templates/list":
        return _reply(msg_id, {"resourceTemplates": []})
    if method == "resources/read":
        if params.get("uri") != card.URI:
            return _reply(msg_id, error=(-32002, "Resource not found"))
        return _reply(msg_id, {"contents": [card.contents()]})
    if method == "prompts/list":
        return _reply(msg_id, {"prompts": [{"name": n, "title": title, "description": title}
                                           for n, (title, _) in PROMPTS.items()]})
    if method == "prompts/get":
        found = PROMPTS.get(str(params.get("name")))
        if found is None:
            return _reply(msg_id, error=(-32602, "There is no such prompt"))
        return _reply(msg_id, {"description": found[0], "messages": [
            {"role": "user", "content": {"type": "text", "text": found[1]}}]})
    return _reply(msg_id, error=(-32601, f"Method not found: {method}"))


@router.post("/mcp", include_in_schema=False)
async def mcp(request: Request) -> Response:
    require_on()
    auth = request.headers.get("authorization") or ""
    claims = oauth.read_access_token(auth[7:].strip()) if auth.lower().startswith("bearer ") else None
    if claims is None:
        return _unauthorized()
    grants = store_for(request)
    grant = await grants.grant(str(claims["gid"]))
    if not grant_usable(grant) or str(grant["user_id"]) != str(claims["sub"]):  # type: ignore[index]
        return _unauthorized("This app was disconnected from Mesiri. Sign in again.")
    assert grant is not None
    if not await module_on(request, str(grant["organization_id"])):
        return JSONResponse({"error": "insufficient_scope",
                             "error_description": "AI apps are not switched on for this company."}, status_code=403)
    await grants.touch(str(grant["id"]))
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
