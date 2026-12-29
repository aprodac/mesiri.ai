"""AIC-06: one path for every record an AI app writes: check it, keep it as an entry, then save it now or on Accept.

``submit`` (from ``/mcp``) checks the entry against the person's words and the company's lists, writes one
``ai_app_entries`` row, and then:

- the person may check this kind themselves (a project manager's delivery): saved at once, state ``saved``;
- the company setting is ``count``: saved at once, state ``unchecked``;
- the setting is ``hold`` (the default): nothing is saved, state ``pending``.

``accept`` makes the held call exactly as it was sent, through the API as the person who sent it, so their own role,
project and company rules decide then too. The entry's id is the idempotency key, and only one Accept can claim it.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import json
import logging
import re
import uuid
from datetime import date, timedelta
from typing import Any

from ai_connector import oauth
from mesiri.domains.ai_entries import rules, store

_log = logging.getLogger(__name__)

SAID, ANOTHER = "said", "is_another"
#: Arguments the connector adds to a write tool: evidence for the reviewer, and the way past "you sent this already".
EXTRA_ARGS: dict[str, Any] = {
    SAID: {"type": "string", "description": "The person's own words for this entry, exactly as they wrote or said them, "
                                            "in their language. Never rewritten. The person who checks it reads this."},
    ANOTHER: {"type": "boolean", "description": "True only when the person said this is a separate one, after Mesiri "
                                                "answered that the same (or a very similar) one is already there."},
}

#: Optional date fields: filled with the company's today, so an entry accepted tomorrow keeps the day it was sent.
_DAY_FIELDS = ("occurred_date", "activity_date", "given_on", "paid_on", "paid_date", "received_on", "measured_on",
               "returned_on", "settled_on")
_DAY_TOOLS = {"move_machine": "date", "off_hire_machine": "date"}

_WORDS = {
    "occurred_date": "Day", "activity_date": "Day", "given_on": "Day", "paid_on": "Day", "paid_date": "Day",
    "received_on": "Day", "measured_on": "Day", "returned_on": "Day", "settled_on": "Day", "date": "Day",
    "movement_reason": "Type", "work_type": "Work", "narrative": "Details", "work_item": "For", "vendor_text": "Supplier",
    "vendor_name": "Supplier", "category_text": "Category", "unit_cost": "Rate", "total_cost": "Total",
    "issue_type": "Problem", "delay_duration_minutes": "Delay (minutes)", "gst_percent": "GST %", "reason_note": "Reason",
    "paid_from_own_pocket": "Paid from own pocket", "allow_negative": "More than the stock", "resolution_notes": "Fixed by",
}
#: What a person calls each entry; anything else is its tool's name in words.
_TITLES = {
    "record_receipt": "Delivery", "record_usage": "Material used", "record_transfer": "Material moved",
    "record_attendance": "Attendance", "record_work": "Work done", "report_issue": "Problem",
    "record_expense": "Expense", "log_machines": "Machine hours", "correct_work": "Work corrected",
    "undo_receipt": "Delivery corrected", "undo_usage": "Material used, corrected", "undo_transfer": "Move corrected",
    "undo_expense": "Expense taken back", "resolve_issue": "Problem closed", "set_site_conditions": "Site conditions",
    "return_to_supplier": "Return to supplier", "measure_work": "Work measured", "place_order": "Order",
    "record_subcontract_bill": "Subcontractor bill", "give_labour_advance": "Labour advance", "add_material": "New material",
}
_MONEY_FIELDS = {"amount", "unit_cost", "total_cost", "rate", "tax_amount", "daily_wage", "advance_agreed"}

STATUS = {  # state -> (words, tone)
    rules.PENDING: ("Waiting to be accepted", "wait"),
    rules.SAVING: ("Being saved", "wait"),
    rules.UNCHECKED: ("Saved, not checked yet", "wait"),
    rules.ACCEPTED: ("Accepted", "ok"),
    rules.SAVED: ("Saved", "ok"),
    rules.SENT_BACK: ("Sent back", "bad"),
    rules.WITHDRAWN: ("Withdrawn", "off"),
    rules.REFUSED: ("Not saved", "bad"),
}


class Refused(Exception):
    """An entry that cannot be taken, with words the AI app can act on."""


# -- what the entry says ------------------------------------------------------------------------------------------
def _plain(value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).replace("_", " ").capitalize() if isinstance(value, str) and value.isupper() and len(value) > 3 \
        else str(value)


def _label(field: str) -> str:
    return _WORDS.get(field) or field.removesuffix("_id").replace("_", " ").capitalize()


def _value(field: str, value: Any) -> str:
    if field in _MONEY_FIELDS:
        return f"₹{_rupees(value)}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
        try:
            day = date.fromisoformat(str(value))
        except ValueError:
            return str(value)
        return f"{day.day} {day:%b %Y}"
    return _plain(value)


def _rupees(value: Any) -> str:
    """1250000 -> 12,50,000 (the way site people read money)."""
    try:
        whole, _, part = f"{float(value):.2f}".partition(".")
    except (TypeError, ValueError):
        return str(value)
    sign, whole = ("-", whole[1:]) if whole.startswith("-") else ("", whole)
    head, tail = whole[:-3], whole[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return sign + (f"{head},{tail}" if head else tail) + ("" if part == "00" else f".{part}")


def _row_words(row: dict[str, Any], names: dict[str, str]) -> tuple[str, str]:
    """One line of a list (a trade and its headcount, a material and its quantity) as (what, how much)."""
    head = next((str(row[k]) for k in ("worker_name", "trade", "name", "description", "item", "material", "text")
                 if row.get(k)), None)
    head = head or next((names[str(v)] for k, v in row.items() if k.endswith("_id") and k != "unit_id" and str(v) in names),
                        "Line")
    rest = []
    for k, v in row.items():
        if v in (None, "", [], False) or str(v) == head:
            continue
        if k == "headcount":
            rest.insert(0, _plain(v))
        elif k == "quantity":
            rest.insert(0, f"{_plain(v)} {names.get(str(row.get('unit_id')), row.get('unit') or '')}".strip())
        elif k.endswith("_id") or k == "unit" or isinstance(v, (dict, list)):
            continue
        else:
            rest.append(f"{_label(k).lower()} {_value(k, v)}")
    return head, ", ".join(rest) or "1"


async def describe(conn: Any, org: uuid.UUID, body: dict[str, Any], ids: dict[str, Any]) -> list[dict[str, Any]]:
    """The entry in words, from the company's own lists and never from the AI app's summary."""
    names: dict[str, str] = {}
    words: dict[str, str] = {}

    async def learn(field: str, value: Any) -> None:
        found = await store.name_of(conn, org, field, value)
        if found:
            words[field], names[str(value)] = found

    for field, value in {**ids, **body}.items():
        await learn(field, value)
        for row in value if isinstance(value, list) else []:
            for k, v in row.items() if isinstance(row, dict) else ():
                await learn(k, v)
    lines: list[dict[str, Any]] = []
    about = await store.record_words(conn, org, ids)
    if about:
        lines.append({"label": "Record", "value": about})
    for field, value in {**{k: v for k, v in ids.items() if k not in body}, **body}.items():
        if value in (None, "", [], {}) or value is False or field in ("project_id", "site_id", "unit_id", "currency"):
            continue
        if str(value) in names:
            lines.append({"label": words[field], "value": names[str(value)]})
        elif field == "quantity":
            lines.append({"label": "Quantity", "value": f"{_plain(value)} {names.get(str(body.get('unit_id')), '')}".strip()})
        elif isinstance(value, list):
            for row in value:
                what, much = _row_words(row, names) if isinstance(row, dict) else (_label(field), _plain(row))
                lines.append({"label": what, "value": much, "row": True})
        elif isinstance(value, dict) or store.as_uuid(value):
            continue
        else:
            lines.append({"label": _label(field), "value": _value(field, value)})
    order = {"Record": 0, "Material": 1, "Quantity": 2, "Work": 2, "Problem": 2, "Amount": 2, "Supplier": 3, "Day": 9}
    lines.sort(key=lambda ln: order.get(ln["label"], 5))
    return lines[:40]


# -- checks -------------------------------------------------------------------------------------------------------
def _norm(text: Any) -> str:
    return re.sub(r"[^\w]+", " ", str(text or "").casefold()).strip()


def near(name: Any, known: list[str]) -> str | None:
    """A name already in the list that is nearly this one ("Malabar Trader" / "Malabar Traders"); None when it is
    there exactly or nothing is close."""
    wanted = _norm(name)
    if not wanted or any(_norm(k) == wanted for k in known):
        return None
    best = max(((difflib.SequenceMatcher(None, wanted, _norm(k)).ratio(), k) for k in known), default=(0.0, ""))
    return best[1] if best[0] >= 0.82 else None


def numbers_not_said(said: str, body: dict[str, Any]) -> list[str]:
    """Amounts in the entry that the person's words do not carry, as a figure or as a word ("aaru" = 6)."""
    from agent_api import agent

    wanted = agent.entry_numbers(body)
    for field in ("amount", "unit_cost", "total_cost"):
        try:
            wanted.append(float(body[field]))
        except (KeyError, TypeError, ValueError):
            pass
    plain = re.sub(r"(?<=\d),(?=\d)", "", said)
    have = {value for _, value in agent.said_words(plain)}
    out = []
    for n in dict.fromkeys(wanted):
        if n in have or agent.said_number(plain, n) or (n == 1 and agent._ONE_SAID.search(plain)):
            continue
        out.append(f"{n:g}")
    return out


async def check(conn: Any, org: uuid.UUID, tool: str, body: dict[str, Any], said: str, another: bool) -> list[str]:
    """What the reviewer should look at twice. ``Refused`` for what must not be taken at all: a figure worked out by
    the model, a material that is already in the list under a near name."""
    from agent_api import agent

    plain = re.sub(r"(?<=\d),(?=\d)", "", said)
    if agent.worked_out(plain, body):
        raise Refused("Not taken: the quantity is worked out, not said. Use the number and the unit the person said, "
                      "or ask them.")
    if tool == "add_material" and not another:
        close = near(body.get("name"), await store.names_in(conn, org, "material"))
        if close:
            raise Refused(f"Not taken: the list already has “{close}”. Ask the person if it is the same. If it is, use "
                          f"that one; if they say it is different, send it again with {ANOTHER} true.")
    flags = []
    missing = numbers_not_said(said, body) if said else []
    if missing:
        flags.append(f"{', '.join(missing)} is not in their words")
    if not said and agent.entry_numbers(body):
        flags.append("Their own words did not come with it")
    if said and said.isascii() and body.get("material_id"):
        found = await store.name_of(conn, org, "material_id", body["material_id"])
        called = [found[1] if found else "", *await store.aliases_of(conn, org, body["material_id"])]
        spoken = _norm(said).split()
        if not any(difflib.get_close_matches(w, spoken, n=1, cutoff=0.8) for name in called for w in _norm(name).split()
                   if len(w) > 2):
            flags.append(f"They did not say “{called[0]}”")
    supplier = body.get("supplier") or body.get("vendor_text") or body.get("vendor_name")
    if isinstance(supplier, str):
        close = near(supplier, await store.names_in(conn, org, "supplier"))
        if close:
            flags.append(f"Supplier “{supplier}” is close to “{close}”")
    return flags


def missing_or_wrong(schema: dict[str, Any], arguments: dict[str, Any]) -> str | None:
    """A held entry is only tried on Accept, so its shape is checked when it is sent."""
    props = schema.get("properties", {})
    gone = [r for r in schema.get("required", []) if arguments.get(r) in (None, "", [])]
    if gone:
        return f"Missing {', '.join(gone)}."
    for name, value in arguments.items():
        want = props.get(name) or {}
        if value is None:
            continue
        if want.get("enum") and value not in want["enum"]:
            return f"{name} must be one of {', '.join(map(str, want['enum']))}."
        if want.get("type") in ("number", "integer"):
            try:
                number = float(value)
            except (TypeError, ValueError):
                return f"{name} must be a number."
            if isinstance(value, bool) or number != number or abs(number) == float("inf"):
                return f"{name} must be a number."
            if name in ("quantity", "amount") and number <= 0:
                return f"{name} must be more than 0."
        if want.get("type") == "array" and not isinstance(value, list):
            return f"{name} must be a list."
        if want.get("format") == "date" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
            return f"{name} must be a day as YYYY-MM-DD."
        if name.endswith("_id") and want.get("type") == "string" and store.as_uuid(value) is None:
            return f"{name} is not an id: look it up first."
    return None


# -- the call -----------------------------------------------------------------------------------------------------
def token_for(user_id: Any, organization_id: Any, role: Any, name: Any) -> str:
    """The person's own 5-minute token for one call, marked ``via = ai_app`` for the Activity log."""
    from mesiri.domains.identity.auth_service import create_access_token

    return create_access_token({"sub": str(user_id), "org": str(organization_id), "role": str(role),
                                "name": str(name or ""), "via": "ai_app"}, expires_delta=timedelta(minutes=5))


def record_id_of(body: Any) -> str | None:
    if not isinstance(body, dict):
        return None
    for obj in (body, *(v for v in body.values() if isinstance(v, dict))):
        for key in ("id", "expense_id", "receipt_id", "usage_id", "report_id", "activity_id", "record_id"):
            if obj.get(key):
                return str(obj[key])
    return None


async def _save(app: Any, entry: dict[str, Any], role: str) -> Any:
    """Make the entry's own API call as its person, once however often it is tried."""
    from agent_api.client import ApiClient

    body = dict(entry["body"])
    if entry["tool"] == "report_issue":
        body["occurred_at"] = entry["created_at"].isoformat()  # the day it was reported, not the day it was accepted
    client = ApiClient(token=token_for(entry["user_id"], entry["organization_id"], role, entry["person"]), app=app,
                       timeout_seconds=30.0)
    try:
        return await client.call(entry["method"], entry["path"], params=entry["params"], json=body,
                                 idempotency_key=f"ai-entry-{entry['id']}")
    finally:
        await client.close()


async def attach_photo(app: Any, db: Any, entry: dict[str, Any], role: str) -> bool:
    """A saved expense's bill, from the photo kept with its entry. False when it could not be added."""
    from agent_api.client import ApiClient

    if entry["tool"] != "record_expense" or not entry["record_id"]:
        return True
    async with db.transaction() as conn:
        found = await store.photo(conn, entry["organization_id"], entry["id"])
    if found is None:
        return True
    client = ApiClient(token=token_for(entry["user_id"], entry["organization_id"], role, entry["person"]), app=app,
                       timeout_seconds=30.0)
    try:
        response = await client.call("POST", f"/expenses/{entry['record_id']}/attachments", json={
            "data_base64": base64.b64encode(found[0]).decode(), "content_type": found[1]})
    finally:
        await client.close()
    if not response.ok:
        _log.warning("ai_entries.photo_not_added entry=%s status=%s", entry["id"], response.status)
    return response.ok


async def mode_of(conn: Any, org: uuid.UUID) -> str:
    from mesiri.domains.organizations import settings as org_settings
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )

    stored = await PostgresOrganizationSettingsRepository(conn).get(org, org_settings.AI_APP_ENTRIES)
    # Anything unreadable holds: the safe side of the two.
    return stored if stored in org_settings.AI_APP_ENTRIES_MODES else org_settings.AI_APP_ENTRIES_DEFAULT


async def submit(app: Any, db: Any, grant: dict[str, Any], tool: Any, *, schema: dict[str, Any], path: str,
                 params: dict[str, Any], body: dict[str, Any], arguments: dict[str, Any],
                 plain_error: Any) -> tuple[dict[str, Any], str]:
    """Take one entry. Answers (the entry, words for the model). ``Refused`` when nothing was kept."""
    from mesiri.application.dpr.project_day import company_today
    from mesiri.authorization.service import AuthorizationService

    org, user = uuid.UUID(str(grant["organization_id"])), uuid.UUID(str(grant["user_id"]))
    role = str(grant["role"])
    if rules.office_only(role, tool.name):
        raise Refused("Not allowed: this is for the office (the owner, finance or a project manager).")
    wrong = missing_or_wrong(schema, arguments)
    if wrong:
        raise Refused(f"Not taken: {wrong}")
    said, another = str(arguments.get(SAID) or "").strip()[:2000], arguments.get(ANOTHER) is True
    group = rules.review_group(tool.name)
    own = rules.may_review(role, group)
    ids = {p: arguments[p] for p in tool.path_params}
    about = {**ids, **params, **body}
    refused: Refused | None = None
    async with db.transaction() as conn:
        # The database turns any error raised inside a transaction into its own, so a refusal leaves by hand.
        try:
            today = (await company_today(conn, org)).isoformat()
            for field in tool.body_fields:
                if (field in _DAY_FIELDS or _DAY_TOOLS.get(tool.name) == field) and not body.get(field) \
                        and tool.method == "POST":
                    body[field] = today
            if "date" in tool.query_params and not params.get("date"):
                params["date"] = today
            auth = await AuthorizationService(conn).resolve_from_jwt(user, org, role)
            project, site = await store.place_of(conn, org, about)
            if (about.get("site_id") or about.get("project_id")) and project is None:
                raise Refused("Not found: that project or site is not in Mesiri. Look it up first (list_projects, list_sites).")
            if project is not None and not rules.in_scope(auth, project, site) and not (
                    site is None and project in auth.project_scope.project_ids):
                raise Refused("Not allowed: this person does not work on that project or site.")
            flags = await check(conn, org, tool.name, body, said, another)
            lines = await describe(conn, org, body, {**ids, **params})
            mode = "own" if own else await mode_of(conn, org)
            amount = body.get("amount") or body.get("total_cost")
            key = json.dumps([tool.method, path, params, body], sort_keys=True, default=str)
            entry, new = await store.add(conn, {
                "organization_id": org, "user_id": user, "app_name": str(grant.get("client_name") or "")[:80],
                "tool": tool.name, "title": _TITLES.get(tool.name) or tool.name.replace("_", " ").capitalize(), "method": tool.method, "path": path,
                "params": params, "body": body, "fingerprint": hashlib.sha256(key.encode()).hexdigest(),
                "project_id": project, "site_id": site, "review_group": group, "mode": mode,
                "status": rules.PENDING if mode == "hold" else rules.SAVING, "lines": lines, "said": said or None,
                "flags": flags, "amount": amount}, again=another)
        except Refused as exc:
            refused = exc
    if refused is not None:
        raise refused
    if not new:
        return entry, ("This same entry was sent moments ago, so it was not taken twice. Tell the person. If they say it "
                       f"is a separate one, send it again with {ANOTHER} true.")
    if mode == "hold":
        return entry, ("Sent for checking. It is NOT in Mesiri's records, stock or reports until someone in the office "
                       "accepts it. Say so; never say it is saved.")
    response = await _save(app, entry, role)
    if not response.ok:
        error = plain_error(response.status, response.body)
        async with db.transaction() as conn:
            await store.settle(conn, org, entry["id"], from_status=(rules.SAVING,), status=rules.REFUSED, error=error)
        raise Refused(error)
    async with db.transaction() as conn:
        await store.settle(conn, org, entry["id"], from_status=(rules.SAVING,),
                           status=rules.SAVED if own else rules.UNCHECKED, record_id=record_id_of(response.body))
        entry = await store.get(conn, org, entry["id"]) or entry
    return entry, "Saved." if own else "Saved, and counted. Someone in the office will check it."


async def accept(app: Any, db: Any, org: uuid.UUID, entry: dict[str, Any], reviewer: uuid.UUID,
                 plain_error: Any) -> tuple[bool, str | None]:
    """The reviewer's yes: a held entry is saved now; one that already counts is marked checked.
    (True, a note or None) when it is done; (False, why) when it is not."""
    async with db.transaction() as conn:
        if entry["status"] == rules.UNCHECKED:
            done = await store.settle(conn, org, entry["id"], from_status=(rules.UNCHECKED,), status=rules.ACCEPTED,
                                      decided_by=reviewer)
            return done, None if done else "Someone already decided this one."
        if not await store.claim(conn, org, entry["id"]):
            return False, "Someone already decided this one."
        person = await conn.execute(_PERSON, {"u": entry["user_id"], "o": org})
        row = person.mappings().first()

    async def back(error: str) -> tuple[bool, str]:
        async with db.transaction() as conn:
            await store.settle(conn, org, entry["id"], from_status=(rules.SAVING,), status=rules.PENDING, error=error)
        return False, error

    if row is None:
        return await back(f"{entry['person']} is no longer active in the company, so this can't be saved in their name.")
    try:
        response = await _save(app, entry, row["role"])
    except Exception:  # noqa: BLE001 -- it goes back to waiting; the same key makes another try safe
        _log.exception("ai_entries.accept_failed entry=%s", entry["id"])
        return await back("Mesiri could not save it just now. Try again.")
    if not response.ok:
        return await back(plain_error(response.status, response.body))
    record = record_id_of(response.body)
    async with db.transaction() as conn:
        await store.settle(conn, org, entry["id"], from_status=(rules.SAVING,), status=rules.ACCEPTED, record_id=record,
                           decided_by=reviewer)
    if not await attach_photo(app, db, {**entry, "record_id": record}, row["role"]):
        return True, "Saved, but its photo could not be added to the expense."
    return True, None


def _person_sql() -> Any:
    import sqlalchemy as sa

    return sa.text("SELECT role::text AS role FROM users WHERE id = :u AND organization_id = :o AND status = 'active'")


_PERSON = _person_sql()


# -- how it is shown ----------------------------------------------------------------------------------------------
def card(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry as the dashboard and the AI app's card show it. Never the raw call."""
    words, tone = STATUS[entry["status"]]
    return {
        "id": str(entry["id"]), "title": entry["title"], "tool": entry["tool"], "status": entry["status"],
        "status_words": words, "tone": tone, "counted": entry["status"] in (rules.UNCHECKED, rules.ACCEPTED, rules.SAVED)
        or (entry["status"] == rules.SENT_BACK and entry["mode"] == "count"),
        "project": entry["project_name"], "site": entry["site_name"], "person": entry["person"], "app": entry["app_name"],
        "lines": entry["lines"], "summary": rules.summary(entry["lines"]), "said": entry["said"], "flags": entry["flags"], "error": entry["error"],
        "amount": str(entry["amount"]) if entry["amount"] is not None else None, "has_photo": entry["has_photo"],
        "reason": entry["reason"], "decided_by": entry["decided_by_name"],
        "decided_at": entry["decided_at"].isoformat() if entry["decided_at"] else None,
        "sent_at": entry["created_at"].isoformat(), "url": f"{oauth.dashboard_url()}/settings/ai-apps?entry={entry['id']}",
    }


def as_text(shown: dict[str, Any]) -> str:
    """The card for a model or an app that draws nothing."""
    where = " · ".join(x for x in (shown["project"], shown["site"]) if x)
    out = [f"{shown['title']}{f' ({where})' if where else ''}: {shown['status_words']}"]
    out += [f"- {ln['label']}: {ln['value']}" for ln in shown["lines"]]
    out += [f"- Check: {f}" for f in shown["flags"]]
    if shown["reason"]:
        out.append(f"- Sent back by {shown['decided_by'] or 'the office'}: {shown['reason']}")
    return "\n".join(out)
