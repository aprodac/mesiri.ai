"""WA-119: one model, one SOP, the dashboard's API as its tools.

A turn: the model reads the message with the SOP and the tools, looks things up
(``GET`` routes run at once), and prepares entries (any other route is held, not
sent). The turn returns the model's own reply and the held entries; the caller
shows them and calls ``confirm`` when the person says yes. That is the only
place a write reaches the API, with an ``Idempotency-Key`` so a repeated
confirmation cannot record twice.

No classifier, no workflow, no word list, no reply rewriting.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import uuid
from dataclasses import asdict, dataclass, field, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from agent_api.feedback import TELL_THE_TEAM, feedback_instruction
from agent_api.feedback import specs as feedback_specs
from agent_api.links import IN_CHAT, WEB_LINK, build_link, in_chat_note
from agent_api.links import spec as web_link_spec
from mesiri.domains.materials.names import alias_key
from mesiri.domains.shared import clock
from mesiri_ai.models import ChatMessage, ToolCallRecord, ToolOutcome, ToolRunResult, ToolSpec
from runtime.agent.reply_text import asks_to_tap_save, says_save
from runtime.ai_outage import is_budget_error

from . import tool_areas
from .client import ApiClient, new_idempotency_key
from .documents import ROLLING_WEEK_TOOLS, SEND_REPORT, rolling_week
from .expense_account import BUTTONS, EXPENSE_TOOL, account_question, paying_accounts
from .fill import (
    NARRATIVE_REFUSAL,
    fill_body,
    missing_in_body,
    names_for_ids,
    not_english,
    to_english,
    translate_body,
)
from .materials import (
    ADD_TOOL,
    CATEGORY_NOTE,
    NEW,
    already_listed,
    catalogue,
    known_vendor,
    material_name,
    narrower_than,
    pending_ref,
    settle_category,
    settle_material,
    title,
    without_category_note,
)
from .reply_guard import (
    claims_cancelled,
    claims_cannot,
    claims_ready,
    claims_saved,
    read_tools_for,
    repeats_earlier_reply,
    unbacked_figures,
    without_apology,
    without_cancel_claims,
    without_ids,
    without_internals,
    without_ready_claims,
    without_saved_claims,
    writes_card,
)
from .tools import CONFIRM_ARG, MATERIAL_SAID, ApiTool, what_mesiri_does
from .units import (
    is_stock_unit_refusal,
    is_uuid,
    plain_refusal,
    resolve_unit,
    unit_choices,
    unit_rows,
)

SOP = (Path(__file__).with_name("SOP.md")).read_text(encoding="utf-8")


def without_earlier_replies(messages: list[ChatMessage]) -> list[ChatMessage]:
    """Fix 1 (sweep 7 Nov: "scaffolding sheriyaakki, close cheyyu" and "3 electricians came to Site B today" got NO tool
    call, twice each, then "send it again"): the corrective retry used the same conversation, full of Mesiri's own
    "press Save" / "could not" replies, so it copied them again. The retry keeps the person's own messages (their
    context) and leaves Mesiri's earlier replies out; what is waiting or saved reaches the model through the code's
    lists, not the history."""
    return [m for m in messages if m.role == "user"][-12:]


def check_note(text: str) -> ChatMessage:
    """[265] (5 Nov, Sahal: a voice note gave the client, 2.5 crore, the signing date and the payment terms; the
    "every number is kept" check asked once more, written as the person ("My message also said 2026-05-21"), and the
    reply that went out was only "My bad! Sorry, I missed that date. The contract was signed on 2026-05-21."): every
    corrective retry says it comes from the code, unseen by the person, and asks for the WHOLE reply again, so the
    person never gets an apology for a mistake they never saw, nor an answer to the check instead of to them."""
    note = text.strip().removeprefix("(").removesuffix(")").strip()
    note += "" if note.endswith((".", "!", "?")) else "."
    return ChatMessage(role="user", text=(
        f"(A check by Mesiri's code, not a message from the person; they never see it: {note} Then write your WHOLE "
        "reply to their message again, as your only reply, covering everything it said: no apology, no \"I missed\", "
        "never mention this check.)"))

MAX_STEPS = 8
TIMEOUT_SECONDS = 40.0
#: A read's JSON is cut to this many characters before the model sees it.
READ_LIMIT = 8000
_MEANT = re.compile(r"'(?P<bad>[^']*)' is not a valid \w+ value \(values are upper case\)\. Did you mean '(?P<meant>[^']*)'\?")


def meant_params(params: dict[str, Any] | None, body: Any) -> dict[str, Any] | None:
    """[282] The read's query with the value the API's 422 names instead of the one sent (mesiri.http.db_errors:
    "'open' is not a valid site_issue_status value (values are upper case). Did you mean 'OPEN'?"), or None when the
    422 names no meant value or no query value matches it."""
    match = _MEANT.search(str((body or {}).get("detail", "")) if isinstance(body, dict) else "")
    if match is None or not params:
        return None
    hits = [k for k, v in params.items() if isinstance(v, str) and v == match["bad"]]
    return {**params, **{k: match["meant"] for k in hits}} if hits else None


#: [282] What the model is told when a read crashed on the API side (5xx). Written by the code so
#: the reply never shows the person a tool, an error or a status ("The tool failed", 7 Nov).
UNAVAILABLE_NOTE = (
    "This could not be read just now (a problem on Mesiri's side, already logged for the team). Tell the person "
    "plainly, in their language, that you could not check it right now and will try again if they send it in a "
    "minute; do every other part of their message. Never mention a tool, an error, a status or the team here."
)


async def record_exists(client: ApiClient, tools: dict[str, ApiTool], tool: ApiTool, param: str,
                        value: str) -> tuple[bool | None, str | None]:
    """WA-261: whether ``value`` is the id of a record of the collection a write's path names, read from that
    collection's GET route (status all when it takes one). None when it cannot be told (no list route, the read
    failed, or the list may be cut short): then the API decides at Save, as before."""
    collection = tool.path.split("/{" + param + "}")[0]
    lister = next((t for t in tools.values() if t.method == "GET" and t.path == collection and not t.path_params), None)
    if lister is None:
        return None, None
    params: dict[str, Any] = {}
    if "status" in lister.query_params:
        # Only a route that names "all" among its statuses is asked for all; another one (issues: status = :status)
        # is read without a status, which is every record.
        status = (lister.spec.parameters.get("properties") or {}).get("status") or {}
        if "all" in (status.get("enum") or []) or " or all" in (lister.spec.description or ""):
            params["status"] = "all"
    if "limit" in lister.query_params:
        params["limit"] = 100
    try:
        got = await client.call("GET", collection, params=params or None)
    except Exception:  # noqa: BLE001
        return None, lister.name
    rows = (got.body or {}).get("items") if isinstance(got.body, dict) else got.body
    if not got.ok or not isinstance(rows, list) or not rows or len(rows) >= 100:
        return None, lister.name  # nothing listed or maybe cut short: the API decides at Save
    return any(isinstance(r, dict) and str(r.get("id")) == value for r in rows), lister.name


def _is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


def _number_of(said: str) -> int | None:
    digits = re.sub(r"\D", "", said)
    return int(digits) if digits else None


async def record_by_ref(client: ApiClient, tools: dict[str, ApiTool], tool: ApiTool, param: str,
                        said: str) -> tuple[str | None, str | None]:
    """PRC-32: the id of the one record a write's path names by its number ("REQ-0001", "po 3"), read from the GET
    route of the same collection (with status all when it takes one). (None, that list tool's name) when there is
    no such route, or no single record has that number."""
    collection = tool.path.split("/{" + param + "}")[0]
    lister = next((t for t in tools.values() if t.method == "GET" and t.path == collection and not t.path_params), None)
    if lister is None:
        return None, None
    number = _number_of(said)
    try:
        got = await client.call("GET", collection, params={"status": "all"} if "status" in lister.query_params else None)
    except Exception:  # noqa: BLE001 -- the model is told which tool to use instead
        return None, lister.name
    rows = (got.body or {}).get("items") if isinstance(got.body, dict) else got.body
    if not got.ok or not isinstance(rows, list):
        return None, lister.name
    hits = [r for r in rows if isinstance(r, dict) and r.get("id") and (
        str(r.get("ref") or "").casefold() == said.strip().casefold()
        or (number is not None and (r.get("number") == number or _number_of(str(r.get("ref") or "")) == number)))]
    return (str(hits[0]["id"]), lister.name) if len(hits) == 1 else (None, lister.name)


async def register_ids(client: ApiClient, body: dict[str, Any], said: str = "") -> dict[str, Any]:
    """WA-316: a line naming a person is the register's person (GET /labour/workers): the id of the one active worker
    of that name, and, from the register, the trade and daily wage the person did not say. 20 Nov, recording episode
    3: Anil's "Manoj, Satheesh, Vinod present" was held as names with a made-up trade ("Site Engineer") and saved with
    no wage, so the day had no labour cost. A name that is no one's, or more than one person's, stays as it was; a
    trade or wage the message said wins over the register's. Read once per body."""
    lines = body.get("lines")
    if not isinstance(lines, list) or not any(
            isinstance(x, dict) and (str(x.get("worker_name") or "").strip() or _is_uuid(x.get("worker_id")))
            for x in lines):
        return body
    rows: list[Any] = []
    for page in range(10):  # the route gives at most 200 a page
        try:
            got = await client.call("GET", "/labour/workers", params={"limit": 200, "offset": page * 200})
        except Exception:  # noqa: BLE001 -- the lines are saved as they were held, as before
            return body
        items = (got.body or {}).get("items") if got.ok and isinstance(got.body, dict) else None
        if not isinstance(items, list):
            return body
        rows += items
        if len(items) < 200:
            break
    active = [r for r in rows if isinstance(r, dict) and r.get("id") and str(r.get("status") or "active") == "active"]
    by_id = {str(r["id"]): r for r in active}
    by_name: dict[str, list[dict[str, Any]]] = {}
    for r in active:
        by_name.setdefault(" ".join(str(r.get("name") or "").casefold().split()), []).append(r)
    words = " ".join(said.casefold().split())
    out = []
    for x in lines:
        if not isinstance(x, dict):
            out.append(x)
            continue
        person = by_id.get(str(x.get("worker_id") or ""))
        if person is None and not _is_uuid(x.get("worker_id")):
            same = by_name.get(" ".join(str(x.get("worker_name") or "").casefold().split()), [])
            person = same[0] if len(same) == 1 else None
        if person is None:
            out.append(x)
            continue
        line = {**x, "worker_id": str(person["id"])}
        trade = str(x.get("trade") or "").strip()
        if person.get("trade") and not (trade and trade.casefold() in words):
            line["trade"] = person["trade"]  # a trade nobody said is the register's
        if line.get("daily_wage") in (None, "") and person.get("default_daily_wage") is not None:
            line["daily_wage"] = person["default_daily_wage"]
        out.append(line)
    return {**body, "lines": out}


@dataclass(frozen=True)
class PendingWrite:
    """An entry the model prepared; reaches the API only through ``confirm``."""

    tool: str
    method: str
    path: str
    params: dict[str, Any]
    body: dict[str, Any]
    summary: str
    idempotency_key: str

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> PendingWrite:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__})


@dataclass(frozen=True)
class WriteResult:
    pending: PendingWrite
    status: int
    body: Any

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


@dataclass
class ApiTurn:
    reply: str
    #: Entries waiting for the person's confirmation after this turn: the ones
    #: still waiting from before (not saved or dropped) followed by the new ones.
    pending: list[PendingWrite] = field(default_factory=list)
    #: Entries saved during this turn because the person said to (``save_ready_entries``).
    saved: list[WriteResult] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    stop_reason: str = "answered"
    #: A question the model asked with ``ask``: its options become buttons (one tap).
    question: str = ""
    options: list[str] = field(default_factory=list)
    #: WA-154: fingerprints of creates the person was just asked about ("already saved at 22:44, another?").
    repeat_asked: list[str] = field(default_factory=list)
    #: [219]: the open question this message did not answer (dropped; the model was told it is a new request).
    dropped_question: str = ""
    #: WA-166: sizes this person told ("1 load M-sand = 60 bags") who may not set one for the company: kept for them,
    #: so the code converts their lines and never asks again ({"<material_id>:<unit_id>": size}).
    sizes_said: dict[str, float] = field(default_factory=dict)
    #: WA-168: lines that need a size nobody gave yet ({material_id, from_unit_id, path, body, summary, key}); a
    #: "Don't know" next holds them for the admin (``POST /materials/size-requests``).
    size_needed: list[dict[str, Any]] = field(default_factory=list)
    #: [229]: the model said something was ready (or to tap Save) but nothing is held, even after one more try.
    nothing_held: bool = False
    #: [248]: lines (their card words) refused for their material and still not held after one more try: the reply
    #: says plainly they are not on the card, never "ready".
    not_held: list[str] = field(default_factory=list)
    #: WA-193: what the code took out of the model's words ("saved", "internals"), kept in the trace.
    reply_fixed: list[str] = field(default_factory=list)
    #: [243]: the reply language set this turn by the code ("auto" = cleared), "" when none was set.
    language_set: str = ""
    #: WA-268: they said, in their own words, that they do not know the open size (``size_not_known``).
    size_unknown: bool = False
    #: WA-277 step E: the tool areas open after this turn (tools on demand); the chat keeps them for the day.
    opened: list[str] = field(default_factory=list)
    #: WA-278 / WA-280: lines understood but waiting for one thing the person must say ({tool, arguments, gap, field,
    #: options, word}): the site, which of two listed materials, the unit, the person. The code keeps them, asks the
    #: one question with buttons, and prepares them itself when it is answered. Never thrown away, never redone.
    held: list[dict[str, Any]] = field(default_factory=list)


#: WA-154 (3 Nov, Paraclette: "Rana Mart" re-sent three times made three empty projects): a create the same person
#: already saved, the same within this many hours, is asked about once before it is prepared again.
REPEAT_WINDOW_S = 24 * 3600
#: Body fields that say how or when it was sent, not what it is.
_NOT_WHAT = frozenset({"channel", "source", "photo_object_key", "receipt_photo_key", "notes", "client_ref",
                       "media_object_keys"})


def create_fingerprint(tool: str, method: str, path: str, body: dict[str, Any]) -> str | None:
    """What a create IS (tool, route, its fields; text case- and space-insensitive), or None for anything that isn't a
    create. Two prepares with the same fingerprint make the same record twice."""
    if method != "POST" or tool == WORK_PHOTO_TOOL:  # WA-317: another photo of the same work is not a repeat
        return None

    def norm(v: Any) -> Any:
        if isinstance(v, str):
            return " ".join(v.casefold().split())
        if isinstance(v, dict):
            return {k: norm(x) for k, x in sorted(v.items()) if k not in _NOT_WHAT}
        if isinstance(v, list):
            return [norm(x) for x in v]
        return v

    return json.dumps([tool, path, norm(body)], sort_keys=True, default=str, ensure_ascii=False)


def line_key(tool: str, body: dict[str, Any]) -> str | None:
    """WA-294: what an update line records, loosely: the tool, its place, the material and quantity, or the labour
    report's trades and counts. The same key is the same update said again, whatever fields the code filled in later.
    None for anything that is not a material line or a labour report."""
    lines = sorted(
        [" ".join(str(line.get("trade") or "").casefold().split()), _number(line.get("headcount")),
         str(line.get("worker_id") or "")]
        for line in body.get("lines") or [] if isinstance(line, dict))
    if not body.get("material_id") and not lines:
        return None
    return json.dumps([tool, str(body.get("site_id") or body.get("project_id") or ""), str(body.get("material_id") or ""),
                       _number(body.get("quantity")), lines], default=str)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def cancelled_again(text: str, tool: str, body: dict[str, Any],
                    cancelled: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """WA-294 (live, 13 Nov and again 14 Nov with memory as state): a message brought back the lines of messages the
    person had cancelled. A line the same as one cancelled today is not prepared again unless THIS message says its
    numbers ("10 bag sand vannu" after the cancel is theirs again). Returns the cancelled entry it repeats, or None."""
    key = line_key(tool, body)
    hit = next((c for c in reversed(cancelled or []) if key and c.get("key") == key), None)
    if hit is None:
        return None
    numbers = [n for n in [_number(body.get("quantity")),
                           *(_number(line.get("headcount")) for line in body.get("lines") or [] if isinstance(line, dict))]
               if n is not None]
    return None if numbers and all(said_number(text, n) for n in numbers) else hit


#: Saved records a person can correct by talking (correct_saved_entry): one write that REPLACES the saved one.
#: Labour: a new report naming the one it corrects (corrects_report_id; BE-10 counts the latest).
CORRECTABLE = frozenset({"record_attendance"})
CORRECT_SAVED = "correct_saved_entry"


def remember_saves(recent: list[dict[str, Any]] | None, results: list[WriteResult], now: float) -> list[dict[str, Any]]:
    """The person's saved creates of the last REPEAT_WINDOW_S, newest last (kept in the conversation state). A
    correctable one also keeps what was saved and its id (item 3, 7 Nov: "alla, 6 mason aanu" after Save had no way to
    reach the saved report); one a correction replaced is forgotten, so the next correction finds the new one."""
    kept = [r for r in (recent or []) if now - float(r.get("at") or 0) < REPEAT_WINDOW_S]
    for r in results:
        fp = create_fingerprint(r.pending.tool, r.pending.method, r.pending.path, r.pending.body) if r.ok else None
        if not fp:
            continue
        if replaced := str(r.pending.body.get("corrects_report_id") or ""):
            kept = [k for k in kept if str(k.get("id") or "") != replaced]
        entry: dict[str, Any] = {"fp": fp, "summary": r.pending.summary, "at": now}
        saved_id = r.body.get("id") if isinstance(r.body, dict) else None
        if saved_id:  # WA-261: every saved record keeps its id, so "that leak is fixed" reaches the one just saved
            entry.update({"tool": r.pending.tool, "id": str(saved_id)})
        if r.pending.tool in CORRECTABLE and saved_id:
            entry.update({"tool": r.pending.tool, "path": r.pending.path, "body": r.pending.body, "id": str(saved_id)})
        kept.append(entry)
    return kept[-30:]


def saved_records_note(recent: list[dict[str, Any]] | None) -> str:
    """WA-261 (Ilan, 8 Nov: "Water tank leak" saved at 02:03, then "the leak is fixed, save it" was prepared with another
    id and Save said "Issue not found"): the records saved in this chat with their ids, for a follow-up on one (close,
    cancel, change, take back)."""
    rows = [r for r in (recent or []) if r.get("id") and r.get("tool")][-8:]
    if not rows:
        return ""
    listed = "\n".join(f"- {r['tool']}: {without_ids(str(r.get('summary') or ''))} (id {r['id']})" for r in rows)
    return ("\n\nRecords saved earlier in this chat, with their ids: a follow-up on one of these (\"that leak is fixed\", "
            "\"cancel that request\") uses its id; never another id:\n" + listed)


def correctable_saves(recent: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The saved records correct_saved_entry can reach, newest last (at most 5)."""
    return [r for r in (recent or []) if r.get("tool") in CORRECTABLE and r.get("id")][-5:]


def corrected_attendance(saved: dict[str, Any], lines: list[dict[str, Any]]) -> tuple[dict[str, Any], str] | str:
    """The labour report that replaces ``saved`` with ``lines`` changed (same trade: new count; 0 removes it; a new
    trade is added), and the card line drawn by the code ("✏️ Mason 8 → 6 · Helper 5"); or why it cannot."""
    old = [dict(line) for line in (saved.get("body") or {}).get("lines") or []]
    merged = [dict(line) for line in old]
    changes: list[str] = []
    for change in lines or []:
        trade = str(change.get("trade") or "").strip()
        try:
            count = int(change.get("headcount"))
        except (TypeError, ValueError):
            return f"headcount for {trade or 'a trade'} must be a whole number."
        if not trade or count < 0:
            return "each change needs its trade and a headcount (0 removes the trade)."
        same = next((m for m in merged if str(m.get("trade") or "").casefold() == trade.casefold()), None)
        before = int(same.get("headcount") or 0) if same else 0
        if same is None:
            if count:
                merged.append({"trade": trade, "headcount": count})
        elif count:
            same["headcount"] = count
        else:
            merged.remove(same)
        if before != count:
            changes.append(f"{same['trade'] if same else trade} {before} → {count}")  # the saved spelling
    if not changes:
        return "nothing changes: those are the numbers already saved."
    if not merged or not any(int(m.get("headcount") or 0) for m in merged):
        return "that would leave nobody on the report: say who came, or cancel it on the dashboard."
    changed = {c.rsplit(" ", 3)[0].casefold() for c in changes}
    kept = [f"{m['trade']} {m['headcount']}" for m in merged if str(m["trade"]).casefold() not in changed]
    body = {**saved["body"], "lines": merged, "corrects_report_id": saved["id"]}
    return body, "✏️ " + ", ".join(changes) + (" · " + ", ".join(kept) if kept else "")


@dataclass(frozen=True)
class Place:
    """A site (or a project with no site) an entry is reported to."""

    site_id: str | None
    project_id: str | None
    name: str


@dataclass(frozen=True)
class Places:
    """[213] (re-opens [209], 3 Nov: "Puthiya project undaakku, peru Zeta Plaza", then "20 bag cement vannu" went to the
    new, empty Zeta Plaza): the person's projects and sites, and the site they last reported to, so the CODE decides
    where an update goes. ``projects``: (id, name); ``sites``: (id, name, project_id)."""

    projects: tuple[tuple[str, str], ...]
    sites: tuple[tuple[str, str, str], ...]
    working: Place | None = None
    #: [215]: site / project ids they reported to, newest first (the order the site buttons come in).
    recent: tuple[str, ...] = ()

    def place(self, site_id: Any, project_id: Any) -> Place | None:
        for sid, name, pid in self.sites:
            if site_id and sid == str(site_id):
                return Place(sid, pid, name)
        for pid, name in self.projects:
            if project_id and pid == str(project_id):
                return Place(None, pid, name)
        return None


def site_scoped(tool: ApiTool) -> bool:
    """A write that reports something at a site (a receipt, labour, work, an issue, an expense, conditions); not one
    that creates or changes a project or site itself."""
    # Live, 15 Nov 16:14 (Aprodac): a report to send got the chat's working site ("Send report · Annex"), so a
    # project's report would have gone as one site's. A report is the project's unless they name a site.
    return (tool.is_write and not tool.path.startswith("/reports/")
            and ("site_id" in tool.body_fields or tool.path_params == ("site_id",)))


def _named(name: str, said: str) -> bool:
    whole = " ".join(name.casefold().split())
    return any(len(n) >= 3 and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said)
               for n in {whole, whole.split(",")[0].strip()})


def decide_site(text: str, places: Places, site_id: Any, project_id: Any, working: Place | None) -> Place | list[str]:
    """Where an update goes, decided by the code: the site or project named in this message, else the one they last
    reported to (``working``), else their only site; else the names to ask about (buttons). Creating or naming a
    project in an earlier message never makes it the reporting site."""
    said = " ".join(text.casefold().split())
    chosen = places.place(site_id, project_id)
    sites = [Place(sid, pid, name) for sid, name, pid in places.sites]
    named_sites = [s for s in sites if _named(s.name, said)]
    named_projects = [Place(None, pid, name) for pid, name in places.projects if _named(name, said)]
    if named_sites or named_projects:
        if chosen and chosen.site_id and chosen.site_id in {s.site_id for s in named_sites}:
            return chosen
        if len(named_sites) == 1:
            return named_sites[0]
        if len(named_projects) == 1 and not named_sites:
            project = named_projects[0]
            inside = [s for s in sites if s.project_id == project.project_id]
            if chosen and chosen.site_id and chosen.project_id == project.project_id:
                return chosen
            if len(inside) <= 1:
                return inside[0] if inside else project
            return [s.name for s in inside]
        return [s.name for s in named_sites] or [p.name for p in named_projects]
    if working is not None:
        return working
    # [215]: a project with no site yet is a place too; the ones they reported to recently come first.
    with_site = {s.project_id for s in sites}
    every = sites + [Place(None, pid, name) for pid, name in places.projects if pid not in with_site]
    if len(every) == 1:
        return every[0]
    rank = {pid: i for i, pid in enumerate(places.recent)}
    every.sort(key=lambda p: rank.get(p.site_id or p.project_id or "", len(rank)))
    return [p.name for p in every]


#: [219]: a reply this short answers the open question ("the second one", "yes", "randaamathe").
SHORT_ANSWER_WORDS = 4


def answers_question(text: str, question: dict[str, Any] | None) -> bool:
    """[219]: whether this message answers the question Mesiri asked last ({question, options}), decided by the code: a
    tap (it comes as the option's title), a reply naming one of its options, or a short reply. Anything else is a new
    request, and the open question is dropped ("Add Mohanlal to Live Mart B…" is not "which Rana Mart?")."""
    if not question or not (question.get("question") or question.get("options")):
        return True
    said = " ".join(text.casefold().split())
    if any(_named(str(o), said) or said == " ".join(str(o).casefold().split()) for o in question.get("options") or []):
        return True
    return len(said.split()) <= SHORT_ANSWER_WORDS


def question_left_open(question: str, options: list[str], reply: str) -> dict[str, Any] | None:
    """The question this turn leaves open: one asked with ``ask`` (or buttons the code built), else a reply that ends
    with a question (a plain-text "another one?")."""
    if question or options:
        return {"question": question or reply, "options": list(options)}
    last = (reply or "").strip().splitlines()[-1:] or [""]
    return {"question": last[0], "options": []} if last[0].rstrip("* _").endswith("?") else None


def same_name(name: Any, places: Places | None) -> list[str]:
    """[219]: the person's projects already called ``name`` (case and spacing aside)."""
    key = " ".join(str(name or "").casefold().split())
    return [n for _, n in (places.projects if places else ()) if key and " ".join(n.casefold().split()) == key]


#: [215]: at most this many sites as buttons, then "Other" (they say the site in words).
SITE_BUTTONS = 3
OTHER_SITE = "Other"


def site_options(names: list[str]) -> list[str]:
    return names if len(names) <= SITE_BUTTONS else [*names[:SITE_BUTTONS], OTHER_SITE]


#: [265]: the site of a project that has none yet; Save adds the site (named as the project) and puts its id in.
SITE_OF = "site-of:"
#: [277]: the project a line goes to when it is being created in the same message; Save makes it first and fills the id.
NEW_PROJECT = "new-project:"


def project_made_here(text: str, places: Places | None, new: list[PendingWrite]) -> str:
    """[277] (7 Nov, New India: "add the project Hospital ... 100 bags cement unloaded there" saved the cement at
    another site): the name of the ONE project this message is creating, when the message names no site or project
    that already exists; else "". An update said with it ("athil", "avide", "there") is about it: the code can tell
    from what the turn holds, with no list of pointing words."""
    making = [str(e.body.get("name") or "").strip() for e in new if e.tool == PROJECT_TOOL]
    if len(making) != 1 or not making[0]:
        return ""
    said = " ".join(text.casefold().split())
    for name in _place_names(places):
        if not _same_name(name, making[0]) and _named(name, said):
            return ""  # they named a place that exists: the update is for that one
    return making[0]


def _same_name(a: str, b: str) -> bool:
    return " ".join(a.casefold().split()) == " ".join(b.casefold().split())


def place_of_project(place: Place | list[str], tool: ApiTool) -> bool:
    """A report that needs a site, going to a project that has no site yet."""
    return (isinstance(place, Place) and place.site_id is None and bool(place.project_id)
            and ("site_id" in tool.required or tool.path_params == ("site_id",)))


def may_add_site(client: ApiClient) -> bool:
    """Whether Save may add a site for this sender: an admin (the API's rule); unknown (a login token) is let through
    and the API decides."""
    role = getattr(client, "role", None)
    return role is None or str(role).upper() == "ADMIN"


async def site_for_project(client: ApiClient, project_id: str, name: str = "") -> str | None:
    """[265]: the project's site; when it has none, its first one, named as the project (what sign-up does). The
    API's own checks decide (access, a duplicate name); None when no site could be had."""
    try:
        got = await client.call("GET", f"/projects/{project_id}/sites")
        rows = got.body if isinstance(got.body, list) else (got.body or {}).get("items") if isinstance(
            got.body, dict) else None
        if got.ok and rows:
            return str(rows[0].get("id"))
        if not name:
            project = await client.call("GET", f"/projects/{project_id}")
            name = str((project.body or {}).get("name") or "") if project.ok and isinstance(project.body, dict) else ""
        if not name:
            return None
        made = await client.call("POST", f"/projects/{project_id}/sites", json={"name": name},
                                 idempotency_key=new_idempotency_key())
    except Exception:  # noqa: BLE001 -- the line then says it could not be saved
        return None
    return str(made.body["id"]) if made.ok and isinstance(made.body, dict) and made.body.get("id") else None


def _site_ref(entry: PendingWrite) -> str | None:
    value = str(entry.body.get("site_id") or "")
    if value.startswith(SITE_OF):
        return value
    m = re.search(rf"/sites/({re.escape(SITE_OF)}[^/]+)", entry.path or "")
    return m.group(1) if m else None


def working_place(places: Places | None, entries: list[PendingWrite]) -> Place | None:
    """The site they are reporting to now: the last one in the ready list, else the last one they saved to."""
    if places is None:
        return None
    for e in reversed(entries):
        found = places.place(e.body.get("site_id") or _path_site(e.path), e.body.get("project_id"))
        if found is not None:
            return found
    return places.working


def last_reported(results: list[WriteResult], old: dict[str, Any] | None, day: str | None = None) -> dict[str, Any] | None:
    """The site of the last saved report ({site_id, project_id, date, recent}), kept in the conversation state.
    Creating a project, adding a site or a member (routes under /projects) never changes it ([215])."""
    for r in reversed(results):
        if not r.ok or (r.pending.path or "").startswith("/projects"):
            continue
        site, project = r.pending.body.get("site_id") or _path_site(r.pending.path), r.pending.body.get("project_id")
        if site or project:
            key = str(site or project)
            recent = [key, *(k for k in (old or {}).get("recent") or [] if k != key)][:10]
            return {"site_id": str(site) if site else None, "project_id": str(project) if project else None,
                    "date": day, "recent": recent}
    return old


def _path_site(path: str) -> str | None:
    m = re.match(r"^/dpr/site-days/([^/]+)/", path or "")
    return m.group(1) if m else None


SAVE_READY = "save_ready_entries"
#: The tool area that takes back a saved record (``tool_areas.AREAS``).
TAKE_BACK = "take_back"
#: The language of the person's message (``runtime.agent.wording.language_of``) as told to the model.
#: [243]: set at once by the code, never held on the card.
LANGUAGE_TOOL = "set_reply_language"
#: SS-34: how much Mesiri explains to this person (guided onboarding).
START_MODE_TOOL = "set_start_mode"
#: The person's own settings: set at once by the code, never a Ready-to-save line ([243], SS-34).
SET_AT_ONCE: frozenset[str] = frozenset({LANGUAGE_TOOL, START_MODE_TOOL})
LANGUAGE_LINES = {
    "english": "English",
    "manglish": "Manglish (Malayalam words in Latin letters; never Malayalam script)",
    "malayalam": "Malayalam script",
    "hinglish": "Hinglish (Hindi words in Latin letters; never Devanagari)",
    "hindi": "Hindi in Devanagari script",
}
ASK = "ask"
#: Body field the code fills with the photo of this message (a bill), never the model.
PHOTO_FIELD = "media_object_key"
#: WA-317: the site photos on a piece of work, and the tool that adds them to work already saved (``work_photo.py``).
PHOTOS_FIELD = "media_object_keys"
WORK_PHOTO_TOOL = "add_work_photo"
#: WA-135: the channel value the tools fix (``recorded_via`` / ``source``) is replaced by the one
#: the message really came by, so a sheet photo or a voice note is not recorded as typed text.
TEXT_CHANNEL = "whatsapp_text"
CHANNELS = frozenset({TEXT_CHANNEL, "whatsapp_voice", "whatsapp_image"})
#: PRC-02: the tool that changes a material in the list (its category in words, among others).
UPDATE_MATERIAL_TOOL = "update_material"
_ASK_TOOL = ToolSpec(name=ASK, description=(
    "Ask the person ONE short question you cannot work out yourself. With options (2-3 short "
    "choices) they answer with one tap. Put the question in your reply too."), parameters={
    "type": "object", "required": ["question"],
    "properties": {"question": {"type": "string"},
                   "options": {"type": "array", "items": {"type": "string"}, "description": "2-3 short choices"}},
})
#: WEB-60 (5 Nov: "Mesiri enthokke cheyyan pattum?" left no sign of what it was): the question about what Mesiri can do
#: is marked by this call, which writes nothing; the dashboard's Live plays Mesiri's introduction for it. One extra step,
#: on this question only (SOP rule 11).
EXPLAIN = "explain_mesiri"
_EXPLAIN_TOOL = ToolSpec(name=EXPLAIN, description=(
    "Call this first, once, when the person asks what Mesiri can do, how it helps, or how it works. It writes "
    "nothing and returns the What Mesiri does block. Then answer from that block."),
    parameters={"type": "object", "properties": {}})
#: WA-268 (requests [272] [273], 6 Nov: a spoken "I don't know, M-sand would be in cubic metres" to the size question
#: got the same question again; only the exact words of the "Don't know" button were taken): the model reads that they
#: do not know, in any words or language, and says so with this call; the code then gives the way out the button gives.
SIZE_NOT_KNOWN = "size_not_known"
_SIZE_NOT_KNOWN_TOOL = ToolSpec(name=SIZE_NOT_KNOWN, description=(
    "Call this, and nothing else, when the person says in ANY words or language that they do not know the size you "
    "asked for (\"ariyilla\", \"I don't know\", \"not sure\", \"pata nahi\", \"ask the supplier\"). It writes "
    "nothing: the code answers them with the way out. Never guess a size and never ask the same size again."),
    parameters={"type": "object", "properties": {}})
DROP_READY = "drop_ready_entries"
#: 2 Nov ([205], Paraclette: a project renamed by voice vanished from the list): a correction to a waiting entry
#: is ONE step the code applies in place. Drop-then-prepare let the model stop halfway and still say "ready".
CHANGE_READY = "change_ready_entry"
_CHANGE = {
    "type": "object", "required": ["number", "changes", "confirm_line"],
    "properties": {
        "number": {"type": "integer", "description": "The entry number from the ready list."},
        "changes": {"type": "array", "description": "Only the fields that change (field names as in the entry).",
                    "items": {"type": "object", "required": ["field", "value"],
                              "properties": {"field": {"type": "string"}, "value": {"type": "string"}}}},
        "confirm_line": {"type": "string", "description": "The entry's new one-line summary in their words."},
    },
}
_CHANGE["properties"]["changes"]["description"] = (  # [285]
    "Only the fields that change (field names as in the entry). A different material: field material_said, their "
    "own word for it (\"TMT steel\"), plus material_id when it is another listed material; the code checks it and "
    "prepares a new material when it is not in the list.")
_CORRECT_SAVED = {
    "type": "object", "required": ["number"],
    "properties": {
        "number": {"type": "integer", "description": "The saved record's number from 'Saved earlier in this chat'."},
        "lines": {"type": "array", "description": "Labour: only the trades that change, with their right count "
                  "(\"alla, 6 mason\" -> Mason 6; 0 removes a trade).",
                  "items": {"type": "object", "required": ["trade", "headcount"],
                            "properties": {"trade": {"type": "string"}, "headcount": {"type": "integer"}}}},
    },
}
_CORRECT_SAVED_SPEC = ToolSpec(name=CORRECT_SAVED, parameters=_CORRECT_SAVED, description=(
    "Correct a record ALREADY SAVED in this chat (listed under 'Saved earlier in this chat'): only what changes. It "
    "goes on the card and, on Save, replaces the saved one (never a second record). Use it for a correction right after "
    "a save (\"alla, 6 mason aanu\"); never ask them to send the whole line again."))
_NUMBERS = {
    "type": "object",
    "properties": {"numbers": {"type": "array", "items": {"type": "integer"},
                               "description": "The entry numbers from the ready list; leave out for all."}},
}
_READY_TOOLS = (
    ToolSpec(name=SAVE_READY, parameters=_NUMBERS, description=(
        "Save entries from the ready list. Only when the person clearly says to save or confirm them.")),
    ToolSpec(name=DROP_READY, parameters=_NUMBERS, description=(
        "Remove entries from the ready list: only when the person cancels them. To correct one, use change_ready_entry.")),
    ToolSpec(name=CHANGE_READY, parameters=_CHANGE, description=(
        "Correct ONE entry in the ready list in place (a new name, quantity, site, unit, date ...): it stays in the "
        "list with the changes. Use this for every correction of a waiting entry; never drop it to correct it.")),
)


class ApiAgent:
    def __init__(self, provider: Any, tools: dict[str, ApiTool], *, sop: str = SOP,
                 max_steps: int = MAX_STEPS, timeout_seconds: float = TIMEOUT_SECONDS,
                 capability: str | None = None) -> None:
        self._provider = provider
        self._tools = tools
        self._sop = sop
        self._max_steps = max_steps
        self._timeout = timeout_seconds
        #: The control-panel route the provider resolves the model by ("api_agent").
        self._capability = capability

    def system_prompt(self, *, sender_name: str, today: dt.date, ready: list[PendingWrite] | None = None,
                      facts: str = "", open_areas: set[str] | None = None) -> str:
        who = f"You are talking to {sender_name}. " if sender_name else ""
        # WA-272: the "What Mesiri does" block (about 2,400 tokens) was here on every message; it now comes back
        # from explain_mesiri, the call SOP rule 11 asks for first on that one question.
        # WA-277 step E: with tools on demand (``open_areas`` given) the rules of the closed areas wait with their tools.
        sop = self._sop if open_areas is None else tool_areas.sop_for(self._sop, open_areas)
        prompt = f"{sop}\n\n{who}Today is {today.isoformat()} ({today.strftime('%A')})."
        if facts:
            prompt += f"\n\n{facts}"
        if ready:
            listed = "\n".join(f"{i}. {e.summary}  ({e.tool}: {json.dumps(e.body, ensure_ascii=False, default=str)[:400]})"
                               for i, e in enumerate(ready, 1))
            prompt += f"\n\nReady, waiting for the person's confirmation (not saved):\n{listed}"
        return prompt

    async def run(self, client: ApiClient, text: str, *, history: list[ChatMessage] | None = None,
                  ready: list[PendingWrite] | None = None, sender_name: str = "",
                  timezone: str = "Asia/Kolkata", correlation_id: str | None = None,
                  facts: str = "", photo_key: str | None = None, site_photos: list[str] | None = None, language: str | None = None,
                  actions: dict[str, tuple[ToolSpec, Any]] | None = None,
                  channel: str = TEXT_CHANNEL, recent_saves: list[dict[str, Any]] | None = None,
                  repeat_ok: list[str] | None = None, places: Places | None = None,
                  open_question: dict[str, Any] | None = None, sizes: dict[str, Any] | None = None,
                  may_set_sizes: bool = True, language_chosen: bool = False,
                  size_open: list[dict[str, Any]] | None = None, day_starts_at: str | None = None,
                  on_demand: bool | None = None, open_areas: list[str] | None = None,
                  holds: list[dict[str, Any]] | None = None,
                  cancelled: list[dict[str, Any]] | None = None) -> ApiTurn:
        """``facts``: what the agent starts from (projects, sites, materials, units), read
        before the model runs. ``photo_key``: the photo this message carried; a write that
        takes a photo (an expense) gets it attached by the code. ``site_photos``: photos of the site from this message
        or waiting for its answer, for ``add_work_photo`` (WA-317). ``actions``: tools the caller
        runs itself, by name: ``(spec, async handler(arguments) -> content)``. ``channel``: how the
        message came (``whatsapp_text`` | ``whatsapp_voice`` | ``whatsapp_image``), recorded on the entry.
        ``places``: the person's projects and sites; with it, the code decides the site of every report ([213]).
        ``open_question``: the question Mesiri asked last ({question, options}); a message that does not answer it
        drops it ([219]). ``sizes``: the sizes this person told before (WA-166); ``may_set_sizes``: whether they may
        set a size for the whole company (an admin or a project manager); if not, their size converts their own lines.
        ``on_demand`` (WA-277 step E): the call carries the core tools and ``open_tools``; ``open_areas`` are the
        areas this chat opened earlier today. None: the environment decides (``tool_areas.default_on``).
        ``cancelled``: the lines cancelled in this chat today ({summary, key, at}); one prepared again without this
        message saying it is not prepared (WA-294)."""
        channel = channel if channel in CHANNELS else TEXT_CHANNEL
        on_demand = tool_areas.default_on() if on_demand is None else on_demand
        # An entry waiting for Save keeps its area open: a correction of it needs that tool's fields.
        opened: set[str] = {a for a in [*(open_areas or []), *(tool_areas.area_of(e.tool) for e in ready or [])]
                            if a in tool_areas.AREAS} if on_demand else set()
        if on_demand and any(r.get("id") for r in recent_saves or []) and TAKE_BACK in tool_areas.AREAS:
            # Live, Aprodac 14 Nov 01:03 UTC: "randu cement alla, randu plumber" after Save: the saved cement could not
            # be taken back (undo_receipt was behind a closed area). Something saved in this chat keeps it reachable.
            opened.add(TAKE_BACK)
        just_opened: list[str] = []  # areas opened by the model in the run that just ended
        # WA-278 / WA-280: lines waiting for one answer. ``held_lines``: after this turn (carried or new);
        # ``code_prepared``: the ones the code prepared in this turn from the answer just given.
        held_lines: list[dict[str, Any]] = []
        code_prepared: list[PendingWrite] = []
        report_gone: list[str] = []  # WA-278: today's report had already gone when it was asked for (its link)
        opened_calls: list[dict[str, Any]] = []  # the open_tools calls of this turn, for the trace
        from mesiri.domains.organizations.settings import WORKING_DAY_STARTS_DEFAULT, working_day

        # Fix 2: the working day, not the calendar day ("innu 4 mason" at 00:05 is about the day that just ended).
        today = working_day(clock.at(dt.datetime.now(ZoneInfo(timezone or "Asia/Kolkata"))),
                            day_starts_at or WORKING_DAY_STARTS_DEFAULT)
        waiting: list[PendingWrite | None] = list(ready or [])  # None = saved or dropped this turn
        new: list[PendingWrite] = []
        saved_list = correctable_saves(recent_saves)  # item 3: what was saved in this chat, correctable by talking
        saved: list[WriteResult] = []
        asked: dict[str, Any] = {}
        #: WEB-68: the account question the code asked this turn (it is put in the reply if the model left it out).
        account_asked: list[str] = []
        acted: list[str] = []
        unit_ask: list[str] = []  # buttons for a unit (or a person, [207]) nobody could settle; cleared once settled
        links: list[str] = []  # WA-141: dashboard links built this turn
        handled: set[str] = set()  # the tools the handler ran this turn
        link_held: set[str] = set()  # WA-277: pages whose link was held back once this turn (links.IN_CHAT)
        changed: list[int] = []  # [205]: waiting entries corrected in place this turn
        repeat_asked: list[str] = []  # WA-154: creates asked about this turn
        dropped_with_figure: dict[str, Any] = {}  # WA-293: entries removed by a message that gives a new number
        code_told: list[dict[str, Any]] = []  # WA-155: passed to the team by the code
        site_ask: list[str] = []  # [213]: site names to ask about when the code cannot tell the site
        exists: list[str] = []  # [219]: what the code says about a project that already exists
        sizes_said: dict[str, float] = {}  # WA-166: sizes told this turn by someone who may not set the company's
        size_needed: list[dict[str, Any]] = []  # WA-168: lines waiting for a size nobody gave yet
        # [232]: a size question is open (code-drawn, bigger unit first): a number in the reply answers it, however long
        # the message (a voice note), decided here by its kind; the line waiting for it is never dropped.
        open_sizes = [n for n in (size_open or []) if any(
            e is not None and e.idempotency_key == n.get("key") and SIZE_UNKNOWN.search(e.summary) for e in waiting)]
        taken_need = next((n for n in open_sizes if answers_size(text, n)), None)
        taken_size: tuple[Decimal, str] | None = None  # WA-288: "2 ton" for a size asked in kg: (2000, the line)
        size_refused = ""
        if taken_need is not None and (count := size_answer(text, taken_need)) is not None:
            taken_size, size_refused = await size_in_other_unit(client, text, count, taken_need)
            if size_refused:  # a unit the code cannot turn into the one asked: never taken as that one
                taken_need = None
        code_lines: dict[tuple[str, str], str] = {}  # [232]: (material, from unit) -> the line the code drew
        size_unknown: list[bool] = []  # WA-268: the model read "I don't know the size" in their words
        dropped = "" if taken_need is not None or size_refused or answers_question(text, open_question) else str(
            (open_question or {}).get("question") or " / ".join((open_question or {}).get("options") or []))
        decides_site = places is not None and (len(places.sites) > 1 or len(places.projects) > 1)
        tz = ZoneInfo(timezone or "Asia/Kolkata")
        their_words = " ".join([*(m.text or "" for m in history or [] if m.role == "user"), text])
        # WA-284: the person's message before this one (a line said there is prepared on this answer).
        last_said = next((m.text or "" for m in reversed(history or []) if m.role == "user"), "")
        tries: dict[str, int] = {}  # [243]: a body Mesiri could not translate is sent back to the model once per tool
        separate: set[str] = set()  # [285]: names the person told apart from a listed material ("TMT steel", not Steel)

        async def english(word: str) -> str:
            """[248]: Mesiri's own English for a word the person said ("സിമൻ്റ്" -> "Cement"), or ""."""
            return (await to_english(self._provider, [word], correlation_id, latin=True)).get(word, "")
        reply_in = LANGUAGE_LINES.get(language or "", "their language")
        language_set: list[str] = []

        def hold_line(name: str, arguments: dict[str, Any], gap: str, field_: str, options: list[str],
                      word: str = "", entry_key: str = "") -> ToolOutcome:
            """WA-280: one way to keep a line the code cannot finish without the person (the site, which listed
            material, the unit, the person): the call is kept as the model made it, the code asks ONE question with
            buttons, and when it is answered the code puts the answer in ``field_`` and prepares the line itself."""
            hold: dict[str, Any] = {"tool": name, "arguments": dict(arguments), "gap": gap, "field": field_,
                                    "options": [o for o in options if o], "word": word}
            if entry_key:
                hold["entry_key"] = entry_key  # a correction: the waiting line it changes, found again by its key
            held_lines[:] = [h for h in held_lines if not (h["tool"] == name and h["arguments"] == hold["arguments"])]
            held_lines.append(hold)
            return ToolOutcome(content={"status": HELD_STATUS[gap], "note": held_note(gap)})

        def chosen(arguments: dict) -> list[int]:
            numbers = arguments.get("numbers") or range(1, len(waiting) + 1)
            return [n for n in (int(x) for x in numbers) if 1 <= n <= len(waiting) and waiting[n - 1] is not None]

        async def resized(material_id: str, unit_id: str) -> int:
            """WA-197: a size was just given: each line held with that size unknown (" (1 Loads = how many Bags?)") is checked
            again, so it shows (and saves) what it is in stock. Never a second copy of the line. Returns how many."""
            count = 0
            for rows in (waiting, new):
                for i, e in enumerate(rows):
                    if (e is None or str(e.body.get("material_id") or "") != material_id
                            or str(e.body.get("unit_id") or "") != unit_id or not SIZE_UNKNOWN.search(e.summary)):
                        continue
                    body = dict(e.body)
                    problem, note = await settle_stock_unit(
                        client, body, [*waiting, *new], {**(sizes or {}), **sizes_said}, sender_name)
                    if problem:
                        continue
                    rows[i] = replace(e, body=body, summary=SIZE_UNKNOWN.sub("", e.summary) + note)
                    size_needed[:] = [x for x in size_needed if x["key"] != e.idempotency_key]
                    count += 1
            return count

        def correct_saved(arguments: dict[str, Any]) -> dict[str, Any]:
            """Item 3: a saved record corrected by talking, as ONE write that replaces it, on the card for one Save."""
            try:
                saved = saved_list[int(arguments.get("number")) - 1]
            except (TypeError, ValueError, IndexError):
                return {"error": f"number must be 1 to {len(saved_list)} from 'Saved earlier in this chat'."}
            if saved.get("tool") == "record_attendance":
                built = corrected_attendance(saved, list(arguments.get("lines") or []))
                if isinstance(built, str):
                    return {"error": f"Nothing is prepared: {built}"}
                body, line = built
                entry = PendingWrite(tool="record_attendance", method="POST", path=str(saved["path"]), params={},
                                     body=body, summary=line, idempotency_key=new_idempotency_key())
                # Live, Aprodac 14 Nov 01:04 UTC: the same correction asked again went on the card twice. One correction
                # per saved report waits: the same one is not added again; a different one takes its place.
                replaces = str(body.get("corrects_report_id") or "")
                for i, e in enumerate(waiting):
                    if e is not None and e.tool == entry.tool and str(e.body.get("corrects_report_id") or "") == replaces:
                        if e.body == body:
                            return {"status": "already on the card, NOT saved", "note": (
                                "This correction is already on the card; nothing was added. Say it in one short line.")}
                        waiting[i] = replace(entry, idempotency_key=e.idempotency_key)
                        changed.append(i + 1)
                        return {"status": "changed on the card, NOT saved", "note": (
                            "The correction waiting on the card now says this; on Save it replaces the saved report.")}
                new[:] = [e for e in new if not (e.tool == entry.tool
                                                 and str(e.body.get("corrects_report_id") or "") == replaces)]
                new.append(entry)
                return {"status": "ready, NOT saved", "note": (
                    "On the card now; on Save it replaces the saved report (no second report). Say it in one short line "
                    "in their language; do not repeat the card line.")}
            return {"error": "That record cannot be corrected here yet: tell them it can be changed on the dashboard."}

        async def change_entry(arguments: dict) -> dict[str, Any]:
            try:
                n = int(arguments.get("number") or 0)
            except (TypeError, ValueError):
                n = 0
            if not 1 <= n <= len(waiting) or waiting[n - 1] is None:
                # WA-277 step C (New India, 11 Nov: "there is no waiting entry 3" after the model itself had dropped
                # it, then the same call again): the refusal says what IS waiting and what to do, never a dead end.
                left = [str(i) for i, e in enumerate(waiting, 1) if e is not None]
                done = (f"Entry {n} was already changed or removed in this turn; do not change it again. "
                        if 1 <= n <= len(waiting) else "")
                return {"error": (
                    f"there is no waiting entry {arguments.get('number')}. {done}"
                    + (f"Waiting now: {', '.join(left)}." if left else "Nothing from the list is waiting now.")
                    + " A line prepared in this turn is already on the card: leave it as it is.")}
            entry = waiting[n - 1]
            tool = self._tools.get(entry.tool)
            raw = arguments.get("changes") or []
            pairs = raw.items() if isinstance(raw, dict) else ((c.get("field"), c.get("value")) for c in raw if isinstance(c, dict))
            changes = {str(k): _typed(entry.body.get(str(k)), v) for k, v in pairs if k}
            # WA-277 step C (5 Nov, "10 bag baby metal aanu vannathu": the new line sent as a change was refused,
            # "cannot change confirm_line", three calls lost): the line is the entry's summary, never a field of the
            # record; given as a change it is taken as the line.
            line_change = str(changes.pop(CONFIRM_ARG, "") or "").strip()
            if line_change and not str(arguments.get(CONFIRM_ARG) or "").strip():
                arguments = {**arguments, CONFIRM_ARG: line_change}
            # [285] (live, 11 Nov, New India): the material check asked for material_said and this refused it, so
            # "Steel ennallathu maattittu TMT steel aakku" went round three times and nothing changed. Their word for
            # the material is what the check reads, never a field of the record.
            said = " ".join(str(changes.pop(MATERIAL_SAID, "") or "").split())
            has_material = tool is not None and "material_id" in tool.body_fields
            unknown = [k for k in changes if tool is None or k not in tool.body_fields]
            if unknown or not (changes or (said and has_material)):
                return {"error": (
                    f"cannot change {', '.join(unknown) or 'nothing'}; fields: {', '.join(tool.body_fields) if tool else '-'}"
                    + (" (the line alone changes nothing that is saved: give the field that changes too"
                       + (f"; for another material that is {MATERIAL_SAID}, their own word for it" if has_material else "")
                       + ")" if line_change and not unknown else ""))}
            body = {**entry.body, **changes}
            if has_material and ("material_id" in changes or said):  # [210]: a corrected material is checked like a new line
                before_id = str(entry.body.get("material_id") or "")
                found: dict[str, Any] = {}
                taught = [(e.path.split("/")[2], str(e.body.get("alias") or "")) for e in [*waiting, *new]
                          if e is not None and e.tool == ALIAS_TOOL]
                problem, buttons = await settle_material(client, body, said, text, taught, english, found)
                if (not problem and said and is_uuid(before_id) and str(body.get("material_id") or "") == before_id
                        and (listed := await narrower_than(client, said, before_id))):
                    # [285]: the line is on Steel and they say make it "TMT steel": the list's Steel is what they are
                    # correcting away from, so it is a separate material (the trade-name match [254] stands for a
                    # first line, never for this correction).
                    found = {"new_name": title(said), "near": [listed]}
                    separate.add(alias_key(title(said)))  # its add is not refused as the listed one's trade name
                if found.get("new_name") and not str(body.get("material_id") or "").startswith(NEW):
                    confirm_line = str(arguments.get("confirm_line") or "").strip() or entry.summary
                    redo = {k: v for k, v in body.items() if k != "material_id"}
                    outcome = await new_material_with_line(entry.tool, {**redo, CONFIRM_ARG: confirm_line,
                                                                        MATERIAL_SAID: said}, found)
                    content = outcome.content if outcome is not None and isinstance(outcome.content, dict) else {}
                    if outcome is not None and not content.get("error"):
                        waiting[n - 1] = None  # the line is on the new material now, never two copies of it
                        changed.append(n)
                        return {**content, "status": "changed: the line is now on the new material, NOT saved",
                                "entry": n, "now": confirm_line}
                    if content.get("error"):  # never "changed" with the line still on the old material
                        return {"error": content["error"]}
                if problem and len(buttons) > 1:
                    # WA-280: a correction to "metal" (either listed aggregate): kept, the code asks which one.
                    return held_content(hold_line(CHANGE_READY, arguments, GAP_MATERIAL, MATERIAL_SAID, buttons,
                                                  word=said, entry_key=entry.idempotency_key))
                if problem:
                    unit_ask[:] = buttons
                    if not said:
                        # Step C: here their word goes in as a change (the same call the refusal of 11 Nov asked for
                        # and the next check refused): said where the model reads it.
                        problem += (f" In this tool that is one more item in `changes`: field {MATERIAL_SAID}, value "
                                    "their own word for the material.")
                    return {"error": problem}
            if "unit_id" in body and ("unit_id" in changes or "unit" in changes):
                problem = await settle_unit(client, body)
                if problem:
                    return held_content(hold_line(CHANGE_READY, arguments, GAP_UNIT, "unit_id",
                                                  await unit_buttons(client), entry_key=entry.idempotency_key))
            unit_note = ""
            size_note = ""
            category_note = ""
            if entry.tool in (ADD_TOOL, UPDATE_MATERIAL_TOOL) and {"name", "category"} & set(changes):
                # PRC-02: a waiting material renamed or moved gets its category worked out again, never the old one.
                if entry.tool == ADD_TOOL or "category" in changes:
                    body.pop("category_id", None)
                    label, _ = await settle_category(client, body, ask=False)
                    category_note = f"{CATEGORY_NOTE}{label}" if label else ""
            if "unit_id" in body and {"unit_id", "unit", "material_id", "quantity"} & set(changes):
                # WA-165: a corrected unit, material or quantity is checked against the stock unit like a new line.
                sized: dict[str, Any] = {}
                problem, unit_note = await settle_stock_unit(
                    client, body, [*waiting, *new], {**(sizes or {}), **sizes_said}, sender_name, sized)
                if problem:  # WA-197: the change goes through; the size is asked beside it
                    size_note = problem
            summary = (str(arguments.get("confirm_line") or "").strip() + unit_note) or entry.summary
            if entry.tool in (ADD_TOOL, UPDATE_MATERIAL_TOOL) and {"name", "category"} & set(changes):
                summary = without_category_note(summary) + category_note
            key = new_idempotency_key()
            waiting[n - 1] = PendingWrite(tool=entry.tool, method=entry.method, path=entry.path, params=entry.params,
                                          body=body, summary=summary, idempotency_key=key)
            if size_note:
                size_needed[:] = [x for x in size_needed if x["key"] != entry.idempotency_key]
                size_needed.append({"material_id": body["material_id"], "from_unit_id": body["unit_id"],
                                    "path": entry.path, "body": dict(body), "key": key, "summary": summary, **sized})
            changed.append(n)
            before, after = str(entry.body.get("material_id") or ""), str(body.get("material_id") or "")
            moved = moved_off_new(waiting, before, after, self._tools.get(ALIAS_TOOL),
                                  await material_name(client, after) if before.startswith(NEW) and is_uuid(after) else "")
            return {"status": "changed in the ready list, NOT saved", "entry": n, "now": summary, **moved,
                    **({"size": size_note.strip()} if size_note else {})}

        async def new_material_with_line(name: str, arguments: dict, found: dict[str, Any]) -> ToolOutcome | None:
            """[268]: a line for a material not in the list: the new material and the line, both on the card (one Save
            adds the material, then records the line). None when either cannot be prepared (the model is told instead)."""
            material = str(found["new_name"])
            tries[f"{ADD_TOOL}:category"] = 1  # its category comes from its name, or none: never a question
            unit_id = str(arguments.get("unit_id") or "")
            codes = {str(u.get("id")): str(u.get("code") or "").lower() for u in await _units(client)}
            from mesiri.domains.materials.unit_conversion import natural_stock_unit

            # Counted in the unit they said, unless that is a delivery's unit (a drum, a load) and its kind has its own.
            delivery = codes.get(unit_id) in NOT_A_STOCK_UNIT and natural_stock_unit(material) is not None
            counted = {"default_unit_id": unit_id} if is_uuid(unit_id) and not delivery else {}
            added = await handler(ADD_TOOL, {"name": material, CONFIRM_ARG: f"New material: {material}", **counted})
            content = added.content if isinstance(added.content, dict) else {}
            if content.get("error") or not new or new[-1].tool != ADD_TOOL:
                return None
            adding = new[-1]
            line = await handler(name, {**arguments, "material_id": f"{NEW}{material}"})
            content = line.content if isinstance(line.content, dict) else {}
            if content.get("error"):
                new.remove(adding)  # never a material added with no line for it
                return line
            near = " or ".join(found.get("near") or [])
            return ToolOutcome(content={**content, "note": str(content.get("note") or "") + (
                f" The code also prepared adding {material} to their material list (it saves first, with this line): "
                "do not call add_material for it. Say in ONE line, in their language, that it is new and Save adds it"
                + (f", and that if it is {near} they can just say so" if near else "") + ".")})

        async def handler(name: str, arguments: dict) -> ToolOutcome:
            handled.add(name)
            if name == TELL_THE_TEAM:
                # TM-18 / WA-126: the same feedback tool as v2. It writes nothing: the call is in the
                # turn's trace, which the team bot's production watch reads, builds, and reports back.
                return ToolOutcome(content={"status": feedback_instruction(arguments)})
            if name == WEB_LINK:
                # WA-141: the dashboard address is built by the code, never written by the model.
                built = build_link(arguments, today=today.isoformat())
                page = str(arguments.get("page") or "")
                if "url" in built and page not in link_held and not handled & set(IN_CHAT.get(page, ())) and (
                        note := in_chat_note(page, self._tools)):
                    # WA-277 (round 5b and after): "Give daily reports" got the reports page's link and no report
                    # on the real model; a rule in the SOP and then a note beside the link were both passed over.
                    # The link is held back once: the tool that gives the thing here first, or the link asked again.
                    link_held.add(page)
                    return ToolOutcome(content={"status": "no link yet", "note": note})
                if "url" in built:
                    links.append(built["url"])
                return ToolOutcome(content=built)
            if name == tool_areas.OPEN:
                area = str(arguments.get("area") or "").strip()
                if area not in tool_areas.AREAS:
                    return ToolOutcome(content={"error": "no such area; the areas are: "
                                                + ", ".join(tool_areas.closed_areas(self._tools, opened))})
                if area in opened:
                    return ToolOutcome(content={"status": "already open: its tools are in your tool list, use them"})
                opened.add(area)
                just_opened.append(area)
                # The run stops here and goes on at once with the area's tools in the list (``ask_model``).
                return ToolOutcome(content={"status": "opened"}, stop=True)
            if name == SIZE_NOT_KNOWN:
                size_unknown.append(True)
                return ToolOutcome(content={"status": "the code answers them now: write nothing more"})
            if name == EXPLAIN:
                return ToolOutcome(content={"status": "answer from this block, in their language, "
                                                      "at most 6 short lines with an example message each",
                                            "what_mesiri_does": what_mesiri_does(self._tools)})
            if name == ASK:
                asked["question"] = str(arguments.get("question") or "").strip()
                asked["options"] = [str(o).strip()[:20] for o in (arguments.get("options") or []) if str(o).strip()][:3]
                return ToolOutcome(content={"status": "the options are shown as buttons under your reply"})
            if name == SAVE_READY and waiting and (taken_need is not None or code_records) and not says_save(text):
                # Live, Aprodac 14 Nov 01:02 UTC: "1cum msand = 30 bag" answered the size question and the model saved
                # the whole card. An answer fills a gap; it confirms the card only when it also says save ([232]:
                # "oru load-il 200 bar undakum, save cheythoo"). Otherwise Save stays the person's tap.
                return ToolOutcome(content={"status": "not saved: this message answers Mesiri's question", "note": (
                    "This message only answers the question Mesiri asked. Nothing was saved: the card goes back with its "
                    "Save button. Do not say anything was saved.")})
            if name == SAVE_READY and waiting:
                numbers = chosen(arguments)
                # [232]: a size prepared in this same message ("oru load-il 200 bar, save cheythoo") saves with the lines it
                # converts, before them (Save puts settings first), never after: the line would be held for no size.
                sizes_now = [e for e in new if e.tool == CONVERSION_TOOL]
                everything = await confirm(client, [*sizes_now, *(waiting[n - 1] for n in numbers)],  # type: ignore[misc]
                                           _place_names(places))
                results = everything[len(sizes_now):]
                saved.extend(everything)
                new[:] = [e for e in new if e not in sizes_now]
                for n in numbers:
                    waiting[n - 1] = None
                return ToolOutcome(content={"results": [
                    {"entry": n, "summary": r.pending.summary, "saved": r.ok and not held(r),
                     **({"held": "for the admin to give the size; saves by itself then"} if held(r) else {}),
                     **({} if r.ok else {"refused": _detail(r.body)})} for n, r in zip(numbers, results, strict=True)]})
            if name == DROP_READY and waiting:
                numbers = chosen(arguments)
                if not dropped_with_figure and (figure := new_figure(
                        text, [waiting[n - 1] for n in numbers], len(waiting))):  # type: ignore[misc]
                    # WA-293: checked when the turn is done; the model may be about to prepare the corrected line.
                    dropped_with_figure.update(figure=figure, entries={n: waiting[n - 1] for n in numbers})
                for n in numbers:
                    waiting[n - 1] = None
                return ToolOutcome(content={"dropped": numbers})
            if name == CHANGE_READY and waiting:
                return ToolOutcome(content=await change_entry(arguments))
            if name == CORRECT_SAVED and saved_list:
                return ToolOutcome(content=correct_saved(arguments))
            if name == CHANGE_READY and not waiting and saved_list:
                # Live, 7 Nov 17:50: "alla, 6 mason aanu" after Save went to change_ready_entry with a made-up id.
                return ToolOutcome(content={"error": (
                    "Nothing is waiting: that record is already saved. Use correct_saved_entry with its number from "
                    "'Saved earlier in this chat' and only what changes.")})
            if name in (SAVE_READY, DROP_READY, CHANGE_READY, CORRECT_SAVED):
                # WA-277 step C (7 Nov, "alla, 6 mason aanu": "no tool named change_ready_entry", and the person was
                # asked to send the whole line again): a list tool called with nothing in the list is answered with
                # what is true and what to do next, never as a tool that does not exist.
                return ToolOutcome(content={"error": (
                    "Nothing is waiting in the ready list" + ("" if name != CORRECT_SAVED else
                                                               " and no saved record of this chat can be corrected here")
                    + ", so there is nothing to save, cancel or change. Do not call this again. If my message gives "
                    "an update or a corrected figure, prepare it now as a new line with its own tool; otherwise tell "
                    "me in one short line that nothing is waiting.")})
            if actions and name in actions:
                if name == SEND_REPORT and name in acted:
                    # [303]: the code already sent this turn's report PDF; one copy is enough.
                    return ToolOutcome(content={"status": "already sent to their WhatsApp in this turn: do not send "
                                                          "it again; say it went"})
                acted.append(name)
                return ToolOutcome(content=await actions[name][1](arguments))
            tool = self._tools.get(name)
            if tool is None:
                return ToolOutcome(content={"error": f"no tool named {name}"})
            if name in SET_AT_ONCE:
                # [243] / SS-34: a person's own setting is not a record: the code sets it at once, never a
                # Ready-to-save line.
                response = await client.call(tool.method, tool.path, json={
                    f: arguments[f] for f in tool.body_fields if f in arguments})
                acted.append(name)
                if response.ok and name == LANGUAGE_TOOL:
                    language_set[:] = [str(arguments.get("reply_language") or "")]
                done = ("set now (not on the card, nothing to save); reply in that language from this reply on"
                        if name == LANGUAGE_TOOL else "set now (not on the card, nothing to save)")
                return ToolOutcome(content={"status": done if response.ok else f"not set: {_detail(response.body)}"})
            site_note = ""
            unit_note = ""  # WA-166: "(= 60 bags)" -- what a line in another unit is in stock, seen before Save
            size_hint = ""  # WA-166: a held line for a new material that needs its size asked in this turn
            filled_unit = ""  # WA-197: the unit the code filled in (none was said), shown on the line
            line_key = ""  # WA-197: the key of a line held with its size asked (the "Don't know" hold uses it)
            made_here = project_made_here(text, places, new) if site_scoped(tool) else ""
            if made_here:
                # [277]: the update is about the project this message creates: it goes on it, whatever site the model
                # picked; Save makes the project and its first site, then this line.
                ref = f"{NEW_PROJECT}{made_here}"
                arguments = {k: v for k, v in arguments.items() if k != "site_id"}
                arguments["site_id"] = f"{SITE_OF}{ref}"
                if "project_id" in tool.body_fields:
                    arguments["project_id"] = ref
                site_note = f" · 📍 *{made_here}* (new project)"
            elif decides_site and site_scoped(tool):
                # [213]: the code decides where a report goes, never the model (it took the project just created).
                working = working_place(places, [e for e in waiting if e is not None] + new)
                place = decide_site(text, places, arguments.get("site_id"), arguments.get("project_id"), working)  # type: ignore[arg-type]
                if place_of_project(place, tool) and not may_add_site(client):
                    # [265]: only an admin adds a site (the API's rule): a supervisor gets the choice now, never a
                    # Save that fails.
                    others = [n for _, n, _ in places.sites] if places else []
                    site_ask[:] = site_options(others)
                    return ToolOutcome(content={"error": (
                        f"{place.name} has no site yet, and only an admin can add one. Nothing was prepared. Tell the "
                        "person that in one short line (their admin adds the site, on the dashboard or by asking Mesiri)"
                        + (", and ask with `ask` whether it goes to one of these instead: " + ", ".join(site_ask)
                           if site_ask else "") + ".")})
                if place_of_project(place, tool):
                    # [265] (5 Nov, Sahal: "Supermarket Kerala" made on WhatsApp had no site, so picking it only asked
                    # "which site?" again): the line goes on the project; Save gives it its site first.
                    place = Place(f"{SITE_OF}{place.project_id}", place.project_id, place.name)
                    site_note = " (new site)"
                if isinstance(place, list) or (place.site_id is None and "site_id" in tool.required):
                    # WA-278 (Aprodac, 12 Nov 02:12: cement and 30 masons were refused here for their site, only
                    # "send the report" was left, and after the site tap the model prepared the report alone, then
                    # the cement as usage): the line is not thrown away for the model to do again. The code keeps
                    # the call, asks the site itself (buttons), and prepares the line when the site is answered.
                    names = place if isinstance(place, list) else [place.name]
                    site_ask[:] = site_options(names)
                    return hold_line(name, arguments, GAP_SITE, "site_id", [])  # its buttons: site_ask
                arguments = {k: v for k, v in arguments.items() if k != "site_id"}
                if place.site_id:
                    arguments["site_id"] = place.site_id
                if "project_id" in tool.body_fields and place.project_id:
                    arguments["project_id"] = place.project_id
                if site_note:  # [265]: Save adds this project's first site
                    site_note = f" · 📍 *{place.name}*{site_note}"
                elif working is not None and place != working:
                    site_note = f" · 📍 *{place.name}* (not {working.name})"
            if not tool.is_write and places is not None and (fixed_project := site_project(arguments, places)):
                # WA-291 (live, 13 Nov): a look-up of Main Block's day sent another project's id with Main Block's site;
                # the API answers a site and project that do not belong together with nothing, and the reply said
                # "nothing recorded at Main Block today" when 12 workers and 95 bags were. A site is in one project:
                # the code puts that project on the look-up.
                arguments = {**arguments, "project_id": fixed_project}
            new_ref = None
            if tool.is_write and name != ADD_TOOL and "material_id" in (*tool.body_fields, *tool.path_params):
                # [217]: a line for a material waiting in the list to be added names it new:<name>; Save fills the id.
                adding = [str(e.body.get("name") or "") for e in [*waiting, *new] if e is not None and e.tool == ADD_TOOL]
                new_ref = pending_ref(arguments.get("material_id"), adding) or pending_ref(arguments.get(MATERIAL_SAID), adding)
                said = str(arguments.get(MATERIAL_SAID) or "").strip()
                if not new_ref and adding and said and not pending_ref(said, adding):
                    # [248] (5 Nov, New India: "20 wash basins" said as "വാഷ് ബേസിൻ" right after adding Wash Basin; the
                    # model gave the line a made-up id, it was refused, and the 20 were lost): their word in English
                    # names the material being added in this message, so the line goes on it.
                    new_ref = pending_ref(await english(said), adding)
                if new_ref:
                    arguments = {**arguments, "material_id": new_ref}
            if name == ADD_TOOL and not arguments.get("default_unit_id"):
                from mesiri.domains.materials.unit_conversion import natural_stock_unit

                if natural := natural_stock_unit(str(arguments.get("name") or "")):  # WA-166: filled by the code below
                    arguments = {**arguments, "default_unit_id": natural}
            if tool.is_write:
                # [229]: a date nobody said is the message's date, filled by the code (company timezone); a date
                # question for "today" cost Ilan's 3-update voice note its whole card.
                arguments = {**arguments, **{
                    r: today.isoformat() for r in tool.required if arguments.get(r) in (None, "")
                    and (tool.spec.parameters["properties"].get(r) or {}).get("format") == "date"}}
            if (tool.is_write and name != CONVERSION_TOOL and "unit_id" in tool.body_fields
                    and arguments.get("unit_id") in (None, "") and arguments.get("material_id")):
                # WA-197: no unit said ("50 cement vannu"): the material's own unit, shown on the line; never a question.
                if stock := await stock_unit(client, str(arguments["material_id"]), [*waiting, *new]):
                    arguments = {**arguments, "unit_id": stock[0]}
                    filled_unit = f" · {stock[1]}"
            missing = [r for r in tool.required if arguments.get(r) in (None, "")]
            if missing:
                return ToolOutcome(content={"error": f"missing: {', '.join(missing)}"})
            found_now: set[str] = set()
            for p in [p for p in tool.uuid_path if tool.is_write and not _is_uuid(arguments[p])
                      and not str(arguments[p]).startswith(SITE_OF)]:  # [265] [277]: Save fills a site it makes
                # PRC-32 (7 Nov: "REQ-0001 cement athu 250 aakku" held request_id "REQ-0001" and the Save failed, 422;
                # told to look it up, the model gave up): the code finds the record by the number people see, from
                # the collection's own list route; only when it cannot is the model told which list tool to use.
                found_id, lister = await record_by_ref(client, self._tools, tool, p, str(arguments[p]))
                if found_id is None:
                    return ToolOutcome(content={"error": (
                        f"{p} must be the record's id, not \"{arguments[p]}\" (the number people see)"
                        + (f": call {lister} (status all) and use the id of {arguments[p]}" if lister else "")
                        + ". Then prepare this again.")})
                arguments = {**arguments, p: found_id}
                found_now.add(p)
            for p in [p for p in tool.uuid_path if tool.is_write and _is_uuid(arguments[p]) and p not in found_now]:
                # WA-261 (8 Nov: "the water tank leak is fixed" prepared resolve_issue with an id that was no issue, and
                # Save said "Issue not found"): an id in a write's path must be a record of that collection, checked
                # now from its own list route, so the model looks it up in this turn instead of the person at Save.
                known, lister = await record_exists(client, self._tools, tool, p, str(arguments[p]))
                if known is False:
                    return ToolOutcome(content={"error": (
                        f"{p} {arguments[p]} is not one of these records. Call {lister} (status all) and use the id "
                        "of the one they mean (one saved earlier in this chat is listed with its id). Then prepare "
                        "this again.")})
            pdf_note = ""
            if name in ROLLING_WEEK_TOOLS:
                unnamed = rolling_week(arguments, today)
                if (unnamed is not arguments and name in ("period_report", "portfolio_report") and actions
                        and SEND_REPORT in actions and SEND_REPORT not in acted):
                    # [303] (live, 15 Nov 15:42: "orachcha motham progress report" was answered with period_report as
                    # text, though the SOP says the PDF): a week nobody named is a report of the last 7 days, and the
                    # report is the PDF. The code sends it, whatever the model picked; the read still gives the
                    # model the figures for its one-line summary. A NAMED week ("how did last week go") stays a read.
                    acted.append(SEND_REPORT)
                    sent = await actions[SEND_REPORT][1](
                        {**unnamed, "scope": "portfolio" if name == "portfolio_report" else "project"})
                    pdf_note = (" The code already SENT the weekly report PDF of these dates to their WhatsApp: your "
                                "reply says so in one line (the dates), then at most 3 short lines of what matters "
                                "most. Never the whole report in words, never call send_report."
                                if str(sent.get("status", "")).startswith("sent") else "")
                arguments = unnamed  # [302]: a week nobody named is the last 7 days
            if name == "send_report_to" and arguments.get("recipient_user_ids"):
                # Live, 15 Nov 16:14 (Aprodac, "PDF ?"): recipient_user_ids ["self"] was held and Save failed. Only real
                # ids go; none left is the person asking (the API's own default).
                ids = [str(i) for i in arguments["recipient_user_ids"] if _is_uuid(str(i))]
                arguments = {k: v for k, v in arguments.items() if k != "recipient_user_ids"}
                if ids:
                    arguments["recipient_user_ids"] = ids
            path = tool.path
            for p in tool.path_params:
                path = path.replace("{" + p + "}", str(arguments[p]))
            params = {q: arguments[q] for q in tool.query_params if arguments.get(q) not in (None, "")}
            body = {f: arguments[f] for f in tool.body_fields if f in arguments}
            if tool.is_write:
                # [248]: Mesiri translates a free-text field left in another script itself, before any check reads it
                # (a new material "സിമന്റ്" is then "Cement", already in the list, never a second one).
                await translate_body(self._provider, tool.spec.parameters, body, correlation_id)
            body.update({k: (channel if v == TEXT_CHANNEL else v) for k, v in tool.fixed})
            for shop_field in ("vendor_text", "supplier"):
                # WA-201 (basic 5, no duplicates): "ravi trader" for the listed "Ravi Traders" is that vendor, not a
                # new one; PRC-04: a delivery's supplier the same way (the API links it to that vendor).
                if not (tool.is_write and str(body.get(shop_field) or "").strip()):
                    continue
                if (listed := await known_vendor(client, str(body[shop_field]))) and listed != body[shop_field]:
                    body[shop_field] = listed
            if tool.is_write and (sum_ := worked_out(own_words(text), body)) and not tries.get(f"{name}:sum"):
                # WA-200 (basic 4, never change their data): "2 drum primer" held as 40 litres (2 x 20), the model's
                # arithmetic. The quantity is the number they said, in their unit; the code converts. Once: a number
                # they did mean (a total they worked out themselves) goes through when it comes back the same.
                tries[f"{name}:sum"] = 1
                return ToolOutcome(content={"error": sum_})
            said_key = f"{name}:said:{body.get('material_id')}:{body.get('quantity')}:{body.get('unit_cost')}"
            if tool.is_write and (invented := made_up(their_words, body)) and not tries.get(said_key):
                # [248]: a quantity nobody said is never held (a rate read as "1 bag"). Once per line, like WA-200: the
                # same line sent again (they said it as a word) goes through.
                tries[said_key] = 1
                return ToolOutcome(content={"error": invented})
            if tool.is_write and (clash := number_clash(text, body, [e.body for e in new])):
                # [229]: "20 bag cement, aaru mason" became 20 masons: a number said once cannot count two things.
                return ToolOutcome(content={"error": clash})
            if tool.is_write and quantity_not_said(their_words, body, arguments, now=f"{last_said} {text}"):
                # WA-284 (live, 13 Nov: "steel um vannu" became "Steel · 1 nos", then a size question about "1 Numbers"):
                # a material said with no number. The model's own line has none; the code keeps the line and asks how
                # much, never a number made up. The answer is put in by the code, which prepares the line itself.
                return hold_line(name, arguments, GAP_QUANTITY, "quantity", [],
                                 word=str(arguments.get(MATERIAL_SAID) or ""))
            if photo_key and tool.is_write and PHOTO_FIELD in tool.hidden and PHOTO_FIELD not in body:
                body[PHOTO_FIELD] = photo_key
            if name == WORK_PHOTO_TOOL:
                if not site_photos:  # WA-317: only a photo of the site they sent, never a paper, never from words alone
                    return ToolOutcome(content={"error": (
                        "There is no photo of the site in this message (a bill, a sheet or another paper never goes on "
                        "work), so nothing was added. Say so in one line and ask them to send the site photo.")})
                body[PHOTOS_FIELD] = list(site_photos)
            if name == BILL_TOOL and not photo_key:
                # WEB-65: a bill is added only from a photo they sent; never from words alone.
                return ToolOutcome(content={"error": (
                    "There is no photo in this message, so no bill was added. Ask them in one line to send the "
                    "bill photo.")})
            if tool.is_write and "material_id" in tool.body_fields and body.get("material_id") and not new_ref:
                # [210]: the id must be the material they named (or a name the company taught it), never a near one.
                taught = [(e.path.split("/")[2], str(e.body.get("alias") or "")) for e in [*waiting, *new]
                          if e is not None and e.tool == ALIAS_TOOL]
                found: dict[str, Any] = {}
                picked = str(body.get("material_id") or "")
                problem, buttons = await settle_material(
                    client, body, str(arguments.get(MATERIAL_SAID) or ""), their_words, taught, english, found)
                # WA-277 round 2 ("30 hollow bricks used" picked as Solid Blocks): when the code puts the line on
                # another material than the model picked (a listed one, or a new one), the card line the model wrote
                # for its own pick is corrected too. A line never names one material and saves on another.
                moved_to = (str(found.get("new_name") or "") if problem else
                            await material_name(client, str(body.get("material_id") or ""))
                            if str(body.get("material_id") or "") != picked else "")
                if moved_to and (wrong := await material_name(client, picked)):
                    arguments = {**arguments, CONFIRM_ARG: line_on(str(arguments.get(CONFIRM_ARG) or ""), wrong, moved_to)}
                if problem and found.get("new_name"):
                    # [268] (6 Nov, Ilan: "20 TMT Steel bars vannu", twice, and nothing came of it): a material not in the
                    # list was the model's job in three calls (the line, add_material, the line again), and add_material
                    # asked it for a category: it gave up and nothing was prepared. The code prepares both now, in this
                    # call: the new material (its category found from its name, never asked) and the line on it.
                    if (outcome := await new_material_with_line(name, arguments, found)) is not None:
                        return outcome
                if problem and len(buttons) > 1:
                    # WA-280 ("metal": 20mm or 40mm, both listed): the line is kept and the code asks which one.
                    return hold_line(name, arguments, GAP_MATERIAL, MATERIAL_SAID, buttons,
                                     word=str(arguments.get(MATERIAL_SAID) or ""))
                if problem:
                    unit_ask[:] = buttons
                    return ToolOutcome(content={"error": problem})
            if tool.is_write and "unit_id" in tool.body_fields:
                problem = await settle_unit(client, body)
                if problem and (said_unit := await unit_in_line(client, str(arguments.get(CONFIRM_ARG) or ""))):
                    body["unit_id"] = said_unit  # the line names its unit ("50 bags cement"): the id was only miswritten
                    problem = ""
                if problem:
                    # WA-280: a unit nobody can tell from the words: the line is kept and the code asks the unit.
                    return hold_line(name, arguments, GAP_UNIT, "unit_id", await unit_buttons(client))
                unit_ask.clear()
                if body.get("material_id") and not new_ref:  # WA-165: a unit the material cannot be saved in
                    sized = {}
                    problem, unit_note = await settle_stock_unit(
                        client, body, [*waiting, *new], {**(sizes or {}), **sizes_said}, sender_name, sized)
                    if problem:
                        # WA-197: never a blocker: the line is held with its size asked beside it; "Don't know" or a
                        # Save with no answer holds it for the admin (WA-168), and it saves itself when they answer.
                        size_hint = problem
                        line_key = new_idempotency_key()
                        size_needed[:] = [n for n in size_needed if n["summary"] != str(arguments.get(CONFIRM_ARG) or "")]
                        size_needed.append({"material_id": body["material_id"], "from_unit_id": body["unit_id"],
                                            "path": path, "body": dict(body), "key": line_key,
                                            "summary": str(arguments.get(CONFIRM_ARG) or "").strip(),
                                            "material_said": str(arguments.get(MATERIAL_SAID) or ""), **sized})
                elif new_ref and not await adopt_line_unit(client, body, new_ref, waiting, new):
                    # WA-166: a line for a material waiting to be added, in a unit it will not be counted in
                    size_hint = await settle_new_line_unit(client, body, new_ref, [*waiting, *new])
            if tool.is_write and "from_unit_id" in tool.body_fields:
                problem = await settle_unit(client, body, "from_unit_id")
                if problem:
                    return hold_line(name, arguments, GAP_UNIT, "from_unit_id", await unit_buttons(client))
            if name == STANDARD_CATEGORIES_TOOL and not may_set_sizes:
                # PRC-02c: the company's category list is set up by an admin or a project manager (as on the dashboard).
                return ToolOutcome(content={"error": (
                    "Only an admin or a project manager sets up the company's categories. Nothing was prepared. Say so "
                    "in one line and that their admin can send 'set up categories'.")})
            if (name == ANSWER_SIZE_TOOL and (size := _decimal(body.get("one_unit_equals"))) is not None
                    and not said_number(their_words, size)):
                # [248]: an admin's size answer is their number, never one the model made up (it is for the company).
                return ToolOutcome(content={"error": (
                    f"{_amount(size)} is not a size they said. Nothing is prepared. Ask them for the size in one question.")})
            if name == ANSWER_SIZE_TOOL and (size := _decimal(body.get("one_unit_equals"))) is not None:
                # MK-02b (live, 7 Nov 22:24): the same "1 load = 60 cum" came as an admin's answer to a waiting size
                # request, a second way in that skipped size_check. Both ways now get the same check before holding.
                if (request := await size_request(client, str(arguments.get("request_id") or ""))) is not None:
                    check = await size_check(client, str(request.get("material_id") or ""),
                                             str(request.get("from_unit_id") or ""), size, their_words,
                                             str(body.get("size_unit_id") or ""))
                    if check.get("error"):
                        return ToolOutcome(content={"error": check["error"]})
            if name == CONVERSION_TOOL:
                material_id = str(arguments.get("material_id") or "")
                size = _decimal(body.get("one_unit_equals"))
                sized_line = code_lines.get((material_id, str(body.get("from_unit_id") or "")))
                check = {"line": sized_line} if sized_line else await size_check(
                    client, material_id, str(body.get("from_unit_id") or ""), size, their_words,
                    str(body.get("size_unit_id") or ""))
                if check.get("error"):
                    return ToolOutcome(content={"error": check["error"]})
                if (in_stock := _decimal(check.get("in_stock"))) is not None and in_stock >= 1:
                    # WA-288: kept in the stock unit, so the waiting line ("= 2000 kg") and the admin's request read
                    # it right. Under one stock unit the three decimals would lose too much: left as said.
                    size = body["one_unit_equals"] = float(in_stock)
                    body.pop("size_unit_id", None)
                if not may_set_sizes and is_uuid(material_id) and size is not None:
                    # WA-166: only an admin or a project manager sets a size for the company (a Save of it was refused
                    # for everyone else, so their line was refused again). Their size converts their own lines.
                    sizes_said[size_key(material_id, body.get("from_unit_id"))] = float(
                        _decimal(check.get("in_stock")) or size)  # MK-02c: in the stock unit
                    try:  # WA-168: and proposed to the company: the admin confirms it with one tap
                        await client.call("POST", "/materials/size-requests", json={
                            "material_id": material_id, "from_unit_id": body.get("from_unit_id"),
                            "one_unit_equals": float(size)})
                    except Exception:  # noqa: BLE001 -- their own lines are converted either way
                        pass
                    if await resized(material_id, str(body.get("from_unit_id") or "")):
                        return ToolOutcome(content={"status": (
                            "Noted for this person's own lines; the waiting line is converted with it. Do not prepare "
                            "it again. Do not talk about company settings.")})
                    return ToolOutcome(content={"status": (
                        "Noted for this person's own lines (only an admin or a project manager can set a size for the "
                        "whole company). Now prepare the line exactly as they said it: the code converts it with this "
                        "size. Do not talk about company settings.")})
                if check.get("line"):
                    arguments = {**arguments, CONFIRM_ARG: check["line"]}  # drawn by the code, never the model's
            if name == ADD_TOOL:
                if pending_ref(body.get("name"), [str(e.body.get("name") or "") for e in [*waiting, *new]
                                                  if e is not None and e.tool == ADD_TOOL]):
                    # [268]: the code prepared it already (with the line that named it): never a second one on the card.
                    return ToolOutcome(content={"status": (
                        f"{body.get('name')} is already on the card to be added; nothing more to prepare for it. Its "
                        f"lines name it material_id \"{NEW}{body.get('name')}\".")})
                listed = ("" if alias_key(str(body.get("name") or "")) in separate  # [285]: they told it apart
                          else await already_listed(client, str(body.get("name") or "")))
                if listed and " or " in listed:
                    # [254]: "Metal" is the listed aggregate of either size: one question, never a new material.
                    unit_ask[:] = [n.split(" (material_id")[0] for n in listed.split(" or ")][:3]
                    return ToolOutcome(content={"error": (
                        f"{body.get('name')!r} is what sites call {listed}, already in the company's list. Nothing was "
                        "prepared. Do not add it: ask ONE question with `ask`, in their language, which one it is; "
                        "then prepare the line on that material_id.")})
                if listed:
                    # [243]: a material the company has is never added again; the line goes on the listed one.
                    return ToolOutcome(content={"error": (
                        f"{listed} is already in the company's list. Nothing was prepared. Do not add it: prepare the "
                        "line itself on that material_id.")})
                problem, counted = await settle_new_material_unit(client, body)
                if problem:
                    unit_ask[:] = await unit_buttons(client)
                    return ToolOutcome(content={"error": problem})
                if counted:
                    unit_note = f" · counted in {counted}"
                label, problem = await settle_category(client, body, ask=not tries.get(f"{name}:category"))
                if problem:  # PRC-02: the model's category is not theirs: their own list, once
                    tries[f"{name}:category"] = 1
                    return ToolOutcome(content={"error": problem})
                if label:  # shown on the Save card
                    unit_note += f"{CATEGORY_NOTE}{label}"
            if name == UPDATE_MATERIAL_TOOL and str(body.get("category") or "").strip():
                # PRC-02: "put it in Plumbing" moves the material to one of their categories (in words, never an id).
                label, problem = await settle_category(client, body, ask=not tries.get(f"{name}:category"))
                if problem:
                    tries[f"{name}:category"] = 1
                    return ToolOutcome(content={"error": problem})
                if label:
                    unit_note += f"{CATEGORY_NOTE}{label}"
            if name == PERSON_TOOL:
                # WEB-71: role words as said ("supervisor", "engineer") are classic's own role words.
                from workflows.role_words import normalize_role

                if str(client.role or "").upper() not in ("ADMIN", "PROJECT_MANAGER"):
                    return ToolOutcome(content={"error": "refused: Only an admin or this project's manager can add "
                                                         "people to it. Tell them plainly; do not prepare it."})
                body["role"] = normalize_role(body.get("role"))
            if name == MEMBER_TOOL:
                problem, buttons = await settle_member(client, path, body)
                if problem and len(buttons) > 1:
                    # WA-280: two people could be meant: kept, and the code asks which one.
                    return hold_line(name, arguments, GAP_PERSON, "userId", buttons, word=str(arguments.get("userId") or ""))
                if problem:
                    unit_ask[:] = buttons
                    return ToolOutcome(content={"error": problem})
                unit_ask.clear()
            if name == PROJECT_TOOL and (twins := same_name(body.get("name"), places)):
                # [219]: a project they already have is said by the code, in their language; never "I made a mistake",
                # never an offer to make a second one with the same name.
                exists[:] = [_project_exists(twins, language)]
                if len(twins) > 1:
                    # [221] (3 Nov: "3 of them: please tidy them up on the dashboard"): tidied here. The copies are listed
                    # with their sites and records; empty copies are held for archiving (Save), never deleted.
                    line, archive = await tidy_twins(client, str(body.get("name") or ""), places, language)
                    exists[:] = [line]
                    new.extend(archive)
                    numbered = "; ".join(f"{i}. project_id {pid}" for i, pid in enumerate(
                        twin_ids(str(body.get("name") or ""), places), 1))
                    return ToolOutcome(content={"status": (
                        f"{twins[0]} already exists {len(twins)} times; nothing new was prepared. The code lists them "
                        f"for the person ({numbered}) and holds archiving the empty copies, if any. Say nothing about "
                        "it. If they later say which number to keep, prepare update_project status \"archived\" for "
                        "the OTHER numbers (never delete).")})
                return ToolOutcome(content={"status": (
                    f"{twins[0]} already exists; nothing was prepared. The code tells the person; say nothing about "
                    "it and do not offer to create another one with the same name.")})
            if name in SEND_LINE_TOOLS and (gone := await report_gone_today(client, path, tz)):
                # WA-278 part 2 (Aprodac, 12 Nov 02:17 and 08:56: "send the DPR" after it had gone got "send it
                # again?", a Send button, and then the API's refusal in English): today the API sends a day's report
                # again only when something was saved after it (WA-279; Ilan, 12 Nov: "no need such rule of dpr only
                # once"). The code asks the API first, never offers what it will refuse, and says what is true itself.
                report_gone.append(gone)
                return ToolOutcome(content={"status": "already sent today: not prepared", "note": (
                    "Today's report has already gone out and nothing new was saved after it. The CODE tells the person so, "
                    "with the link. Say nothing about the report in your reply, and never offer to send it again.")})
            if tool.is_write:
                fp = create_fingerprint(name, tool.method, path, body)
                same = next((r for r in reversed(recent_saves or []) if fp and r.get("fp") == fp), None)
                # A report send is not asked "again?" from the chat's memory: the API says whether today's has gone.
                if same and fp not in (repeat_ok or []) and fp not in repeat_asked and name not in SEND_LINE_TOOLS:
                    repeat_asked.append(fp)
                    when = dt.datetime.fromtimestamp(float(same.get("at") or 0), tz).strftime("%H:%M")
                    return ToolOutcome(content={"error": (
                        f"Already saved at {when}: {same.get('summary') or 'the same thing'}. Ask the person whether they "
                        "want another one; nothing was prepared. If they say yes, prepare it again (it then goes through).")})
                if (gone_line := cancelled_again(text, name, body, cancelled)) is not None:
                    # WA-294: decided by the code, the model only told (the state block names it; live, 14 Nov, the
                    # model prepared it again from the messages it still saw).
                    return ToolOutcome(content={"status": "not prepared: cancelled earlier", "note": (
                        f"The person cancelled this earlier today ({gone_line.get('summary') or 'the same line'}) and this "
                        "message does not say it again. Nothing was prepared. Do not prepare it again and do not mention "
                        "it; do only what this message says.")})
                # [233]: what the code can derive is filled before the line is held (a work update with no narrative
                # takes the entry's own words), and a body the API would refuse for a missing field is not held.
                body = fill_body(name, body, str(arguments.get(CONFIRM_ARG) or ""), _place_names(places))
                body = names_for_ids(tool.spec.parameters, body)  # a name held in an id field (WA-316)
                body = await register_ids(client, body, text)  # a named person is the register's (WA-316)
                if gaps := missing_in_body(tool.spec.parameters, body):
                    return ToolOutcome(content={"error": f"missing: {', '.join(gaps)}. Nothing was prepared. Ask the "
                                                         "person for it in this reply (one question)."})
                if (foreign := not_english(tool.spec.parameters, body)) and (tries.get(name, 0) < 1 or name == ADD_TOOL):
                    # A material's own name is never added in another script (it would be the company's list entry).
                    # [243]: everything Mesiri saves is English; the card line and the reply stay in theirs.
                    # [248]: Mesiri translates the fields itself first; only what it could not is sent back to the
                    # model, once. After that the line is held as it is: translating is never the person's job.
                    tries[name] = tries.get(name, 0) + 1
                    return ToolOutcome(content={"error": (
                        f"write body fields in English; keep the reply in {reply_in}. Not English: {', '.join(foreign)}. "
                        "Nothing was prepared: call it again now with those fields translated to English yourself "
                        "(names of people and places as they are, in English letters); confirm_line stays in their "
                        "language. Never ask the person to say anything in English.")})
                if (language in LATIN_LANGUAGES and SCRIPT.search(str(arguments.get(CONFIRM_ARG) or ""))
                        and tries.get(f"{name}:line", 0) < 1):
                    # [252] (5 Nov, Adarsh): card lines written in Malayalam script were turned into Latin letter by
                    # letter ("simantu sairril labhichchu"). The line is written in Manglish by the model, once.
                    tries[f"{name}:line"] = tries.get(f"{name}:line", 0) + 1
                    return ToolOutcome(content={"error": (
                        f"confirm_line must be in {reply_in}: Latin letters only, with material, work and site words in "
                        "English (\"30 bags cement, Green Villa\"). Nothing was prepared: call it again now with "
                        "confirm_line rewritten that way.")})
                if name in PROJECT_LINE_TOOLS:
                    # [308] (15 Nov, an owner: "try to understand this BOQ ... work on this project" with a BOQ photo became
                    # a project change with the client "Commercial Supermarket Client", a name nobody said or wrote,
                    # saved over the project on one tap): a name the person did not say, and the photo or document does
                    # not show, is never put on a project. The code drops it; what is left is what the card shows.
                    current = await project_now(client, path) if name == "update_project" else {}
                    body, dropped = without_unsaid_names(body, their_words, current)
                    if name == "update_project" and not project_changes(body, current):
                        return ToolOutcome(content={"status": "not prepared: nothing to change", "note": (
                            "Nothing they said changes this project" + (
                                f" ({', '.join(dropped)} not in their words or what they sent, so never used)"
                                if dropped else "") + ". Nothing was prepared. A file or photo sent to be read or "
                            "understood is not a change to the project: say in a few lines what it holds. Change a "
                            "project only with the name, client or place they give.")})
                if name == "update_project" and body.get("description"):
                    body = await kept_description(client, path, body)
                said_line = str(arguments.get(CONFIRM_ARG) or "").strip()
                account_note = ""
                if name == EXPENSE_TOOL and not body.get("account_id"):
                    # WEB-68: which account paid it, decided by the code (expense_account.py).
                    choices = await paying_accounts(client, getattr(client, "user_id", None), body.get("project_id"))
                    if len(choices) == 1:
                        body = {**body, "account_id": choices[0]["id"]}
                        said_line = f"{said_line} · {choices[0]['name']}".strip(" ·")
                    elif len(choices) > 1 and not asked.get("question"):
                        question = account_question(language, choices)
                        asked["question"] = question
                        asked["options"] = [c["name"][:20] for c in choices[:BUTTONS]]
                        account_asked.append(question)
                        account_note = (" The code asks which account paid it (buttons under your reply): "
                                        + "; ".join(f"{c['name']} = account_id {c['id']}" for c in choices)
                                        + ". Put that question in your reply. When they answer, change_ready_entry "
                                          "this entry: field account_id, the id of the account they named.")
                if name in PROJECT_LINE_TOOLS:
                    # [257]: a project line the model wrote named a contract value and payment terms the body never
                    # carried; the card line is drawn from the fields that will be saved.
                    said_line = project_line(name, body, places, path) or said_line
                if name in SEND_LINE_TOOLS and (unsaved := updates_not_saved(
                        held_lines, [e for e in [*waiting, *new] if e is not None], self._tools)):
                    # WA-278 (the same chat, 02:13: the report was offered beside updates not yet saved, Send was
                    # tapped, and the day's report went to everyone with nothing in it): a report never goes while
                    # updates wait. They are saved first; the report is asked for after.
                    return ToolOutcome(content={"status": "not prepared: updates first", "note": (
                        f"{unsaved} update(s) from this chat are not saved yet, so the report would go out without "
                        "them. The report is NOT prepared. In your reply say in one short line, in their language, "
                        "that the report goes after these are saved: Save first, then ask for the report.")})
                if name in SEND_LINE_TOOLS:
                    # [264] (5 Nov, Adarsh: "Send todays report" -> "OK." and a card line "Today's DPR report"): the
                    # line of a report send is drawn by the code and names the project it goes out for.
                    said_line = send_line(path, places, language) or said_line
                if any(e.tool == name and e.path == path and e.body == body for e in code_prepared):
                    # WA-278: the code prepared this very line from the site just answered; the model's copy is not added.
                    return ToolOutcome(content={"status": "already prepared by the code in this turn, NOT saved",
                                                "note": "It is on the card. Do not prepare it again."})
                if name in ONE_PER_NAME and (twin := same_named(new, name, body)) is not None:
                    # WA-277 round 5 (real model, "add the project Hospital, 100 bags cement unloaded there"): the
                    # project was prepared twice in one turn, two "New project Hospital" lines on the card. A thing
                    # made by name is prepared once a turn; the second call is answered, not added.
                    return ToolOutcome(content={"status": "already prepared in this turn, NOT saved", "note": (
                        f"{twin.summary!r} is already on the card from this turn: one is enough, do not prepare it "
                        "again. Go on with the rest of my message.")})
                entry = PendingWrite(
                    tool=name, method=tool.method, path=path, params=params, body=body,
                    summary=said_line + filled_unit + unit_note + site_note,
                    idempotency_key=line_key or new_idempotency_key(),
                )
                new.append(entry)
                note = "It saves when the person confirms. Do not say it is saved."
                if name == CONVERSION_TOOL and await resized(str(arguments.get("material_id") or ""),
                                                             str(body.get("from_unit_id") or "")):
                    note += " The waiting line now converts with this size: do not prepare it again."
                if name == CONVERSION_TOOL and (old := await saved_with_old_size(
                        client, str(arguments.get("material_id") or ""), str(body.get("from_unit_id") or ""))):
                    note += old
                if name == ADD_TOOL and body.get("name"):
                    note += (f" Lines for it (what came, a unit size) name it material_id \"{NEW}{body['name']}\": "
                             "prepare them now, in this turn; they save after it.")
                if name == PROJECT_TOOL and body.get("name"):
                    # [277] (live, 10 Nov: the SOP line alone left the model asking "which site?" for the cement): said
                    # where the model reads it, as for a new material above.
                    note += (f" An update my message gives for this project (what came or was used, labour, work, "
                             f"an issue: \"there\", \"athil\", \"avide\") is prepared now, in this turn, with any "
                             f"site_id you have: the code puts it on {body['name']} and Save creates the project "
                             "first. Never ask which site for it.")
                return ToolOutcome(content={"status": "ready, NOT saved", "note": note + size_hint + account_note})
            response = await client.call(tool.method, path, params=params)
            if response.status == 422 and (fixed_params := meant_params(params, response.body)) is not None:
                # [282] (live, 7 Nov 19:20): the API said which value was meant ("open" -> "OPEN") and the model gave
                # up instead of asking again. The code knows the answer, so the code asks again, once.
                response = await client.call(tool.method, path, params=fixed_params)
            if response.status >= 500:
                # [282]: the person never reads a crash; the code words what the model is told.
                logging.getLogger("agent_api").warning("agent_api.read_unavailable tool=%s status=%s", name, response.status)
                return ToolOutcome(content={"status": "unavailable", "note": UNAVAILABLE_NOTE})
            content = json.dumps(response.body, default=str, ensure_ascii=False)
            if len(content) > READ_LIMIT:
                content = content[:READ_LIMIT] + " ...(cut)"
            if pdf_note:
                return ToolOutcome(content={"status": response.status, "note": pdf_note.strip(), "result": content})
            return ToolOutcome(content={"status": response.status, "result": content})

        fixed_specs = [_ASK_TOOL, _EXPLAIN_TOOL, *feedback_specs(), web_link_spec()] + (
            list(_READY_TOOLS) if waiting else [])

        def api_specs() -> list[ToolSpec]:
            """The API tools this call carries: all of them, or (tools on demand) the core, the opened areas'
            tools and ``open_tools`` for the areas still closed."""
            if not on_demand:
                return [t.spec for t in self._tools.values()]
            door = tool_areas.open_spec(self._tools, opened)
            return [self._tools[n].spec for n in tool_areas.offered(self._tools, opened)] + ([door] if door else [])

        carried = [api_specs()]  # the API tools now in ``specs`` (replaced when an area opens)
        specs = carried[0] + fixed_specs
        if open_sizes and taken_need is None:
            specs.append(_SIZE_NOT_KNOWN_TOOL)  # WA-268: only while a size question is open and unanswered
        specs += [spec for spec, _ in (actions or {}).values()]
        if saved_list:
            specs.append(_CORRECT_SAVED_SPEC)
        system = self.system_prompt(sender_name=sender_name, today=today, ready=list(ready or []), facts=facts,
                                    open_areas=set(opened) if on_demand else None)
        if saved_list:
            listed = "\n".join(f"{i}. {without_ids(r.get('summary') or '')}" for i, r in enumerate(saved_list, 1))
            system += ("\n\nSaved earlier in this chat (already saved; a correction of one is correct_saved_entry with its "
                       f"number and only what changes, never a new entry and never 'send the whole line again'):\n{listed}")
        system += saved_records_note(recent_saves)  # WA-261
        if language in LANGUAGE_LINES and language_chosen:
            # WA-169: the language they chose (users.reply_language) wins over the language of this message.
            system += (f"\n\nThis person chose to always get replies in {LANGUAGE_LINES[language]}. Reply in exactly "
                       "that, whatever language this message is in.")
        elif language in LANGUAGE_LINES:
            # Decided by the code from their words (the model mixed scripts on 1 Nov).
            system += f"\n\nThis message is in {LANGUAGE_LINES[language]}. Reply in exactly that."
        if dropped:
            # [219]: decided by the code; the question only lived in the history, so the model took any message as its answer.
            system += (f"\n\nThis message is NOT an answer to your last question (\"{dropped}\"): that question is dropped. "
                       "It is a new, separate request: do exactly what it asks. Do not ask that question again unless "
                       "this new request needs it. This note is for you only: never repeat or mention it.")
        if open_sizes and taken_need is None:
            asked_sizes = "; ".join(size_question(n, "english") for n in open_sizes[:3])
            system += (f"\n\nA size you asked is still open ({asked_sizes}). If this message says they do not know it, "
                       f"in any words, call `{SIZE_NOT_KNOWN}` and nothing else. This note is for you only.")
            system += f" {size_refused}" if size_refused else ""
        messages =[*(history or []), ChatMessage(role="user", text=text)]
        extra = {"capability": self._capability} if self._capability and _takes(self._provider, "capability") else {}

        def nothing_done() -> bool:
            return (not new and not saved and not asked and not acted and not changed and not exists
                    and len(waiting) == len(ready or []))

        refused: dict[str, list[str]] = {}  # step C: per line, the kinds of refusal it got in this turn

        async def checked(name: str, arguments: dict) -> ToolOutcome:
            """WA-277 step C: what the model gets back from a call. A line is refused for one reason at a time, and
            the instruction that comes with it is one the same checks accept; when the same line is refused again
            for the same reason, or a third time for any, the code stops the round trip (each one is a whole model
            call, and in production they ended with nothing held and a reply that said so in system words): it is
            told to stop and to ask the person the one thing that is missing."""
            outcome = await handler(name, arguments)
            content = outcome.content if isinstance(outcome.content, dict) else {}
            error = str(content.get("error") or "")
            if not error:
                return outcome
            seen = refused.setdefault(refusal_line(name, arguments), [])
            seen.append(refusal_kind(error))
            if seen.count(seen[-1]) < 2 and len(seen) < REFUSALS_PER_LINE:
                return outcome
            return ToolOutcome(content={"error": (
                f"{_short(error, 500)} -- This line has now been refused {len(seen)} times in this turn. STOP: do not "
                f"call {name} for it again in this turn. Keep everything already prepared. In your reply ask the "
                "person ONE short question for what is missing (in their language, in plain words, nothing about "
                "tools, fields or the system), or say plainly that this one line is not prepared. Never say it is "
                "ready.")})

        async def ask_model(msgs: list[ChatMessage]) -> Any:
            result = await self._provider.run_tools(
                system, msgs, specs, checked, max_steps=self._max_steps, timeout_seconds=self._timeout,
                correlation_id=correlation_id, **extra)
            opens = 0
            while just_opened and opens < tool_areas.OPENS_PER_TURN:
                # WA-277 step E: the model opened an area. The run stopped on that call; it goes on now with the
                # area's tools in the list. What it prepared before the stop is held and named, so it is not
                # prepared twice.
                opens += 1
                area = just_opened[-1]
                just_opened.clear()
                rest = specs[len(carried[0]):]
                carried[0] = api_specs()
                specs[:] = carried[0] + rest
                note = tool_areas.opened_note(area, self._tools, [e.summary for e in new], self._sop)
                more = await self._provider.run_tools(
                    system + note, msgs, specs, checked, max_steps=self._max_steps, timeout_seconds=self._timeout,
                    correlation_id=correlation_id, **extra)
                result = more.model_copy(update={"calls": [*result.calls, *more.calls],
                                                 "steps": result.steps + more.steps})
            just_opened.clear()
            # Opening an area reads and records nothing: the checks below ("no tool was called", "nothing was looked
            # at") must not count it. It is kept for the trace.
            doors = [c for c in result.calls if c.name == tool_areas.OPEN]
            if doors:
                opened_calls.extend({"tool": c.name, "arguments": c.arguments,
                                     "result": c.outcome.content if c.outcome else None} for c in doors)
                result = result.model_copy(update={"calls": [c for c in result.calls if c.name != tool_areas.OPEN]})
            return result

        if taken_need is not None:
            count = size_answer(text, taken_need)
            assert count is not None
            stock_bigger = bool(taken_need.get("stock_bigger"))
            # "1 load = 200 nos": when the stock unit is the load, the size stored is how many LOADS one no is (1/200).
            stored = (Decimal(1) / count).quantize(Decimal("0.0000001")) if stock_bigger else count
            line = f"📏 1 {taken_need['big']} {taken_need['material']} = {_amount(count)} {taken_need['small']}"
            if taken_size is not None:
                stored, line = taken_size
            code_lines[(str(taken_need["material_id"]), str(taken_need["from_unit_id"]))] = line
            outcome = await handler(CONVERSION_TOOL, {
                "material_id": taken_need["material_id"], "from_unit_id": taken_need["from_unit_id"],
                "one_unit_equals": float(stored), CONFIRM_ARG: line})
            if "error" not in (outcome.content if isinstance(outcome.content, dict) else {}):
                acted.append("size")
                system += (f"\n\nThe CODE already took the size from this message ({line}) and the waiting line converts with "
                           "it. Do not prepare `set_unit_conversion`, do not ask the size again, do not repeat the line. "
                           "Do what the rest of the message asks. The card is saved only by their Save tap.")
        again_asked = False  # WA-198: one corrective retry per turn at most (reply time)
        # WA-278 / WA-280: the lines held for one answer, when this message gives it (a tap is the option's own words):
        # the code puts the answer in and prepares them now, each with the call the model made when the person said
        # it. The model is not asked again. Only the question that was asked (the first hold's) is answered here.
        code_records: list[ToolCallRecord] = []
        held_before = [h for h in (holds or []) if isinstance(h, dict) and h.get("tool")]
        asked_hold = held_before[0] if held_before else None
        answer = answer_to_hold(text, asked_hold, places) if asked_hold is not None else None
        replay_failed = False
        for hold in held_before:
            if answer is None or not same_question(hold, asked_hold):
                # Not the answer (another request, or "Other"): nothing is dropped; it is asked again with this reply.
                if hold not in held_lines:
                    held_lines.append(hold)
                continue
            call = filled_call(hold, answer, waiting)
            if call is None:  # a correction whose waiting line is gone (saved or cancelled): nothing left to change
                continue
            tool_name, arguments_ = call
            before = len(new)
            outcome = await handler(tool_name, arguments_)
            code_records.append(ToolCallRecord(name=tool_name, arguments=arguments_, outcome=outcome))
            code_prepared.extend(new[before:])
            content = outcome.content if isinstance(outcome.content, dict) else {}
            replay_failed = replay_failed or bool(content.get("error"))
        if code_prepared:
            lines = "; ".join(e.summary for e in code_prepared)
            system += (f"\n\nThe CODE already prepared these from my earlier message, with the answer I just gave: "
                       f"{lines}. They are on the card, not saved. Do not prepare them again and do not ask about them. "
                       "If this message says nothing else, reply with one short line. This note is for you only.")
        if any(c.name == CHANGE_READY for c in code_records) and not replay_failed:
            system += ("\n\nThe CODE already made the change I asked for earlier with this answer; it is on the card. "
                       "Do not change it again. This note is for you only.")
        only_the_answer = (bool(code_records) and not replay_failed
                           and is_only_the_answer(text, asked_hold, answer, places))
        try:
            # A bare answer (the tap) needs no model: the code did all of it, and the card speaks.
            result = (ToolRunResult(text="", calls=[], steps=0, stop_reason="done_by_tools", model="code")
                      if only_the_answer else await ask_model(messages))
            if code_records:
                result = result.model_copy(update={"calls": [*code_records, *result.calls]})
        except Exception as exc:
            # A model error before anything was prepared or saved: one more try (compare run of
            # 1 Nov: one expense message failed on the first call). After an effect, never again;
            # nor when the AI budget is used up (WA-143): the same refusal would come back.
            if not nothing_done() or is_budget_error(exc):
                raise
            result = await ask_model(messages)
        # WA-256 (Ilan, 8 Nov, six times in one chat): "... ready aanu" with no tool called and no list waiting.
        # WA-286 (live, 13 Nov, twice): the same class: a message sent again got an earlier reply copied (a card's lines,
        # then a size question) with nothing done. One check, one clean retry (fix 1: it cannot see the earlier replies).
        earlier_replies = [m.text or "" for m in history or [] if m.role == "model"]
        card_copy = writes_card(result.text)
        repeated = repeats_earlier_reply(result.text, earlier_replies)
        if not result.calls and nothing_done() and (
                SAVE_WORD in (result.text or "").casefold() or (claims_ready(result.text) and not ready)
                or card_copy or repeated):
            # 2 Nov (Ilan, 23:10, three times): "ready, tap Save" with no tool called, so nothing was prepared.
            # The code checks: one more try, told plainly that nothing is in the list.
            note = ("(You wrote card lines yourself and called no tool, so nothing is prepared and no card was sent. "
                    "Only the code draws the card. Prepare each update in my message now with the tools, even when "
                    "the same update was sent before (the code tells me when it was already saved).)" if card_copy else
                    "(You repeated an earlier reply of this chat and called no tool, so nothing was done for this "
                    "message. Do what it asks now with the tools, even when the same was sent before; answer a "
                    "question from a lookup.)" if repeated else
                    "(You called no tool, so nothing is in the list: nothing can be saved. Do what my "
                    "message asks now with the tools, or say plainly what you need.)")
            again = await ask_model([*without_earlier_replies(messages), ChatMessage(role="model", text=result.text or ""),
                                     check_note(text=note)])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True
        if claims_team(result.text) and not told(result.calls):
            # WA-155 (3 Nov): nothing checked that "I've told the team" was true. One more try, told plainly; if it
            # still says so without calling, the code passes it on itself, so what the person was told is true.
            again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text="(You said the team was told, but you did not call tell_the_team, so nobody was told. "
                                  "If I asked for something you can't do, or complained, call tell_the_team now; "
                                  "otherwise answer without saying the team was told.)")])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True
            if claims_team(result.text) and not told(result.calls):
                code_told.append({"tool": TELL_THE_TEAM, "by": "code", "arguments": {
                    "kind": "missing_feature", "about": f"Mesiri told them the team was told; passed on by the code: {text[:300]}"},
                    "result": {"status": "passed on by the code (WA-155)"}})
        fixed: list[str] = []  # WA-193
        if not result.calls and nothing_done() and claims_saved(result.text):
            # "Saved" with no tool called: nothing happened. One more try. Answering about an earlier record takes a
            # look-up here, which is how the check below tells that apart from a false "saved".
            again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text="(You called no tool, so nothing was saved in this turn. Do what my message asks now "
                                  "with the tools. If you were telling me about an earlier record, look it up with a "
                                  "tool and answer from that.)")])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True
        if not result.calls and not again_asked and claims_cannot(result.text) and not told(result.calls):
            # WA-199 (basic 10, never a dead end): "I can't" from memory, with no tool looked at (the same refusal went
            # out four times on 3 Nov, WA-196). One more try: the tools first; if none does it, the team builds it.
            again = await ask_model([*without_earlier_replies(messages), ChatMessage(role="model", text=result.text or ""), check_note(text="(You said it can't be done, but you looked at no tool. Check your tools first: if one "
                                  "does what I asked, do it now" + hint_reads(read_tools_for(f"{text} {result.text}", self._tools))
                                  + (" (open_tools holds more tools, by area: open the one my message is about)"
                                     if on_demand and tool_areas.closed_areas(self._tools, opened) else "")
                                  + ". If none does, call tell_the_team (missing_feature) and "
                                  "tell me the way for now, or what you can do instead. Never just say no.)")])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True
            if claims_cannot(result.text) and not told(result.calls):
                # Still "can't", still not passed on: the code passes it on, so what they asked gets built.
                code_told.append({"tool": TELL_THE_TEAM, "by": "code", "arguments": {
                    "kind": "missing_feature", "about": f"Mesiri said it cannot do this; passed on by the code: {text[:300]}"},
                    "result": {"status": "passed on by the code (WA-199)"}})
        looked = lambda calls: any(getattr(self._tools.get(c.name), "is_write", True) is False for c in calls)  # noqa: E731
        # WA-283 (live, 13 Nov, Test Builders): "How many workers at Main Block today, and how much cement came?" was
        # answered "10 workers, 45 bags" with nothing looked up; the records said 12 and 95. Both figures were in the
        # chat's own lists (this afternoon's saves), so they passed as backed. A turn that only answers (nothing
        # prepared, changed or saved) is about the records: its figures are backed only by a lookup or by what the
        # person said (SOP line 14: a question gets answered from the tools).
        answers_only = nothing_done() and not result.calls
        backing = "" if answers_only else " ".join([
            facts, *(e.summary for e in [*(ready or []), *waiting, *new] if e is not None),
            *(json.dumps([c.arguments, c.outcome.content if c.outcome else None], default=str)
              for c in result.calls)])
        if not looked(result.calls) and not again_asked and (unbacked := unbacked_figures(result.text, text, backing)):
            # [260] (basic 2/3, honest answers): figures about what is recorded with nothing looked up. The conversation
            # holds lines that were cancelled or never saved, so a figure must come from a tool or today's records.
            # [285] (live, 11 Nov, New India): a turn that only changed a card line ("make it TMT steel") also wrote
            # "last week: 42 man-days, concrete and masonry", read from nowhere. Any turn with nothing READ is checked;
            # a figure on the card or in a tool's own result is backed.
            again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text=f"(You gave figures ({', '.join(unbacked[:3])}) without looking anything up. What is "
                                  "recorded comes only from a tool or today's records above; the conversation can hold "
                                  "lines that were cancelled or never saved. Look it up now"
                                  + hint_reads(read_tools_for(f"{text} {result.text}", self._tools))
                                  + " and answer from what it returns; if nothing is recorded, say so plainly. Figures that "
                                  "are not about their records (an example message, general construction knowledge) "
                                  "stay: then give the same answer.)")])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True
        if told(result.calls) and not looked(result.calls) and not again_asked:
            # [247] (Ilan, 5 Nov): "how far is the project / what can Mesiri do" went to the team as a missing feature
            # while work_progress, list_issues and day_summary were there. The topic is the model's own (what it told
            # the team); a read tool that shares it makes the turn run once more, told which. If that reads, the
            # team is not told (nothing is missing); if it does not, the team stays told.
            asked_about = " ".join(f"{c.arguments.get('about', '')} {c.arguments.get('why', '')}" for c in result.calls
                                   if c.name == TELL_THE_TEAM)
            reads = read_tools_for(f"{asked_about} {result.text}", self._tools)
            if reads:
                again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text="(You passed this to the team, but you read nothing" + hint_reads(reads) + ". "
                                      "If one of them answers my message, use it now and answer from what it returns; "
                                      "if nothing is recorded, say so and give an example message to send. Do not call "
                                      "tell_the_team for something these tools answer.)")])
                again_asked = True
                if looked(again.calls):
                    result = again.model_copy(update={"calls": [c for c in result.calls if c.name != TELL_THE_TEAM] + again.calls})
                else:  # nothing read: the team stays told once, not twice
                    result = again.model_copy(update={"calls": [*result.calls, *[c for c in again.calls if c.name != TELL_THE_TEAM]]})
        if dropped_with_figure and not (new or changed or saved or asked or held_lines or site_ask):
            # WA-293 (live, 13 Nov: "athu 25 aakku", make that 25, removed the 20 bags of cement and nothing took its
            # place). A number the entry does not have reads as a correction: the entry is put back and the model
            # asked once more. A real cancel it repeats goes through.
            for n, entry in dropped_with_figure["entries"].items():
                waiting[n - 1] = entry
            again = await ask_model([*messages, check_note(text=(
                f"(You removed entry {', '.join(str(n) for n in dropped_with_figure['entries'])}, but my message says "
                f"{dropped_with_figure['figure']}, which is not on it, so it reads as a correction. The entry is back "
                "in the list. Correct it with change_ready_entry, only what changes; call drop_ready_entries again "
                "only if my message clearly asks to cancel it.)"))])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True

        def lost_now() -> list[str]:
            return left_over(own_words(text), " ".join([
                kept_texts(result.calls, [e for e in waiting if e is not None] + new, asked, result.text),
                *_place_names(places)])) if (new or changed) else []  # "Tower 2" is a name

        async def materials_lost_now() -> list[str]:
            """WA-292: the company's materials this message names that nothing prepared, asked or answered has."""
            if not any(e.body.get("material_id") and e not in code_prepared for e in new):
                return []  # a line the CODE prepared (an answer to its question) is not the model reading an update
            held_now = [e for e in waiting if e is not None] + new
            rows = await catalogue(client)
            ids = {str(e.body.get("material_id") or "") for e in held_now}
            return named_and_lost(own_words(text), rows, " ".join([
                kept_texts(result.calls, held_now, asked, result.text), *_place_names(places),
                *(n for r in rows if str(r["id"]) in ids for n in [str(r.get("name") or ""), *map(str, r.get("aliases") or [])])]))

        lost = lost_now()
        materials_lost = [] if again_asked else await materials_lost_now()
        if materials_lost:
            # WA-292 (live, 13 Nov: "Site B il 15 bag cement vannu, steel um vannu": only the cement came on the card,
            # and nobody asked about the steel). One more try, with any number that is lost too; once the line is
            # prepared, WA-284 holds it and the code asks how much.
            also = f"said {', '.join(lost)}, and " if lost else ""
            again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text=(
                f"(My message also {also}names {', '.join(materials_lost)}, and nothing you prepared, asked or answered "
                "has it. If it is an update, prepare its line now; when I gave no amount, prepare it with quantity 1 "
                "and no number in its confirm_line: the CODE asks me how much. Keep everything already prepared. If it "
                "is not an update (what the work is for, a place), just answer.)"))])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True
            lost = lost_now()
        if lost and not again_asked:
            # WA-198 (basic 2, lose nothing): a number they said is in nothing this turn prepared, asked or answered
            # ("20 bag cement, 6 mason" with only the cement on the card). One more try, told which; never a loop.
            again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text=(f"(My message also said {', '.join(lost)}, and nothing you prepared, asked or "
                                   "answered has it. Every part of my message is prepared or asked about: prepare that "
                                   "part now, or ask about it in one question. Keep everything already prepared. If "
                                   "it is not an update (a phone number, a time), just answer.)"))])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            lost = lost_now()
        # WA-198 (live, Aprodac, 14 Nov 06:06): a number they said that is still on nothing (after the one more try, or
        # when another check already used it) is said by the code under the card, never left to look complete.
        numbers_lost = [said_phrase(own_words(text), n) for n in lost]
        lines_lost = not_held(result.calls, new) if not asked and not site_ask and not held_lines else []
        if lines_lost and not lost and not again_asked:
            # [248] (5 Nov, New India: three new materials on the card, their 20 + 20 + 30 + 1 load dropped, and the
            # reply said all were ready): a line refused for its material and never held after. One more try.
            again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text=(f"(These lines are NOT on the card: {'; '.join(lines_lost)}. Their material was refused "
                                   "(read the error of that call). Prepare each now as the error says: a material "
                                   "being added in this message is material_id \"new:<its name>\". Keep everything "
                                   "already prepared.)"))])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            lines_lost = not_held(result.calls, new)
        def nothing_dropped() -> bool:
            # WA-282: entries were waiting when the turn began and every one of them is still waiting.
            return bool(ready) and all(w is not None for w in waiting[:len(ready)])

        if claims_cancelled(result.text) and nothing_dropped():
            # WA-282 (live, 13 Nov): "Cancel cheythu, ella entriesum drop cheythu" with no tool called and all three
            # lines still waiting. One more try; what is still claimed after it is taken out of the words.
            again = await ask_model([*messages, ChatMessage(role="model", text=result.text or ""), check_note(text=(
                "(You said entries were cancelled or dropped, but you called no drop_ready_entries, so every entry is "
                "still waiting. If my message asks to cancel them, call drop_ready_entries now with their numbers; "
                "otherwise answer without saying anything was cancelled.)"))])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
            again_asked = True
        if claims_cancelled(result.text) and nothing_dropped():
            result = result.model_copy(update={"text": without_cancel_claims(result.text or "")})
            fixed.append("cancelled")
        false_saved = (claims_saved(result.text) and not any(r.ok for r in saved) and not told(result.calls)
                       and bool(new or changed or saved or not result.calls))
        if false_saved:  # WA-193: code decides; what is held stays held and the ready list says so
            result = result.model_copy(update={"text": without_saved_claims(result.text or "")})
            fixed.append("saved")
        tap_save = asks_to_tap_save(result.text or "")
        ready_only = claims_ready(result.text) and not ready and not false_saved and not tap_save  # WA-256
        claimed_ready = nothing_done() and (false_saved or tap_save or ready_only)  # [229]
        if (not (result.text or "").strip() and not new and not asked and not saved and not acted and not exists
                and not false_saved and not code_records):  # WA-280: a held correction made by the code is done
            # It looked something up and said nothing ("OK."): ask once for the answer in words.
            again = await ask_model([*messages, ChatMessage(role="model", text="(looked it up)"),
                                     check_note(text="(answer my message now, in words)")])
            result = again.model_copy(update={"calls": [*result.calls, *again.calls]})
        calls = [{"tool": c.name, "arguments": c.arguments, "result": c.outcome.content if c.outcome else None}
                 for c in result.calls] + code_told
        calls = opened_calls + calls  # WA-277 step E: the areas opened, first in the trace
        still = [e for e in waiting if e is not None]
        # [217]: a question asked with no options still gets the buttons the code built (the near-match ones).
        if held_lines:
            # WA-278 / WA-280: the question about a held line is the code's, in their language, with the code's
            # buttons; one at a time (the first held line's), the others are asked when it is answered.
            asked["question"] = held_question(held_lines[0], language)
            asked["options"] = held_options(held_lines[0], places, site_ask)
        options = asked.get("options", []) or unit_ask or site_ask
        reply = without_apology((result.text or "").strip())  # [265]: never "My bad!" for a slip they never saw
        if report_gone:
            # WA-278 part 2: the code's own line and link; the model's words stay only when it looked something up.
            gone_line = f"{report_gone_line(language)}\n🔗 {report_gone[-1]}"
            reply = f"{reply}\n\n{gone_line}" if reply and looked(result.calls) else gone_line
        if held_lines:
            # The model's words stay only when they answer something it looked up; the question follows them.
            reply = (f"{reply}\n\n{asked['question']}" if reply and looked(result.calls) and asked["question"] not in reply
                     else asked["question"])
        # [232]: a size still unknown for a held line: the code draws the ONE question (bigger unit first) and its tap;
        # the model's own wording of it (maybe backwards) is replaced, and the line stays on the card meanwhile.
        live = {e.idempotency_key for e in [*waiting, *new] if e is not None and SIZE_UNKNOWN.search(e.summary)}
        size_needed[:] = [n for n in size_needed if n["key"] in live]
        size_needed.extend(n for n in open_sizes if not dropped and n["key"] in live
                           and all(n["key"] != m["key"] for m in size_needed))
        if size_needed:  # WA-168: one tap when nobody on site knows the size
            dont_know = DONT_KNOW.get(language or "", DONT_KNOW["english"])
            ask_line = size_question(size_needed[0], language)
            head = reply.splitlines()
            while head and (not head[-1].strip() or head[-1].rstrip("* _").endswith("?")):
                head.pop()  # the model's own question about the size is replaced, never asked twice
            reply = "\n".join([*head, "", ask_line]).strip()
            asked["question"] = ask_line
            # WA-197: the line is on the list, so Save comes third (WhatsApp shows 3 buttons): one size option at most.
            kept = [] if size_needed[0].get("stock_bigger") else [o for o in options if o != dont_know][:1]
            options = kept + [dont_know]
        if account_asked and account_asked[0].split(" (")[0] not in reply:
            # WEB-68: the account question is always in the reply, with its buttons under it.
            reply = "\n\n".join(p for p in (reply, account_asked[0]) if p)
        missing = [u for u in dict.fromkeys(links) if u not in reply]
        if missing:  # WA-141: a link the code built always reaches the person, even if the model left it out
            reply = "\n".join([reply, *missing]).strip()
        if exists:  # [219]: the code's line; the model's words only when it did something else too
            busy = bool(new or saved or acted or changed)
            reply = "\n\n".join([exists[0], reply] if busy and reply else [exists[0]])
            if not busy:
                asked.clear()
                options = []
        if not still and not new and claims_ready(reply):
            reply = without_ready_claims(reply)  # WA-256: nothing is held, so nothing is "ready"
            fixed.append("ready")
        if (claimed_ready and not still and not new and not asked and not exists and not options
                and not (ready_only and reply.strip())):  # WA-256: a question kept once "ready" is cut
            reply = ""  # [229]: "ready, tap Save" with nothing held: the code says what is true instead
        clean = without_internals(reply, frozenset(self._tools))  # WA-193: last, so a line the code added is checked too
        if clean != reply.strip():
            fixed.append("internals")
            reply = clean or (plain_refusal("", language) if not still and not new else "")
        return ApiTurn(reply=reply, pending=still + new, saved=saved, calls=calls,
                       nothing_held=bool(claimed_ready and not reply and not still and not new),
                       not_held=lines_lost + [n for n in numbers_lost if n not in lines_lost],
                       stop_reason=result.stop_reason, question=without_internals(asked.get("question", "")),
                       options=[without_ids(o) for o in options], reply_fixed=fixed,
                       repeat_asked=repeat_asked, dropped_question=dropped, sizes_said=sizes_said,
                       size_needed=size_needed, language_set=next(iter(language_set), ""),
                       size_unknown=bool(size_unknown), opened=sorted(opened), held=list(held_lines))


REPORT_GONE = ("Today's report has already gone out, and nothing new has been saved since. Send me what's new and I "
               "can send it again.")
_SEND_PATH = re.compile(r"^/dpr/projects/([^/]+)/send$")


def report_gone_line(language: str | None) -> str:
    if not language or language == "english":
        return REPORT_GONE
    from runtime.agent.wording import say

    return say("api.report_gone", language)


async def report_gone_today(client: ApiClient, path: str, tz: Any) -> str:
    """The link to today's report of the project in ``path`` when it has already been sent and nothing changed since
    (the API's own answer, for the project's calendar day, the day ``POST .../send`` goes by); "" when it has not, when
    it can go again with what was saved after it (WA-279: ``new_since_sent``), or cannot be read (the
    send is then prepared and the API decides)."""
    found = _SEND_PATH.match(path or "")
    if found is None:
        return ""
    day = clock.at(dt.datetime.now(tz)).date().isoformat()
    try:
        response = await client.call("GET", f"/dpr/projects/{found.group(1)}/day", params={"date": day})
    except Exception:  # noqa: BLE001 -- unreadable: the API's own check decides at Save
        return ""
    body = response.body if response.ok and isinstance(response.body, dict) else {}
    project = body.get("project") or {}
    # A single-site project's own report is what goes out, so its page stays a preview: the project's flag says it went.
    if body.get("report_source") != "sent" and body.get("sent") is not True and project.get("sent") is not True:
        return ""
    if project.get("new_since_sent"):
        return ""
    built = build_link({"page": "project_day", "project_id": found.group(1), "date": day}, today=day)
    return str(built.get("url") or build_link({"page": "reports"}, today=day).get("url") or "")


#: WA-278: what a line waiting for its site is told to the model as.
HELD_FOR_SITE = "held: the code asks which site"
WHICH_SITE = "Which site is this for?"

#: WA-280: what a held line waits for. One hold for all of them (WA-278 began it with the site).
GAP_SITE, GAP_MATERIAL, GAP_UNIT, GAP_PERSON, GAP_QUANTITY = "site", "material", "unit", "person", "quantity"
HELD_STATUS = {GAP_SITE: HELD_FOR_SITE, GAP_MATERIAL: "held: the code asks which material",
               GAP_UNIT: "held: the code asks the unit", GAP_PERSON: "held: the code asks which person",
               GAP_QUANTITY: "held: the code asks how much"}
_WHAT = {GAP_SITE: "which site", GAP_MATERIAL: "which material", GAP_UNIT: "the unit", GAP_PERSON: "which person",
         GAP_QUANTITY: "how much"}
#: Words that never answer a held question, whatever it asks (the unit's free answer is otherwise taken as said).
_NOT_AN_ANSWER = frozenset({"ok", "okay", "yes", "no", "cancel", "stop", "what", "huh", "hi", "hello", "save"})


def held_note(gap: str) -> str:
    """What the model is told about a line the code holds: never "ready", never asked again by the model."""
    what = _WHAT.get(gap, "which site")
    return (f"The code keeps this line and asks the person {what}, with buttons. It is NOT prepared "
            f"and nothing is saved. Do not call this again for it, do not call `ask` for {what.removeprefix('which ')}, "
            "and never say it is ready, updated or saved. Do the other parts of my message; your reply says "
            "nothing about this line (the code asks).")


def held_content(outcome: ToolOutcome) -> dict[str, Any]:
    """A hold's outcome as the content of a list tool (``change_ready_entry`` answers a dict)."""
    return dict(outcome.content) if isinstance(outcome.content, dict) else {"status": str(outcome.content)}


def _gap(hold: dict[str, Any]) -> str:
    return str(hold.get("gap") or GAP_SITE)  # a hold kept before WA-280 is a site's


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


def answer_to_hold(text: str, hold: dict[str, Any], places: Places | None) -> str | None:
    """WA-280: the answer this message gives to the held line's question, or None when it is not one.

    The site: a site or project named. A material or a person: one of the buttons, tapped (its words), typed short
    ("20mm" for "Aggregate 20mm") or said inside a longer message. A unit: a button, else a short answer as said (the
    code's unit check decides; one it cannot place is asked again)."""
    gap = _gap(hold)
    if gap == GAP_SITE:
        return text if places is not None and names_a_place(text, places) else None
    said = _plain(text)
    if not said or said in _NOT_AN_ANSWER:
        return None
    options = [str(o) for o in hold.get("options") or [] if str(o).strip()]
    exact = [o for o in options if _plain(o) == said]
    if exact:
        return exact[0]
    words = set(said.split())
    short = [o for o in options if words <= set(_plain(o).split()) or said.replace(" ", "") in _plain(o).replace(" ", "")]
    if len(short) == 1:
        return short[0]
    inside = [o for o in options if f" {_plain(o)} " in f" {said} "]
    if len(inside) == 1:
        return inside[0]
    if gap == GAP_UNIT and len(said.split()) <= 3 and "?" not in text:
        return text.strip()
    if gap == GAP_QUANTITY and _NUMBER.search(said) and len(said.split()) <= 5 and "?" not in text:
        return text.strip()  # WA-284: "2 ton", "50", "500 kg"
    return None


def same_question(hold: dict[str, Any], asked: dict[str, Any] | None) -> bool:
    """Whether ``hold`` waits for the same answer as the question asked (two "metal" lines: one tap for both)."""
    if asked is None or _gap(hold) != _gap(asked):
        return False
    return _gap(hold) == GAP_SITE or (hold.get("options") == asked.get("options") and hold.get("word") == asked.get("word"))


def filled_call(hold: dict[str, Any], answer: str, waiting: list[PendingWrite | None]) -> tuple[str, dict[str, Any]] | None:
    """The held call with the answer put in, as the model would have made it had it known. A correction is matched to
    its waiting line by key (the numbers may have moved); None when that line is gone."""
    name = str(hold.get("tool") or "")
    arguments = dict(hold.get("arguments") or {})
    gap, field_ = _gap(hold), str(hold.get("field") or "")
    if gap == GAP_SITE:
        return name, arguments  # the site is read from the message, as for any line
    if gap == GAP_QUANTITY:
        # WA-284: the number they gave; with a unit said beside it ("2 ton"), the line names it and the unit is read
        # from the line again by the code's own unit check (the model's guess, "nos" for steel, is not kept).
        number = _NUMBER.search(answer)
        if number is None:
            return None
        arguments["quantity"] = float(number.group(0)) if "." in number.group(0) else int(number.group(0))
        if re.search(r"[^\W\d_]", answer):
            arguments.pop("unit_id", None)
        arguments[CONFIRM_ARG] = f"{answer.strip()} {str(arguments.get(CONFIRM_ARG) or '').strip()}".strip()
        return name, arguments
    if gap == GAP_MATERIAL and (line := str(arguments.get(CONFIRM_ARG) or "")):
        # The card line names what was chosen ("10 cum metal" -> "10 cum Aggregate 40mm"), never the word that was not.
        arguments[CONFIRM_ARG] = line_on(line, str(hold.get("word") or ""), answer)
    if name == CHANGE_READY:
        number = next((i for i, e in enumerate(waiting, 1)
                       if e is not None and e.idempotency_key == hold.get("entry_key")), 0)
        if not number:
            return None
        raw = arguments.get("changes") or {}
        changes = (dict(raw) if isinstance(raw, dict) else
                   {str(c.get("field")): c.get("value") for c in raw if isinstance(c, dict) and c.get("field")})
        changes[field_] = answer
        return name, {**arguments, "number": number, "changes": changes}
    return name, {**arguments, field_: answer}


def is_only_the_answer(text: str, hold: dict[str, Any] | None, answer: str | None, places: Places | None) -> bool:
    """Whether the message is nothing but the answer (the tap, or it typed): then no model runs."""
    if hold is None or answer is None:
        return False
    if _gap(hold) == GAP_SITE:
        return is_only_a_place(text, places)
    said = _plain(text)
    return said == _plain(answer) or (len(said.split()) <= 3 and set(said.split()) <= set(_plain(answer).split()))


def held_question(hold: dict[str, Any], language: str | None) -> str:
    """The code's question for a held line, in the person's language (never the model's wording)."""
    gap = _gap(hold)
    if gap == GAP_SITE:
        return which_site_line(language)
    from runtime.agent.wording import say

    word = title(str(hold.get("word") or "").strip()) if gap in (GAP_MATERIAL, GAP_QUANTITY) else ""
    if gap == GAP_QUANTITY:
        return say("api.how_much", language or "english", word=word or "It").strip()
    key = {GAP_MATERIAL: "api.which_material" if word else "api.which_one", GAP_UNIT: "api.which_unit",
           GAP_PERSON: "api.which_person"}[gap]
    return say(key, language or "english", word=word)


def held_options(hold: dict[str, Any], places: Places | None, site_ask: list[str]) -> list[str]:
    """The buttons under a held line's question (WhatsApp shows three)."""
    if _gap(hold) == GAP_SITE:
        return list(site_ask) or (site_options(place_names_to_ask(places)) if places is not None else [])
    return [str(o) for o in hold.get("options") or []][:3]


def which_site_line(language: str | None) -> str:
    """The site question in the person's language (the code's line, never the model's)."""
    if not language or language == "english":
        return WHICH_SITE
    from runtime.agent.wording import say

    return say("api.which_site", language)


def _place_names(places: Places) -> list[str]:
    return [name for _, name, _ in places.sites] + [name for _, name in places.projects]


def names_a_place(text: str, places: Places) -> bool:
    """Whether the message names one of the person's sites or projects (a tap on a site button is its name)."""
    said = " ".join(text.casefold().split())
    return any(_named(name, said) for name in _place_names(places))


def is_only_a_place(text: str, places: Places | None) -> bool:
    """Whether the message is nothing but a site's or project's name: the tap, or the name typed."""
    if places is None:
        return False
    said = " ".join(text.casefold().split())
    return any(said in {" ".join(n.casefold().split()), " ".join(n.casefold().split()).split(",")[0].strip()}
               for n in _place_names(places))


def place_names_to_ask(places: Places) -> list[str]:
    """The names for the site buttons when held lines are asked about again: sites, then projects with no site."""
    with_site = {pid for _, _, pid in places.sites}
    return [name for _, name, _ in places.sites] + [name for pid, name in places.projects if pid not in with_site]


def updates_not_saved(held: list[dict[str, Any]], entries: list[PendingWrite], tools: dict[str, ApiTool]) -> int:
    """How many updates of this chat are not saved yet: lines held for their site, and lines on the card that go to a
    site (a delivery, attendance, work, an issue...). A report sent now would not have them."""
    on_card = sum(1 for e in entries if e.tool not in SEND_LINE_TOOLS
                  and (tool := tools.get(e.tool)) is not None and site_scoped(tool))
    return len(held) + on_card


#: Things made by their name: the same name is prepared once in a turn (a project, a material, a site).
ONE_PER_NAME = frozenset({"create_project", "add_material", "add_site"})


def same_named(prepared: list[PendingWrite], tool: str, body: dict[str, Any]) -> PendingWrite | None:
    """The entry already prepared in this turn by ``tool`` for the same path and the same name (letter case and
    spaces aside), else None."""
    name = " ".join(str(body.get("name") or "").split()).casefold()
    if not name:
        return None
    return next((e for e in prepared if e.tool == tool
                 and " ".join(str(e.body.get("name") or "").split()).casefold() == name), None)


def line_on(line: str, wrong: str, right: str) -> str:
    """``line`` with the material name ``wrong`` replaced by ``right`` (whole name, any letter case, a plural "s"
    kept out); unchanged when ``wrong`` is not in it (the model wrote their own word, which is fine)."""
    if not line or not wrong or not right or wrong.lower() == right.lower():
        return line
    return re.sub(rf"(?<![^\W_]){re.escape(wrong)}(?![^\W_])", right, line, flags=re.IGNORECASE)


#: WA-277 step C: a line refused this many times in one turn (for any reasons) is not tried again in that turn.
REFUSALS_PER_LINE = 3


def refusal_line(name: str, arguments: dict[str, Any]) -> str:
    """Which line of the message a refused call was for: the tool and what it names (their word for the material,
    the entry's number, a name, else its summary line), so three different lines refused once each are three lines."""
    for key in (MATERIAL_SAID, "number", "name", "request_id", "issue_id", CONFIRM_ARG):
        if arguments.get(key) not in (None, ""):
            return f"{name}:{key}:{' '.join(str(arguments[key]).casefold().split())}"
    return name


def refusal_kind(error: str) -> str:
    """The reason of a refusal without what it names (quoted words, numbers, ids), so the same reason for the same
    line is seen as the same whatever was in it."""
    plain = re.sub(r"'[^']*'|\"[^\"]*\"|[0-9a-f]{8}-[0-9a-f-]{27}|\d+", "", error)
    return " ".join(plain.split())[:60]


_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.])")


def entry_numbers(body: dict[str, Any]) -> list[float]:
    """The counts and quantities an entry carries: a labour line's headcount, a receipt's quantity, a work entry's
    measured quantities."""
    found: list[Any] = [body.get("quantity")]
    found += [line.get("headcount") for line in body.get("lines") or [] if isinstance(line, dict)]
    found += [q.get("quantity") for q in body.get("quantities") or [] if isinstance(q, dict)]
    out = []
    for v in found:
        try:
            if v not in (None, ""):
                out.append(float(v))
        except (TypeError, ValueError):
            pass
    return out


def worked_out(text: str, body: dict[str, Any]) -> str:
    """WA-200: a quantity in ``body`` that is not a number they said but two of their numbers multiplied or added
    ("2 drum, 20 litre each" -> 40). Returns what to tell the model, or "". Word numbers ("aaru") are not in digits
    and are never checked."""
    said = [float(n) for n in _NUMBER.findall(_NOT_AN_AMOUNT.sub(" ", text or ""))]
    if len(said) < 2:
        return ""
    for n in dict.fromkeys(entry_numbers(body)):
        if n in said:
            continue
        pairs = [(a, b) for i, a in enumerate(said) for b in said[i + 1:]]
        hit = next(((a, b, op) for a, b in pairs for op, v in (("x", a * b), ("+", a + b)) if abs(v - n) < 1e-9), None)
        if hit:
            a, b, op = hit
            return (f"{n:g} is not a number they said: it is {a:g} {op} {b:g}, worked out. Nothing was prepared. Use the "
                    f"number they said, in the unit they said (\"2 drum\" stays 2 drum): the code converts it to the stock "
                    "unit and shows it on the line. If a size is part of it (\"20 litre drum\"), prepare "
                    "`set_unit_conversion` for it too.")
    return ""


def made_up(text: str, body: dict[str, Any]) -> str:
    """[248] (5 Nov, a voice note giving three suppliers' rates: "310 a bag" became a receipt of 1 bag): a line whose
    rate is a number in their words but whose quantity is not. That is a rate read as a quantity. Only lines that carry
    a rate (``unit_cost``): a quantity carried from earlier, converted or corrected is never checked here (WA-200 and
    [229] own those). Returns what to tell the model, or "". Sent back once: a number they said in words ("oru" /
    ഒരു = 1) goes through when it comes back the same."""
    said = {float(n) for n in _NUMBER.findall(_NOT_AN_AMOUNT.sub(" ", text or ""))}
    try:
        rate = float(body.get("unit_cost"))  # type: ignore[arg-type]
        quantity = float(body.get("quantity"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    if rate not in said or quantity in said:
        return ""
    return (f"{rate:g} is a rate they said, but the quantity {quantity:g} is not in their words. Nothing was prepared. "
            "If they said the quantity as a word (oru/ഒരു = 1, aaru/ആറ് = 6), prepare it again unchanged. If not, "
            "never make it up: a message that gives rates and asks something (which is better, is this rate ok) is a "
            "question: answer it and prepare nothing; else ask for the quantity in your one question.")


#: WA-284: a 1 said as a word, in this message or the one before it ("oru load", "one bag", "ek truck"). Not the runtime's ``_ONE``: its
#: "per" and "each" are for sizes ("per rod 12 kg"), and an old "rate 400 per bag" in the chat counted as "one".
_ONE_SAID = re.compile(r"(?<!\w)(?:oru|ore|one|ek|ഒരു|एक)(?!\w)", re.IGNORECASE)


def quantity_not_said(text: str, body: dict[str, Any], arguments: dict[str, Any], *, now: str | None = None) -> bool:
    """WA-284: a material line whose quantity nobody said (``text``: their words, this message and the recent ones, so a
    line said earlier and prepared on an answer is theirs). Live, the model made up 1 twice: once with a line of its own
    with no number ("steel, Site B"), once with the 1 written in the line too ("1 nos steel, Site B"). So the person's
    words decide: a quantity in their digits is said; a 1 is said when they said "one" in any of their languages
    in this message (``_ONE_SAID``: oru, ore, one, ek, ഒരു, एक); any other number not in their digits is held only when the
    model's line carries no number either (a number said as a word, "rendu load", is then in the line)."""
    if "quantity" not in body or not (body.get("material_id") or arguments.get(MATERIAL_SAID)):
        return False
    line = str(arguments.get(CONFIRM_ARG) or "")
    try:
        quantity = float(body.get("quantity"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return bool(line)  # no quantity at all
    if quantity in {float(n) for n in _NUMBER.findall(text or "")}:
        return False
    if quantity == 1:
        return not _ONE_SAID.search(now if now is not None else text or "")
    return bool(line) and not _NUMBER.search(line)


def site_project(arguments: dict[str, Any], places: Places) -> str | None:
    """WA-291: the project of the site a look-up names, when the look-up names another project with it (else None)."""
    site, project = str(arguments.get("site_id") or ""), str(arguments.get("project_id") or "")
    if not site or not project:
        return None
    own = next((p for s, _name, p in places.sites if s == site), None)
    return own if own and own != project else None


def number_clash(text: str, body: dict[str, Any], others: list[dict[str, Any]]) -> str:
    """[229] (4 Nov: "20 bag cement … aaru masonmar": the masons became 20, the cement's number): each number stays with
    its own item. A number written in digits once in their words cannot count for two entries of one message.
    Returns what to tell the model, or "" when all is well (word numbers like "aaru" are never in digits: no check)."""
    said = [float(n) for n in _NUMBER.findall(text or "")]
    for n in dict.fromkeys(entry_numbers(body)):
        used = sum(1 for o in others if n in entry_numbers(o))
        if used and said.count(n) < used + 1 and n in said:
            return (f"{n:g} is written once in the person's words and another entry of this message already uses it. "
                    "Nothing was prepared. Use the number they said for THIS item (a number word counts: "
                    "aaru/ആറ് = 6, anchu/അഞ്ച് = 5, pathu = 10), or ask for it with `ask` if you cannot tell.")
    return ""


#: WA-198: numbers that are not amounts: times (10:30, 10am), dates (5/11, 05-11-2026), ordinals and floors (2nd,
#: 3rd), refs (#123, [243]), and long digit runs (phone numbers, ids).
_NOT_AN_AMOUNT = re.compile(
    r"\d{1,2}[:.]\d{2}\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm)\b|\d{1,4}[/-]\d{1,2}(?:[/-]\d{2,4})?"
    r"|\d+(?:st|nd|rd|th)\b|[#\[]\d+\]?|\d{6,}", re.IGNORECASE)


#: WA-198: ids in what a turn kept (uuids, hex keys): their digits are not amounts ("4b2e5df7-4..." holds a "4").
_IDS = re.compile(r"\b(?=[0-9a-f-]*[a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)"
                  r"[0-9a-f]{12,}\b", re.IGNORECASE)


def said_number(text: str, value: Any) -> bool:
    """[248]: ``value`` is a number written in ``text`` (a size: "0.33", "2.83" are numbers here, never times)."""
    try:
        wanted = float(value)
    except (TypeError, ValueError):
        return False
    return any(abs(float(n) - wanted) < 1e-9 for n in _NUMBER.findall(text or ""))


#: WA-198 (live, Aprodac, 14 Nov 06:06: "Main blockile randu mesonum pathu bag sandum vannittund" got a card with the
#: sand only; the masons' "randu" (2) was never read as a number, so nothing caught it). Numbers said as words, in the
#: languages Mesiri replies in. Left out on purpose, as they are everyday words too: 1 (oru / ek / one), Hindi "do"
#: (also "give"), "naal" (also "day"), "path". A word with "-m" / "-um" ("randum", "pathum") is the same number.
_NUMBER_WORDS: dict[str, float] = {
    # Malayalam in Latin letters (Manglish)
    "randu": 2, "rendu": 2, "moonu": 3, "moonnu": 3, "munnu": 3, "naalu": 4, "nalu": 4, "anchu": 5, "anju": 5,
    "aaru": 6, "ezhu": 7, "ettu": 8, "ombathu": 9, "onpathu": 9, "pathu": 10, "patthu": 10, "pathinonnu": 11,
    "panthrandu": 12, "pathimoonnu": 13, "pathinaalu": 14, "pathinanchu": 15, "pathinaaru": 16, "pathinezhu": 17,
    "pathinettu": 18, "irupathu": 20, "irupath": 20, "irupathanchu": 25, "muppathu": 30, "nalpathu": 40,
    "naalpathu": 40, "ambathu": 50, "anpathu": 50, "arupathu": 60, "ezhupathu": 70, "enpathu": 80, "nooru": 100,
    # Hindi in Latin letters (Hinglish)
    "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6, "saat": 7, "aath": 8,
    "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "pandrah": 15, "bees": 20, "pachees": 25, "tees": 30,
    "chalis": 40, "pachas": 50, "sau": 100,
    # English
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
    # Hindi in Devanagari
    "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "बीस": 20,
    "पच्चीस": 25, "तीस": 30, "पचास": 50, "सौ": 100,
}
#: Malayalam script: the start of the word (endings are joined on: "രണ്ടു", "രണ്ടും", "പത്തു"); longest first.
_NUMBER_STEMS: tuple[tuple[str, float], ...] = (
    ("ഇരുപത്തഞ്ച", 25), ("ഇരുപത", 20), ("മുപ്പത", 30), ("നാൽപത", 40), ("അമ്പത", 50), ("നൂറ", 100), ("പത്ത", 10),
    ("ഒമ്പത", 9), ("എട്ട", 8), ("ഏഴ", 7), ("ആറ", 6), ("അഞ്ച", 5), ("നാല", 4), ("മൂന്ന", 3), ("രണ്ട", 2),
)
#: A number followed by one of these is a time, not an amount ("randu naal munpu", "2 days ago", "3 ghante").
_A_TIME = re.compile(r"(?:naal|divasam|day|days|din|week|weeks|aazhcha|masam|maasam|month|months|year|years|varsham"
                     r"|hour|hours|ghanta|ghante|mani|minute|minutes|mins?|നാൾ|ദിവസ|ആഴ്ച|മാസ|വർഷ|മണി|दिन|हफ्त|महीन|साल|घंट)",
                     re.IGNORECASE)
_WORD_TOKEN = re.compile(r"[A-Za-z]+|[\u0D00-\u0D7F]+|[\u0900-\u097F]+")


def _word_number(token: str) -> float | None:
    word = token.casefold()
    for form in (word, word[:-2] if word.endswith("um") else "", word[:-1] if word.endswith("m") else ""):
        if form and form in _NUMBER_WORDS:
            return _NUMBER_WORDS[form]
    if "\u0D00" <= token[:1] <= "\u0D7F":
        return next((value for stem, value in _NUMBER_STEMS if token.startswith(stem)), None)
    return None


def said_words(text: str) -> list[tuple[str, float]]:
    """WA-198: the numbers said as words in ``text``, as said, with their value ("randu" -> 2)."""
    return [(t, value) for t in _WORD_TOKEN.findall(text or "") if (value := _word_number(t)) is not None]


def new_figure(text: str, entries: list[PendingWrite], listed: int) -> str:
    """WA-293: a number in ``text`` that is on none of ``entries`` ("athu 25 aakku" for the 20 bags), as said, or "".
    An entry's own number ("cancel the 20 bags") and, with several listed, a place in the list ("2 venda") are not
    new figures."""
    known: set[float] = set(range(1, listed + 1)) if listed > 1 else set()
    for e in entries:
        # without the ids: "…-a25b-…" in a site_id made the 25 look like the entry's own, by chance.
        known |= {float(n) for n in _NUMBER.findall(_IDS.sub(" ", f"{e.summary} {json.dumps(e.body, default=str)}"))}
    said = [*((n, float(n)) for n in _NUMBER.findall(text or "")), *said_words(text)]
    return next((words for words, value in said if value not in known), "")


def said_phrase(text: str, said: str) -> str:
    """The number as they said it with the word after it ("randu mesonum", "6 mason"), for the line that tells them
    it is not on the card; the number alone when nothing follows."""
    number = re.sub(r" \(\d+(?:\.\d+)?\)$", "", said)
    match = re.search(rf"(?<![\w.]){re.escape(number)}(?![\w.])\s*([^\s,.;!?]+)?", text or "")
    return f"{number} {match.group(1)}" if match and match.group(1) else number


def left_over(text: str, kept: str) -> list[str]:
    """WA-198: the numbers in ``text`` (their message) that appear nowhere in ``kept`` (everything the turn prepared,
    asked, answered or looked up): in digits as said ("6"), in words with their value ("randu (2)"). Times, dates,
    ordinals, refs and phone numbers are not amounts."""
    plain = _NOT_AN_AMOUNT.sub(" ", text or "")
    have = {float(n) for n in _NUMBER.findall(_IDS.sub(" ", kept or ""))}
    have |= {value for _, value in said_words(kept)}
    said = [(n, float(n)) for n in _NUMBER.findall(plain)]
    said += [(f"{word} ({value:g})", value) for word, value in said_words(plain)]
    return list(dict.fromkeys(shown for shown, value in said if value not in have
                              and not _A_TIME.match(said_phrase(plain, shown).split(" ", 1)[-1])))


def named_and_lost(text: str, rows: list[dict[str, Any]], kept: str) -> list[str]:
    """WA-292: the words of ``text`` that are in the name of a material on the company's list (``rows``) and nowhere in
    ``kept`` (what the turn prepared, asked and answered, the places, the names of the materials on the card). Unit
    words and numbers name no material. "steelum" (steel too) is steel."""
    from runtime.unit_words import canonical_unit

    known = {w for r in rows for n in [str(r.get("name") or ""), *map(str, r.get("aliases") or [])]
             for w in _LETTERS.findall(n.casefold()) if len(w) >= 3 and canonical_unit(w) is None}
    have = set(_LETTERS.findall(kept.casefold()))
    out: list[str] = []
    for word in _LETTERS.findall((text or "").casefold()):
        name = word if word in known else word.removesuffix("um")
        if name in known and not {name, name + "s", name.removesuffix("s"), word} & have and name not in out:
            out.append(name)
    return out


#: Runs of letters and their marks (Malayalam and Hindi vowel signs are marks, not letters).
_LETTERS = re.compile(r"[^\W\d_](?:[^\W\d_]|[\u0900-\u0D7F\u200c\u200d])*")


def own_words(text: str) -> str:
    """WA-198: the person's own words: a photo's reading (added by the code, a bill's GST and invoice numbers) is not."""
    return (text or "").split(PHOTO_SHOWS, 1)[0]


#: How the code adds a photo's reading to the message (``whatsapp._photo_text``).
PHOTO_SHOWS = "\nWhat the photo shows:"


#: [248]: refusals of a line's MATERIAL (settle_material): the line is meant to come back prepared differently.
_MATERIAL_REFUSALS = ("is not in the company's material list", "material_said is not in English",
                      "say which material they named")


def not_held(calls: list[Any], held: list[PendingWrite]) -> list[str]:
    """[248]: the card words of write lines refused for their material in this turn that no held line of the same tool
    took up after (same quantity, or the same card words). Other refusals (a question to ask, "already saved", a rate
    that is not a quantity) are meant: not listed."""
    out: list[str] = []
    for call in calls:
        content = call.outcome.content if getattr(call, "outcome", None) else None
        error = str(content.get("error") or "") if isinstance(content, dict) else ""
        if not any(r in error for r in _MATERIAL_REFUSALS):
            continue
        line = str(call.arguments.get(CONFIRM_ARG) or "").strip()
        quantity = call.arguments.get("quantity")
        taken = any(e.tool == call.name and (
            (line and e.summary.startswith(line))
            or (quantity is not None and str(e.body.get("quantity")) in (str(quantity), str(float(quantity))))
        ) for e in held)
        if line and not taken and line not in out:
            out.append(line)
    return out


def kept_texts(calls: list[Any], held: list[PendingWrite], asked: dict[str, Any], reply: str | None) -> str:
    """WA-198: what a turn did with the message, as text: the held entries (bodies and lines), the question and its
    options, the reply, and the arguments of every call. A call the code refused counts too: the model did use the
    number, and the refusal tells it what to do with it ("Already saved", a number said once)."""
    parts = [json.dumps(e.body, default=str, ensure_ascii=False) + " " + e.summary for e in held]
    parts += [str(asked.get("question") or ""), " ".join(asked.get("options") or []), reply or ""]
    for c in calls:
        if c.name in (SAVE_READY, DROP_READY, CHANGE_READY):
            continue  # entry numbers, not their amounts
        parts.append(json.dumps(c.arguments, default=str, ensure_ascii=False))
    return " ".join(parts)


def _typed(old: Any, value: Any) -> Any:
    """A changed value as the field had it (a quantity stays a number; the tool's values come as text)."""
    if isinstance(old, bool) or not isinstance(value, str):
        return value
    try:
        if isinstance(old, int):
            return int(value) if value.strip().lstrip("-").isdigit() else float(value)
        if isinstance(old, float):
            return float(value)
    except ValueError:
        return value
    return value


def _takes(provider: Any, name: str) -> bool:
    """Whether ``provider.run_tools`` accepts ``name``: the model router takes ``capability``
    (the control-panel row), a single provider (Gemini) does not."""
    import inspect

    try:
        params = inspect.signature(provider.run_tools).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def held(result: WriteResult) -> bool:
    """WA-197: the line was held for the admin's size, not saved yet."""
    return isinstance(result.body, dict) and bool(result.body.get(HELD_FOR_SIZE))


def _detail(body: Any) -> str:
    """The API's own reason for a refusal, short."""
    if isinstance(body, dict):
        detail = body.get("detail", body)
        if isinstance(detail, dict):
            detail = detail.get("message") or detail
        if isinstance(detail, list):  # FastAPI validation errors
            detail = "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in detail)
        return _short(str(detail))
    return _short(str(body))


def _short(text: str, limit: int = 300) -> str:
    """MK-02b (7 Nov: a size refusal ended "as the bill or the supplie"): cut at the last sentence, else word, that
    fits; never in the middle of a word."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[: end + 1] if end > limit // 2 else cut[: cut.rfind(" ")].rstrip(",;:") + "…"


async def settle_unit(client: ApiClient, body: dict[str, Any], field: str = "unit_id") -> str:
    """Make ``body[field]`` the id of an active unit (it may be "bags", a code or a wrong id). ``field`` is
    ``unit_id`` on a line, ``from_unit_id`` on a unit conversion (WA-165: "load" there was refused at Save).
    Returns "" when it is settled, else what to tell the model (it then asks one question)."""
    try:
        response = await client.call("GET", "/materials/units-of-measure")
    except Exception:  # noqa: BLE001 -- the API's own check still decides
        return ""
    units = unit_rows(response.body) if response.ok else []
    if not units:
        return ""
    unit = resolve_unit(units, body.get(field))
    if unit is None:
        return (f"{field} {str(body.get(field))[:40]!r} is not one of the company's units. Use the id of one of: "
                f"{unit_choices(units)}. If you cannot tell which unit they mean, ask them with `ask` and those units as options.")
    body[field] = str(unit["id"])
    return ""


CONVERSION_TOOL = "set_unit_conversion"
#: PRC-02c: the builder's standard category list, applied from WhatsApp (an admin or a project manager).
STANDARD_CATEGORIES_TOOL = "add_standard_categories"
#: WEB-65: adds this message's bill photo to a saved expense (bill_photo.py).
BILL_TOOL = "add_bill_photo"
#: WA-168: an admin answering "📏 Sizes needed".
ANSWER_SIZE_TOOL = "answer_size_request"
#: WA-197: the note on a held line whose size is not known yet (" (1 Loads = how many Bags?)").
SIZE_UNKNOWN = re.compile(r" \(1 [^()]* = how many [^()]*\?\)")
#: WA-168: the button under a size question when nobody on site knows it (WhatsApp titles: 20 characters).
DONT_KNOW = {"english": "🤷 Don't know", "manglish": "🤷 Ariyilla", "malayalam": "🤷 അറിയില്ല",
             "hinglish": "🤷 Pata nahi", "hindi": "🤷 पता नहीं"}


#: [232]: units that hold many of a smaller one: a size is always asked "1 <bigger> = how many <smaller>?". Decided here,
#: never by the model ("30 bars = how many loads?" is a fraction nobody can answer).
BIG_UNITS = frozenset({"load", "truck", "trip", "drum", "bundle", "bucket", "tin", "box", "roll", "pack", "carton"})
#: [271] (6 Nov, Ilan: "1 Bags M Sand = how many Cubic Meters?", a fraction nobody knows): roughly how big a unit is, so
#: the size is asked about the bigger one ("1 Cubic Meters M Sand = how many Bags?"). Same rank: the unit they said.
UNIT_RANK = {**{u: 1 for u in ("kg", "g", "gm", "ltr", "l", "litre", "litres", "nos", "no", "pieces", "piece", "pcs",
                               "sqft", "cft", "rft", "ft", "m", "rm", "sqm", "percent")},
             **{u: 2 for u in ("bag", "bags", "chaakku")},
             **{u: 3 for u in ("cum", "m3", "mt", "ton", "tons", "tonne", "quintal")},
             **{u: 4 for u in ("brass", "boxes", "rolls", "packs", "cartons", "bundles", "drums", "loads", "tins")},
             **dict.fromkeys(BIG_UNITS, 4)}


def unit_rank(code: str) -> int:
    """[271]: how big a unit is (1 small measure .. 4 a load); 0 when not known."""
    return UNIT_RANK.get(code.strip().lower(), 0)
#: [232]: the size question, drawn by the code, in the person's language ({big}, {small}, {material}).
SIZE_ASK = {
    "english": "1 {big} {material} = how many {small}?",
    "manglish": "1 {big} {material}-il ethra {small} undu?",
    "malayalam": "1 {big} {material}-ൽ എത്ര {small} ഉണ്ട്?",
    "hinglish": "1 {big} {material} mein kitne {small} hain?",
    "hindi": "1 {big} {material} में कितने {small} हैं?",
}
#: [232]: the two taps under it when nobody knows the size (WhatsApp titles: 20 characters).
TELL_SIZE = {"english": "Tell the size", "manglish": "Size parayam", "malayalam": "സൈസ് പറയാം",
             "hinglish": "Size bataunga", "hindi": "साइज़ बताता हूँ"}
SAVE_AS_SAID = {"english": "Save as {q} {u}", "manglish": "{q} {u} aayi save", "malayalam": "{q} {u} ആയി സേവ്",
                "hinglish": "{q} {u} mein save", "hindi": "{q} {u} में सेव"}
#: [232]: the reply to "don't know" when the line can be saved in the unit they said.
SIZE_WAY_OUT = {
    "english": "No problem. Tell me the size when you know it, or save it as {q} {u} (this material has no stock yet, so it will be counted in {u}).",
    "manglish": "Sheri. Size ariyumbol paranjaal mathi, allenkil {q} {u} aayi save cheyyam (ee materialinu stock illa, athukond {u}-il count cheyyum).",
    "malayalam": "ശരി. സൈസ് അറിയുമ്പോൾ പറഞ്ഞാൽ മതി, അല്ലെങ്കിൽ {q} {u} ആയി സേവ് ചെയ്യാം (ഈ മെറ്റീരിയലിന് സ്റ്റോക്ക് ഇല്ല, അതിനാൽ {u}-ൽ കണക്കാക്കും).",
    "hinglish": "Theek hai. Size pata chale tab bata dena, ya {q} {u} mein save kar do (is material ka stock nahi hai, to {u} mein ginenge).",
    "hindi": "ठीक है। साइज़ पता चले तब बता दीजिए, या {q} {u} में सेव कर दीजिए (इस सामान का स्टॉक नहीं है, इसलिए {u} में गिना जाएगा)।",
}
_NUMBERS_IN = re.compile(r"\d+(?:\.\d+)?")
_NUMBER_WITH_WORD = re.compile(r"(\d+(?:\.\d+)?)\s*([^\W\d_]+[^\s\d.,!?]*)")
_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|–|to|മുതൽ)\s*(\d+(?:\.\d+)?)")


def size_sides(found: dict[str, Any]) -> dict[str, Any]:
    """[232]: which of the said unit and the material's stock unit is the bigger one (``big`` / ``small`` are their
    names; ``stock_bigger``: the stock unit is the bigger). Neither is a container: the said unit is asked about, as
    before ("1 Nos = how many Kilograms?"); [271]: otherwise by size rank (cubic metre > bag > kg)."""
    said_code, stock_code = str(found.get("unit") or "").lower(), str(found.get("stock_unit") or "").lower()
    stock_bigger = unit_rank(stock_code) > unit_rank(said_code) > 0 or (
        stock_code in BIG_UNITS and said_code not in BIG_UNITS)
    said, stock = str(found.get("unit_name") or ""), str(found.get("stock_unit_name") or "")
    return {"big": stock if stock_bigger else said, "small": said if stock_bigger else stock,
            "stock_bigger": stock_bigger, "material": str(found.get("material") or ""),
            "said_unit": str(found.get("unit") or ""), "no_stock": not found.get("has_movements", True)}


def size_question(need: dict[str, Any], language: str | None) -> str:
    """[232]: the one size question for a held line, bigger unit first."""
    return SIZE_ASK.get(language or "", SIZE_ASK["english"]).format(
        big=need.get("big") or "", small=need.get("small") or "", material=need.get("material") or "").replace("  ", " ")


def size_answer(text: str, need: dict[str, Any]) -> Decimal | None:
    """[232]: the number of the smaller unit in ONE of the bigger, from a reply to the open size question, decided by the
    code ("200", "1 load 200 bar", "200 bars oru load", a long voice reply). A range ("180-200") is its middle. None
    when the reply has no number, or says several different ones (the model then asks again)."""
    said = text.casefold()
    if (m := _RANGE.search(said)) is not None:
        low, high = Decimal(m.group(1)), Decimal(m.group(2))
        return (low + high) / 2 if 0 < low <= high else None
    found = [Decimal(n) for n in _NUMBERS_IN.findall(said)]
    if len(found) > 1:  # the "1" of "1 load 200 bars" is the question's own
        found = [n for n in found if n != 1] or found[:1]
    distinct = set(found)
    return next(iter(distinct)) if len(distinct) == 1 and next(iter(distinct)) > 0 else None


async def size_in_other_unit(client: ApiClient, text: str, count: Decimal,
                             need: dict[str, Any]) -> tuple[tuple[Decimal, str] | None, str]:
    """WA-288 (live, 13 Nov: "1 Numbers Steel = how many Kilograms?" answered "2 ton" was prepared as 2 kg): the unit
    said right after the number, when it is not the one asked. Returns ``(taken, refused)``:

    - no unit, or the one asked: (None, ""), the number is taken as before;
    - another unit a standard measure converts: ((size in the stock unit, the line to show), "");
    - any other unit: (None, a note for the model), and the size stays open."""
    ranged = _RANGE.search(text)
    wanted = Decimal(ranged.group(2)) if ranged is not None else count
    word = next((m.group(2) for m in _NUMBER_WITH_WORD.finditer(text.casefold()) if Decimal(m.group(1)) == wanted), "")
    if not word:
        return None, ""
    units = await _units(client)
    said, asked = resolve_unit(units, word), resolve_unit(units, need.get("small"))
    if said is None and not unit_rank(word):  # "200 undakum": a word, not a unit
        return None, ""
    if asked is None or (said is not None and said["id"] == asked["id"]):
        return None, ""
    if said is not None and not need.get("stock_bigger"):
        check = await size_check(client, str(need["material_id"]), str(need["from_unit_id"]), count,
                                 size_unit_id=str(said["id"]))
        in_stock = _decimal(check.get("in_stock"))
        if in_stock is not None and in_stock >= 1:
            return (in_stock, check["line"]), ""
        if check.get("error"):
            return None, check["error"]
    return None, (f"They gave the size in \"{word}\", which the code cannot turn into {need.get('small')}. Nothing was "
                  f"taken: never use their number as {need.get('small')}. Say in one short line that the size is needed "
                  f"in {need.get('small')}.")


def answers_size(text: str, need: dict[str, Any], their_unit_words: str = "") -> bool:
    """[232]: whether this message answers the open size question and not a new request ([219] still drops a question
    for an unrelated one): it has the number, and is short, or names the units / the material the question named."""
    if size_answer(text, need) is None:
        return False
    said = " ".join(text.casefold().split())
    if len(said.split()) <= SHORT_ANSWER_WORDS:
        return True
    words = {w.casefold().strip("-") for w in re.findall(r"[\w']+", " ".join(
        [str(need.get(k) or "") for k in ("big", "small", "said_unit", "material", "material_said")] + [their_unit_words]))}
    words = {w.rstrip("s") for w in words if len(w) > 1}
    return any(w in said for w in words if w)


def _size_waiting(entry: PendingWrite | None, material_id: str, unit_id: str) -> Decimal | None:
    """The size in a waiting ``set_unit_conversion`` for this material from this unit (it saves first, so the line
    converts at Save), else None."""
    if (entry is None or entry.tool != CONVERSION_TOOL or f"/materials/{material_id}/" not in entry.path
            or str(entry.body.get("from_unit_id") or "") != unit_id):
        return None
    return _decimal(entry.body.get("one_unit_equals"))


def _decimal(value: Any) -> Decimal | None:
    try:
        found = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return found if found > 0 else None


def size_key(material_id: Any, unit_id: Any) -> str:
    return f"{material_id}:{unit_id}"


def _amount(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.001')).normalize():f}"


async def settle_stock_unit(client: ApiClient, body: dict[str, Any], others: list[PendingWrite | None],
                            sizes: dict[str, Any] | None = None, who: str = "",
                            info: dict[str, Any] | None = None) -> tuple[str, str]:
    """WA-165 / WA-166: a line in a unit its material is not counted in. The API says whether that unit can be
    recorded (``GET /materials/{id}/unit-check``, the decision saving makes). Returns ``(problem, note)``:

    - it can (the stock unit, or the company knows the size), or a size for it waits in the list: ("", " (= 60 bags)")
      -- the note goes on the ready line, so a wrong size is seen before Save;
    - the person told their own size before (``sizes``: they may not set one for the company): the code converts
      the line itself into the stock unit, their words kept in its notes: ("", note);
    - no size is known: WA-197, the line is still held (never a blocker), with " (1 Loads = how many Bags?)" on it, and this
      is what to tell the model: ask the size once; Save without an answer holds the line for the admin;
    - the API cannot tell: ("", ""), and its own check decides at Save."""
    material_id, unit_id = str(body.get("material_id") or ""), str(body.get("unit_id") or "")
    if not (is_uuid(material_id) and is_uuid(unit_id)):
        return "", ""
    try:
        response = await client.call("GET", f"/materials/{material_id}/unit-check", params={"unit_id": unit_id})
    except Exception:  # noqa: BLE001
        return "", ""
    found = response.body if response.ok and isinstance(response.body, dict) else {}
    if not found:
        return "", ""
    material, stock, said = found.get("material"), found.get("stock_unit_name"), found.get("unit_name")
    quantity = _decimal(body.get("quantity"))
    if found.get("unit") == found.get("stock_unit"):
        return "", ""
    size = next((z for e in others if (z := _size_waiting(e, material_id, unit_id)) is not None), None)
    if size is None and found.get("fits"):
        size = _decimal(found.get("one_unit_equals"))
    if size is not None:
        return "", f" (= {_amount(quantity * size)} {stock})" if quantity else ""
    own = _decimal((sizes or {}).get(size_key(material_id, unit_id)))
    if own is not None and found.get("stock_unit_id"):
        # Converted here, as the person said it: the API records the stock unit; their words stay in the notes.
        reported = f"reported as {_amount(quantity) if quantity else ''} {said} (1 {said} = {_amount(own)} {stock}" + (
            f", as {who} said)" if who else ")")
        if quantity:
            body["quantity"] = float(quantity * own)
        if _decimal(body.get("unit_cost")):
            body["unit_cost"] = float((_decimal(body["unit_cost"]) / own).quantize(Decimal("0.01")))  # type: ignore[operator]
        body["unit_id"] = str(found["stock_unit_id"])
        body["notes"] = f"{body['notes'].strip()} ({reported})" if str(body.get("notes") or "").strip() else reported
        return "", f" (= {_amount(quantity * own)} {stock})" if quantity else ""
    sides = size_sides(found)  # [232]: asked bigger unit first, decided here, never by the model
    if info is not None:
        info.update(sides, stock_unit_id=str(found.get("stock_unit_id") or ""), quantity=float(quantity or 0))
    big, small = sides["big"], sides["small"]
    return (f" It is held, but {material} is counted in {stock} in their stock and the size of {said} against {stock} "
            f"is not known yet. The CODE asks the one question itself (\"1 {big} {material} = how many {small}?\", "
            f"bigger unit first) and shows the buttons: do NOT ask it, and do not prepare `set_unit_conversion` (the code "
            f"takes their number). Just answer the rest of the message."), f" (1 {big} = how many {small}?)"


async def stock_unit(client: ApiClient, material_id: str, others: list[PendingWrite | None]) -> tuple[str, str] | None:
    """WA-197: (id, name) of the unit ``material_id`` is counted in: a listed material's, or the one a material waiting
    to be added (``new:<name>``) will have. None when it cannot be told (the model then asks, as before)."""
    if material_id.startswith(NEW):
        adding = next((e for e in others if e is not None and e.tool == ADD_TOOL
                       and alias_key(str(e.body.get("name") or "")) == alias_key(material_id.removeprefix(NEW))), None)
        unit_id = str((adding.body if adding else {}).get("default_unit_id") or "")
    else:
        unit_id = next((str(r.get("default_unit_id") or "") for r in await catalogue(client)
                        if str(r["id"]) == material_id), "")
    if not is_uuid(unit_id):
        return None
    unit = next((u for u in await _units(client) if str(u["id"]) == unit_id), None)
    return (unit_id, str(unit.get("display_name") or unit.get("code"))) if unit else None


async def _units(client: ApiClient) -> list[dict[str, Any]]:
    try:
        response = await client.call("GET", "/materials/units-of-measure")
    except Exception:  # noqa: BLE001
        return []
    return unit_rows(response.body) if response.ok else []


async def saved_with_old_size(client: ApiClient, material_id: str, from_unit_id: str, days: int = 30) -> str:
    """[248] (5 Nov, New India: "1 load M-sand = 60 cum" saved, then to be corrected): a new size changes lines saved
    from now on, never the ones already saved with the old size ("60 cum, reported as 1 Loads"). Those receipts (last
    ``days`` days, not taken back) are named for the model, which offers to redo them with the new size in the same
    Save. "" when there are none (or they cannot be read)."""
    if not (is_uuid(material_id) and is_uuid(from_unit_id)):
        return ""
    try:
        check = await client.call("GET", f"/materials/{material_id}/unit-check", params={"unit_id": from_unit_id})
        unit = str(check.body.get("unit_name") or "") if check.ok and isinstance(check.body, dict) else ""
        since = (clock.today() - dt.timedelta(days=days)).isoformat()
        found = await client.call("GET", "/materials/inflows",
                                  params={"material_id": material_id, "date_from": since, "limit": 100})
    except Exception:  # noqa: BLE001 -- nothing named; the size itself is unchanged
        return ""
    items = found.body.get("items") if found.ok and isinstance(found.body, dict) else None
    reported = re.compile(rf"reported as\s+([\d.]+)\s+{re.escape(unit)}\b", re.IGNORECASE) if unit else None
    old = []
    for row in items or []:
        if not isinstance(row, dict) or row.get("is_reversed") or row.get("reverses_movement_id"):
            continue
        said = reported.search(str(row.get("notes") or "")) if reported else None
        if said:
            old.append(f"receipt_id {row.get('id')}: {row.get('occurred_date')}, {_amount(_decimal(row.get('quantity')))} "
                       f"{row.get('unit')} saved for {said.group(1)} {unit} (supplier {row.get('supplier') or '-'})")
    if not old:
        return ""
    return (" Already SAVED with the old size (this size does not change them): " + "; ".join(old) + ". In ONE line "
            "of your reply, in their language, say these were saved with the old size and ask whether to redo them; "
            "when they say yes, prepare `undo_receipt` for each and `record_receipt` again with the quantity in "
            f"{unit} as they reported it (same site, date and supplier), all in one Save.")


async def size_request(client: ApiClient, request_id: str) -> dict[str, Any] | None:
    """MK-02b: an open size request by its id (material, unit), or None when it cannot be read."""
    if not is_uuid(request_id):
        return None
    try:
        response = await client.call("GET", "/materials/size-requests")
    except Exception:  # noqa: BLE001 -- the Save still checks it
        return None
    items = response.body.get("items", []) if response.ok and isinstance(response.body, dict) else []
    return next((i for i in items if isinstance(i, dict) and str(i.get("id")) == request_id), None)


async def size_check(client: ApiClient, material_id: str, from_unit_id: str, size: Decimal | None,
                     said: str | None = None, size_unit_id: str | None = None) -> dict[str, str]:
    """WA-166: a size ("1 load = 60 bags") before it is held. ``{"error": ...}`` for one that cannot be right (none
    given, the material is already counted in that unit, or fewer than one piece in a load of a counted material:
    Paraclette's "1 load holobricks = 0.33 nos"); else ``{"line": "📏 1 Loads എംസാന്റ് = 60 Bags"}``, the ready line
    the code draws, so the person sees the size the company will use.

    [248] (5 Nov, New India): "one load = one truck of M-sand" was saved as "1 load M-sand = 60 cum", a size nobody
    said, for the whole company. ``said`` (their words, the conversation included): a size that is not a number in it
    is never held. And a conversion the code already knows (1 ton = 1000 kg, 1 brass = 100 cft, a cement bag = 50 kg)
    is never held or asked: the line converts by itself."""
    from mesiri.domains.materials.unit_conversion import COUNT_UNITS, built_in_per_stock_unit

    if size is None:
        return {"error": "one_unit_equals must be the number they said: how many of the stock unit are in ONE of theirs."}
    if not (is_uuid(material_id) and is_uuid(from_unit_id)):
        return {}
    try:
        response = await client.call("GET", f"/materials/{material_id}/unit-check", params={
            "unit_id": from_unit_id, "one_unit_equals": str(size),
            **({"size_unit_id": size_unit_id} if is_uuid(size_unit_id or "") else {})})
    except Exception:  # noqa: BLE001
        return {}
    found = response.body if response.ok and isinstance(response.body, dict) else {}
    if not found:
        return {}
    material, unit, stock = found.get("material"), found.get("unit_name"), found.get("stock_unit_name")
    if found.get("unit") == found.get("stock_unit"):
        return {"error": f"{material} is already counted in {stock}: no size is needed. Prepare the line in {stock}."}
    if built_in_per_stock_unit(str(found.get("unit") or ""), str(found.get("stock_unit") or ""), str(material or "")):
        return {"error": (f"The code already converts {unit} to {stock} for {material} (a standard measure). Nothing "
                          f"is prepared: never set or ask this size. Prepare the line in {unit}, as they said.")}
    if isinstance(bad := found.get("implausible"), dict):
        # MK-02b/c (live, 7 Nov): an impossible size is never held; ONE plain question. MK-02c: no unit arithmetic in
        # the words ("60 cum would be 2119 cft" read as jargon): only "far more / far less than one load usually is".
        said_unit = str(found.get("unit") or unit)
        try:
            more = Decimal(str(bad.get("said_in_usual_unit"))) > Decimal(str(bad.get("usual_high")))
        except (InvalidOperation, ValueError):
            more = True
        return {"error": (
            f"Nothing is prepared: {_amount(size)} {stock} for 1 {said_unit} of {material} is far "
            f"{'more' if more else 'less'} than 1 {said_unit} usually is ({bad.get('usual_low')} to "
            f"{bad.get('usual_high')} {bad.get('usual_unit')}). Tell them in ONE short, plain message in their "
            f"language: that it is far {'more' if more else 'less'} than one {said_unit} usually is, and ask how much "
            f"one {said_unit} is as the bill or the supplier says (they may say it in {bad.get('usual_unit')}). No "
            "conversions or calculations in your words. Their own line (if any) stays as it is: never ask them to "
            "send anything again.")}
    in_stock = _decimal(found.get("one_unit_equals_in_stock")) or size  # MK-02c: a size said in another unit
    if str(found.get("stock_unit") or "").lower() in COUNT_UNITS and in_stock < 1:
        return {"error": (f"1 {unit} of {material} cannot be less than 1 {stock}: the size is the wrong way round. "
                          f"Nothing is prepared. Ask again, in their language: how many {stock} are in 1 {unit}?")}
    if said is not None and not said_number(said, size):
        return {"error": (f"{_amount(size)} is not a size they said: never make one up (it would be used for the whole "
                          f"company). Nothing is prepared. Prepare the line in {unit} as they said, without "
                          "`set_unit_conversion`: the code holds it and asks the size beside it.")}
    if in_stock != size:  # MK-02c: shown as they said it, with what the stock counts
        return {"line": f"📏 1 {unit} {material} = {_amount(size)} {found.get('size_unit_name') or ''} "
                        f"(= {_amount(in_stock)} {stock})".replace("  ", " "), "in_stock": str(in_stock)}
    return {"line": f"📏 1 {unit} {material} = {_amount(size)} {stock}"}


async def settle_new_material_unit(client: ApiClient, body: dict[str, Any]) -> tuple[str, str]:
    """WA-166 (Paraclette, 31 Oct: "1 load TMT" made TMT a material counted in loads): a new material is counted in
    the unit its kind is counted in (TMT -> kg, M-sand -> cft, cement -> bags), not the unit of the first message;
    lines in other units convert into it. Unknown kinds keep the unit given. Returns (problem, the unit's name)."""
    from mesiri.domains.materials.unit_conversion import natural_stock_unit

    code = natural_stock_unit(str(body.get("name") or ""))
    unit = next((u for u in await _units(client) if code and str(u.get("code")).lower() == code), None)
    if unit is not None:
        body["default_unit_id"] = str(unit["id"])
        return "", str(unit.get("display_name") or code)
    if body.get("default_unit_id"):
        return await settle_unit(client, body, "default_unit_id"), ""
    return "", ""


#: [254]: units a delivery comes in that are never how a material is counted (a lorry load, a drum of a size nobody
#: said): a new material's line in one of these keeps the material's natural unit and asks the size (WA-166).
NOT_A_STOCK_UNIT = frozenset({"load", "trip", "truck", "lorry", "drum", "tin", "bucket", "bundle"})
_COUNTED_IN = re.compile(r" · counted in [^·]*?(?= · |\s*$)")


async def adopt_line_unit(client: ApiClient, body: dict[str, Any], ref: str, waiting: list[PendingWrite | None],
                          new: list[PendingWrite]) -> bool:
    """[254] (5 Nov, Adarsh: "10 bags metal" held "Add Metal · counted in Cubic Feet", and "I don't need cubic feet"
    kept it in cft): a new material is counted in the unit of its own line (bags), not a unit nobody said. The held
    add is changed in place (its unit and its card note, once). False when the line's unit is a delivery unit
    (``NOT_A_STOCK_UNIT``: WA-166's "1 load TMT"), already the material's, or unknown: then the size is asked as before."""
    name = alias_key(ref.removeprefix(NEW))
    unit_id = str(body.get("unit_id") or "")
    for entries in (new, waiting):
        for i, e in enumerate(entries):
            if e is None or e.tool != ADD_TOOL or alias_key(str(e.body.get("name") or "")) != name:
                continue
            if not is_uuid(unit_id) or str(e.body.get("default_unit_id") or "") == unit_id:
                return False
            unit = next((u for u in await _units(client) if str(u.get("id")) == unit_id), None)
            if unit is None or str(unit.get("code") or "").casefold() in NOT_A_STOCK_UNIT:
                return False
            label = str(unit.get("display_name") or unit.get("code"))
            head, mark, category = _COUNTED_IN.sub("", e.summary).rstrip().partition(CATEGORY_NOTE)
            summary = f"{head.rstrip()} · counted in {label}" + (f"{mark}{category}" if mark else "")
            entries[i] = replace(e, body={**e.body, "default_unit_id": unit_id}, summary=summary)
            return True
    return False


async def settle_new_line_unit(client: ApiClient, body: dict[str, Any], ref: str, others: list[PendingWrite | None]) -> str:
    """WA-166: a line for a material waiting to be added ([217]), in a unit the new material will not be counted in,
    with no size waiting and no fixed one. The line is held (the new material and its line stay together); this is
    what to tell the model: ask the size now, in the same reply. "" when nothing is missing."""
    from mesiri.domains.materials.unit_conversion import built_in_per_stock_unit

    name = ref.removeprefix(NEW)
    adding = next((e for e in others if e is not None and e.tool == ADD_TOOL
                   and alias_key(str(e.body.get("name") or "")) == alias_key(name)), None)
    unit_id, stock_id = str(body.get("unit_id") or ""), str((adding.body if adding else {}).get("default_unit_id") or "")
    if not (is_uuid(unit_id) and is_uuid(stock_id)) or unit_id == stock_id:
        return ""
    if any(_size_waiting(e, ref, unit_id) is not None for e in others):
        return ""
    units = {str(u["id"]): u for u in await _units(client)}
    unit, stock = units.get(unit_id), units.get(stock_id)
    if unit is None or stock is None or built_in_per_stock_unit(str(unit["code"]), str(stock["code"]), name):
        return ""
    said, counted = unit.get("display_name"), stock.get("display_name")
    return (f" {name} will be counted in {counted} (how it is counted everywhere), and how many {counted} one {said} is "
            f"is not known yet: unless a set_unit_conversion for it is prepared in this turn, ask ONE question with `ask` "
            f"now, in their language: \"1 {said} {name} = how many {counted}?\". When they answer, prepare "
            f"`set_unit_conversion` (material_id \"{ref}\", from_unit_id {unit_id}, one_unit_equals their number); "
            f"this line stays waiting and saves converted.")


MEMBER_TOOL = "add_project_member"
#: WEB-71: someone new, by name and WhatsApp number.
PERSON_TOOL = "add_person"
ALIAS_TOOL = "add_material_alias"


def moved_off_new(waiting: list[PendingWrite | None], before: str, after: str, alias_tool: Any,
                  after_name: str = "") -> dict[str, Any]:
    """WA-194: a line for a material waiting to be added (``new:<name>``) was moved to one in the list ("it's
    Paint"). With no line left on it, the new material and its settings leave the ready list (never a stray catalogue
    entry), and the word is remembered as that material's name (an ``add_material_alias`` entry), so it is matched
    next time. ``after_name``: the listed name of ``after`` ("Paint"), for the card line. Returns what to tell
    the model."""
    if not before.startswith(NEW) or after == before or after.startswith(NEW):
        return {}
    if any(e is not None and str(e.body.get("material_id") or "") == before for e in waiting):
        return {}
    name = before.removeprefix(NEW)
    dropped = [i for i, e in enumerate(waiting) if e is not None and (
        (e.tool == ADD_TOOL and alias_key(str(e.body.get("name") or "")) == alias_key(name))
        or f"/materials/{before}/" in e.path)]
    for i in dropped:
        waiting[i] = None
    out: dict[str, Any] = {"also": f"{name} is no longer added as a new material (nothing else used it)."}
    if alias_tool is not None and is_uuid(after) and not any(
            e is not None and e.tool == ALIAS_TOOL and e.path.split("/")[2] == after for e in waiting):
        waiting.append(PendingWrite(
            tool=ALIAS_TOOL, method=alias_tool.method, path=alias_tool.path.replace("{material_id}", after),
            params={}, body={"alias": name},
            summary=f"🏷️ {name} = {after_name or 'the same material'} from now on",
            idempotency_key=new_idempotency_key()))
        out["also"] += f" {name} is remembered as that material's name (on the list; saves with Save)."
    return out
PROJECT_TOOL = "create_project"
#: [252]: reply languages written in Latin letters; a card line in Malayalam or Devanagari script is sent back once.
LATIN_LANGUAGES = frozenset({"manglish", "hinglish"})
SCRIPT = re.compile(r"[\u0900-\u097f\u0d00-\u0d7f]")
#: [257]: project entries whose card line the code draws from the body (no picture card shows their values).
PROJECT_LINE_TOOLS = frozenset({PROJECT_TOOL, "update_project"})
#: The project fields a card line names, in this order, with their label.
_PROJECT_FIELDS = (("client", "client"), ("location", "location"), ("code", "code"), ("status", "status"),
                   ("description", "details"))


async def kept_description(client: ApiClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    """[257]: a project's details are added to, never replaced: the description already saved stays in front of
    what this update brings (unless the new text already holds it). Unchanged when the project can't be read."""
    try:
        current = await client.call("GET", path)
    except Exception:  # noqa: BLE001 -- the update goes as prepared
        return body
    old = str((current.body or {}).get("description") or "").strip() if current.ok and isinstance(
        current.body, dict) else ""
    new = str(body.get("description") or "").strip()
    if not old or old.casefold() in new.casefold():
        return body
    return {**body, "description": f"{old.rstrip('. ')}. {new}"}


#: [308]: the project fields that are names: each must be in the person's words or what their photo / file shows.
_NAMED_FIELDS = ("name", "client", "location")
_WORD = re.compile(r"[^\W\d_]{3,}")


async def project_now(client: ApiClient, path: str) -> dict[str, Any]:
    """[308]: the project as saved now ({} when it can't be read: every field then counts as a change)."""
    try:
        current = await client.call("GET", path)
    except Exception:  # noqa: BLE001
        return {}
    return current.body if current.ok and isinstance(current.body, dict) else {}


def without_unsaid_names(body: dict[str, Any], their_words: str,
                         current: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """[308]: ``body`` without the name fields (project name, client, location) whose words are neither in what the
    person said and sent (their messages and the reading of their photo or file) nor already the project's own; and
    the fields dropped. Only words in Latin letters are checked: a name said in Malayalam or Hindi script is kept
    (translated to English by the code, it can't be found in their words)."""
    said = {w.casefold() for w in _WORD.findall(their_words or "")}
    if SCRIPT.search(their_words or ""):
        return body, []
    out, dropped = dict(body), []
    for key in _NAMED_FIELDS:
        value = str(body.get(key) or "").strip()
        if not value or value.casefold() == str(current.get(key) or "").strip().casefold():
            continue
        if any(w.casefold() not in said for w in _WORD.findall(value)):
            out.pop(key, None)
            dropped.append(f'{key} "{value}"')
    return out, dropped


def project_changes(body: dict[str, Any], current: dict[str, Any]) -> bool:
    """[308]: whether an update changes anything of the project as saved (a name the same as now is no change)."""
    for key, value in body.items():
        if key in ("project_id", "id") or value in (None, ""):
            continue
        if not current or str(value).strip().casefold() != str(current.get(key) or "").strip().casefold():
            return True
    return False


def project_line(tool: str, body: dict[str, Any], places: Places | None, path: str = "") -> str:
    """[257]: "New project *Supermarket Kerala*: client Supermarket; location Kerala; details ..." or
    "*Supermarket Kerala*: client Day to Day Supermarket", from the body only: what Save will store, nothing else.
    Empty when the body has nothing to show (the model's line then stays)."""
    parts = []
    for key, label in _PROJECT_FIELDS:
        value = re.sub(r"\s+", " ", str(body.get(key) or "")).strip()
        if value:
            parts.append(f"{label} {value[:80] + '…' if len(value) > 80 else value}")
    if tool == PROJECT_TOOL:
        named = str(body.get("name") or "").strip()
        return f"New project *{named}*" + (f": {'; '.join(parts)}" if parts else "") if named else ""
    current = ""
    project_id = str(body.get("project_id") or path.rstrip("/").rsplit("/", 1)[-1])
    for pid, pname in (places.projects if places else ()):
        if pid == project_id:
            current = pname
    renamed = str(body.get("name") or "").strip()
    if renamed and renamed != current:
        parts.insert(0, f"name {renamed}")
    if not parts:
        return ""
    return f"*{current or 'Project'}*: {'; '.join(parts)}"


#: [264] Writes that send something out (not a record): their card line is drawn by the code.
SEND_LINE_TOOLS = frozenset({"send_dpr"})


def send_line(path: str, places: Places | None, language: str | None) -> str:
    """[264]: "📤 Today's report for *Green Villa*" in their language, from the project in the send's path.
    Empty when the project is not one of theirs (the model's line then stays)."""
    from runtime.agent.wording import say

    m = re.search(r"/projects/([^/]+)/send", path or "")
    name = next((pname for pid, pname in (places.projects if places else ()) if m and pid == m.group(1)), "")
    return say("api.send_line", language or "english", project=name) if name else ""


def twin_ids(name: str, places: Places | None) -> list[str]:
    """[221]: the ids of the person's projects called ``name`` (case and spacing aside), in their list's order."""
    key = " ".join(name.casefold().split())
    return [pid for pid, pname in (places.projects if places else ()) if " ".join(pname.casefold().split()) == key]


async def _records(client: ApiClient, project_id: str) -> int | None:
    """[221]: how many records a project has (its timeline's total), or None when it can't be read."""
    try:
        response = await client.call("GET", "/timeline", params={"project_id": project_id, "limit": 1})
    except Exception:  # noqa: BLE001
        return None
    body = response.body if response.ok and isinstance(response.body, dict) else {}
    total = body.get("total")
    return int(total) if isinstance(total, int) else None


async def tidy_twins(client: ApiClient, name: str, places: Places | None,
                     language: str | None) -> tuple[str, list[PendingWrite]]:
    """[221]: the person's projects called ``name``, listed ("1. Rana Mart · 2 sites · 14 records"), and the empty
    copies held for archiving (the dashboard's own status, through update_project): Save tidies them, nothing is
    deleted. When more than one copy has records, nothing is held: they say which to keep. A copy whose records
    can't be read counts as having some (never archived on a guess)."""
    import asyncio

    from runtime.agent.wording import say

    lang = language or "english"
    twins = [(pid, pname) for pid, pname in (places.projects if places else ()) if pid in twin_ids(name, places)]
    counts = await asyncio.gather(*(_records(client, pid) for pid, _ in twins))
    sites = {pid: sum(1 for s in (places.sites if places else ()) if s[2] == pid) for pid, _ in twins}
    lines = [say("api.twin_line", lang, number=str(i), name=pname, sites=str(sites[pid]),
                 records="—" if n is None else str(n)) for i, ((pid, pname), n) in enumerate(zip(twins, counts, strict=True), 1)]
    head = say("api.project_twins_found", lang, name=twins[0][1] if twins else name, count=str(len(twins)))
    used = [i for i, n in enumerate(counts) if n != 0]
    if len(used) > 1:
        return "\n".join([head, *lines, "", say("api.project_twins_pick", lang)]), []
    keep = used[0] if used else 0
    archive = [PendingWrite(tool="update_project", method="PUT", path=f"/projects/{pid}", params={},
                            body={"status": "archived"},
                            summary=say("api.twin_archive", lang, number=str(i), name=pname),
                            idempotency_key=new_idempotency_key())
               for i, (pid, pname) in enumerate(twins, 1) if i - 1 != keep]
    tail = say("api.project_twins_archive", lang, number=str(keep + 1))
    return "\n".join([head, *lines, "", tail]), archive


def _project_exists(twins: list[str], language: str | None) -> str:
    """[219]: "Rana Mart already exists ✅", and when there are several, that they can tidy them up on the dashboard."""
    from runtime.agent.wording import say

    lang = language or "english"
    line = say("api.project_exists", lang, name=twins[0])
    return f"{line} {say('api.project_twins', lang, count=str(len(twins)))}" if len(twins) > 1 else line


async def settle_member(client: ApiClient, path: str, body: dict[str, Any]) -> tuple[str, list[str]]:
    """[207]: make ``body["userId"]`` the id of a person already in the company (the model passes the name
    they said) and ``body["role"]`` a role code ("site engineer" -> SITE_ENGINEER, classic's own role words).
    Never creates a person. Returns ("", []) when settled, else what to tell the model and the buttons to show
    (the closest names, when more than one person could be meant). The API decides who may add (admin or
    this project's manager) and which role they may give."""
    from runtime.entity_resolution.name_matching import NamedCandidate, resolve_name_hint
    from workflows.entities import Ambiguous, Resolved
    from workflows.role_words import normalize_role

    body["role"] = normalize_role(body.get("role"))
    response = await client.call("GET", path.removesuffix("/members") + "/member-candidates")
    if not response.ok:
        return f"refused: {_detail(response.body)}. Tell them plainly; do not prepare it.", []
    people = [NamedCandidate(entity_id=str(p.get("userId")), display_name=str(p.get("fullName") or ""))
              for p in response.body if isinstance(p, dict)] if isinstance(response.body, list) else []
    said = str(body.get("userId") or "").strip()
    if any(p.entity_id == said for p in people):
        return "", []
    outcome = resolve_name_hint(said, people)
    if isinstance(outcome, Ambiguous) and len(outcome.candidates) == 1 and said.casefold() in (
            outcome.candidates[0].display_name.casefold().split()):
        outcome = Resolved(entity_id=outcome.candidates[0].entity_id, display_name=outcome.candidates[0].display_name)
    if isinstance(outcome, Resolved):
        body["userId"] = outcome.entity_id
        return "", []
    if isinstance(outcome, Ambiguous):
        names = [c.display_name for c in outcome.candidates]
        return (f"{said!r} could be: {', '.join(names)}. Ask which one with `ask`, those names as options; "
                "nothing is prepared yet.", [n[:20] for n in names[:3]])
    return (f"no one called {said!r} is in the company. If they gave a WhatsApp number, prepare `add_person` "
            "with the name, that number, the role and the project instead; else ask for their number in one short "
            "question. Do not prepare add_project_member.", [])


UNIT_UNSETTLED = "unit_id is not a valid active unit"
#: Writes that change how other entries are read; saved first in one Save (after a new material, [217]).
SETTINGS_FIRST = frozenset({"set_unit_conversion", ALIAS_TOOL, UPDATE_MATERIAL_TOOL})
#: The name of the Save button, as every reply about a ready list says it (any language).
SAVE_WORD = "save"
#: WA-155: a reply that says the team (or "our team", in Malayalam / Hindi script too) was told / will look at it.
_TEAM = re.compile(r"\b(?:team|teamine|teamil|teaminu)\b|ടീ[മം]|टीम", re.IGNORECASE)
_TOLD = re.compile(r"\b(?:told|tell|inform\w*|pass\w*|forward\w*|report\w*|notif\w*|looking|look into|fix|ariyich\w*|"
                   r"paranj\w*|bata\w*|bhej\w*)\b|അറിയിച്ച|പറഞ്ഞ|बता|भेज", re.IGNORECASE)


def claims_team(text: str | None) -> bool:
    """The reply says the team was told (or is on it)."""
    return bool(text) and bool(_TEAM.search(text)) and bool(_TOLD.search(text))


def told(calls: list[Any]) -> bool:
    return any(getattr(c, "name", None) == TELL_THE_TEAM for c in calls)


def hint_reads(names: list[str]) -> str:
    """[247] ", a read tool exists: a, b" for the corrective retries; nothing when no tool matched."""
    return f". A read tool exists for this: {', '.join(names[:6])}" if names else ""


async def unit_in_line(client: ApiClient, line: str) -> str:
    """WA-280: the id of the ONE unit a card line names in its words ("50 bags cement" -> bags), or "" (none, or two)."""
    try:
        response = await client.call("GET", "/materials/units-of-measure")
    except Exception:  # noqa: BLE001
        return ""
    units = unit_rows(response.body) if response.ok else []
    found = {str(u["id"]) for word in re.findall(r"[^\W\d_]+", line) if (u := resolve_unit(units, word)) is not None}
    return next(iter(found)) if len(found) == 1 else ""


async def unit_from_summary(client: ApiClient, entry: PendingWrite) -> str:
    """A held line whose unit id cannot be settled (the model wrote something else) still says its
    unit in its words ("10 TMT steel bars"): try each word through the same resolver. "" = settled."""
    try:
        response = await client.call("GET", "/materials/units-of-measure")
    except Exception:  # noqa: BLE001
        return "no units"
    units = unit_rows(response.body) if response.ok else []
    for word in re.findall(r"[^\W\d_]+", entry.summary or ""):
        unit = resolve_unit(units, word)
        if unit is not None:
            entry.body["unit_id"] = str(unit["id"])
            return ""
    return "no unit in the words"


async def unit_buttons(client: ApiClient) -> list[str]:
    """Up to three unit buttons (nos / kg / tons first) for a unit the code could not settle, so the
    person taps one before Save instead of meeting a refusal after it."""
    try:
        response = await client.call("GET", "/materials/units-of-measure")
        units = unit_rows(response.body) if response.ok else []
    except Exception:  # noqa: BLE001
        return []
    codes = [str(u.get("code") or u.get("display_name")) for u in units]
    first = [c for want in ("nos", "kg", "tons") for c in codes if c.casefold() == want]
    return (first + [c for c in codes if c not in first])[:3]


async def confirm(client: ApiClient, pending: list[PendingWrite], names: tuple[str, ...] = ()) -> list[WriteResult]:
    """Send the held entries to the API, in order: a new material first, then settings (a unit conversion, an
    alias: often prepared after the lines they let through), then the rest ([217]). A line naming a new material
    (``new:<name>``) gets its id once it is saved; if adding it failed, the line says so and stays waiting. The
    API's own checks (access, validation, stock guard) decide; a refusal comes back as-is. Results come back in the
    order given."""
    def rank(i: int) -> int:
        # [277]: a new project too comes before the lines that go on it.
        return 0 if pending[i].tool in (ADD_TOOL, PROJECT_TOOL) else 1 if pending[i].tool in SETTINGS_FIRST else 2

    created: dict[str, str] = {}  # the new material's name (alias_key) -> its id
    projects_made: dict[str, str] = {}  # [277]: a project made by this Save, by name -> its id
    sites_made: dict[str, str | None] = {}  # [265]: project id -> the site Save found or added for it
    done: dict[int, WriteResult] = {}
    for i in sorted(range(len(pending)), key=rank):
        entry = pending[i]
        ref = _new_ref(entry)
        if ref is not None:
            material_id = created.get(alias_key(ref.removeprefix(NEW)))
            if material_id is None:
                done[i] = WriteResult(entry, 424, {"detail": f"{ref.removeprefix(NEW)} is not in the material list "
                                                             "yet (adding it did not save)"})
                continue
            entry = _with_material(entry, ref, material_id)
        if (project_ref := _project_ref(entry)) is not None:
            made_id = projects_made.get(" ".join(project_ref.removeprefix(NEW_PROJECT).casefold().split()))
            if made_id is None:
                done[i] = WriteResult(entry, 424, {"detail": f"the project {project_ref.removeprefix(NEW_PROJECT)} "
                                                             "was not created, so this was not saved"})
                continue
            entry = _with_project(entry, project_ref, made_id)
        if (site_ref := _site_ref(entry)) is not None:
            project_id = site_ref.removeprefix(SITE_OF)
            if project_id not in sites_made:
                sites_made[project_id] = await site_for_project(client, project_id)
            if sites_made[project_id] is None:
                done[i] = WriteResult(entry, 424, {"detail": "the project has no site yet, and adding one did not work"})
                continue
            entry = _with_site(entry, site_ref, str(sites_made[project_id]))
        done[i] = await _confirm_one(client, entry, names)
        if entry.tool == PROJECT_TOOL and done[i].ok and isinstance(done[i].body, dict) and done[i].body.get("id"):
            # [265]: a project made on WhatsApp gets its first site, named as it, so updates can go to it at once.
            pid = str(done[i].body["id"])
            sites_made[pid] = await site_for_project(client, pid, str(done[i].body.get("name") or entry.body.get("name") or ""))
            projects_made[" ".join(str(entry.body.get("name") or "").casefold().split())] = pid
        if entry.tool == ADD_TOOL and (existing := _already_there(done[i])):
            # [246]: added elsewhere while the card waited (the dashboard, another message): the material is in the
            # list, so the add counts as done and its lines go on the one already there, never refused with it.
            done[i] = WriteResult(done[i].pending, 200, {"id": existing, "already_listed": True})
        if entry.tool == ADD_TOOL and done[i].ok and isinstance(done[i].body, dict) and done[i].body.get("id"):
            created[alias_key(str(entry.body.get("name") or ""))] = str(done[i].body["id"])
    return [done[i] for i in range(len(pending))]


def _already_there(result: WriteResult) -> str:
    """[246]: the id of the material an add found already listed (the API's 409 carries it), or ""."""
    body = result.body if isinstance(result.body, dict) else {}
    return str(body.get("existing_id") or "") if result.status == 409 else ""


def _new_ref(entry: PendingWrite) -> str | None:
    if entry.tool == ADD_TOOL:
        return None
    value = str(entry.body.get("material_id") or "")
    if value.startswith(NEW):
        return value
    m = re.match(r"^/materials/(new:[^/]+)", entry.path or "")
    return m.group(1) if m else None


def _with_material(entry: PendingWrite, ref: str, material_id: str) -> PendingWrite:
    body = {**entry.body, "material_id": material_id} if entry.body.get("material_id") == ref else entry.body
    return PendingWrite(tool=entry.tool, method=entry.method, path=entry.path.replace(ref, material_id),
                        params=entry.params, body=body, summary=entry.summary, idempotency_key=entry.idempotency_key)


def _project_ref(entry: PendingWrite) -> str | None:
    """[277]: ``new-project:<name>`` when the entry goes on a project the same Save creates."""
    for value in (str(entry.body.get("project_id") or ""), str(entry.body.get("site_id") or "").removeprefix(SITE_OF)):
        if value.startswith(NEW_PROJECT):
            return value
    m = re.search(rf"({re.escape(NEW_PROJECT)}[^/]+)", entry.path or "")
    return m.group(1) if m else None


def _with_project(entry: PendingWrite, ref: str, project_id: str) -> PendingWrite:
    body = {k: (v.replace(ref, project_id) if isinstance(v, str) and ref in v else v) for k, v in entry.body.items()}
    return replace(entry, path=entry.path.replace(ref, project_id), body=body)


def _with_site(entry: PendingWrite, ref: str, site_id: str) -> PendingWrite:
    body = {**entry.body, "site_id": site_id} if entry.body.get("site_id") == ref else entry.body
    return replace(entry, path=entry.path.replace(ref, site_id), body=body)


def _place_names(places: Places | None) -> tuple[str, ...]:
    if places is None:
        return ()
    return tuple(n for _, n in places.projects) + tuple(n for _, n, _ in places.sites)


async def _confirm_one(client: ApiClient, entry: PendingWrite, names: tuple[str, ...] = ()) -> WriteResult:
    # [233]: a line held before the fill existed gets it now (same rule as when it is held).
    filled = fill_body(entry.tool, entry.body, entry.summary, names)
    if filled is not entry.body:
        entry = replace(entry, body=filled)
    if "unit_id" in entry.body:  # an entry held before this check, or an id gone stale
        problem = await settle_unit(client, entry.body)
        if problem:
            problem = await unit_from_summary(client, entry)  # "10 TMT steel bars": bars -> nos
        if problem:
            return WriteResult(entry, 422, {"detail": UNIT_UNSETTLED})
    response = await client.call(entry.method, entry.path, params=entry.params, json=entry.body,
                                 idempotency_key=entry.idempotency_key)
    if response.status == 422 and NARRATIVE_REFUSAL.search(_detail(response.body)):
        # [233]: the refusal names a field the code can fill: fill it and try once more in the same Save.
        retry = fill_body(entry.tool, {k: v for k, v in entry.body.items() if k != "narrative"}, entry.summary, names)
        if retry.get("narrative"):
            entry = replace(entry, body=retry, idempotency_key=new_idempotency_key())
            response = await client.call(entry.method, entry.path, params=entry.params, json=entry.body,
                                         idempotency_key=entry.idempotency_key)
    if response.status == 422 and entry.body.get("category_id") and CATEGORY_REFUSAL in _detail(response.body):
        # PRC-02: the category was switched off (or removed) while the line waited: the material is saved without it,
        # never refused with the delivery that waits on it. The card said the category; the result line says it did not.
        entry = replace(entry, body={k: v for k, v in entry.body.items() if k != "category_id"},
                        summary=without_category_note(entry.summary), idempotency_key=new_idempotency_key())
        response = await client.call(entry.method, entry.path, params=entry.params, json=entry.body,
                                     idempotency_key=entry.idempotency_key)
    if not response.ok and is_stock_unit_refusal(_detail(response.body)):
        return await _held_for_size(client, entry) or WriteResult(entry, response.status, response.body)
    return WriteResult(entry, response.status, response.body)


#: PRC-02: the API's refusal of a category that is not (or no longer) one of the company's switched-on ones
#: (``materials/router.py`` ``_require_category``).
CATEGORY_REFUSAL = "category_id is not one of this company's categories"


#: WA-197: the result of a line held for the admin's size (``WriteResult.body``): saved by itself when they answer.
HELD_FOR_SIZE = "held_for_size"


async def _held_for_size(client: ApiClient, entry: PendingWrite) -> WriteResult | None:
    """WA-197: Save on a line whose size nobody gave holds it for the company's admin (the WA-168 size request: asked
    once a day, it saves by itself when they answer), instead of refusing it and waiting on the person. None when the
    hold itself failed (the refusal then stands, and the line stays waiting)."""
    material_id, unit_id = str(entry.body.get("material_id") or ""), str(entry.body.get("unit_id") or "")
    if not (is_uuid(material_id) and is_uuid(unit_id)):
        return None
    try:
        response = await client.call("POST", "/materials/size-requests", json={
            "material_id": material_id, "from_unit_id": unit_id, "line_path": entry.path, "line_body": entry.body,
            "line_summary": SIZE_UNKNOWN.sub("", entry.summary), "line_key": entry.idempotency_key})
    except Exception:  # noqa: BLE001
        return None
    if not response.ok:
        return None
    return WriteResult(entry, 202, {HELD_FOR_SIZE: True})
