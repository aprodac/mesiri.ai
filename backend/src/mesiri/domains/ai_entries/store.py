"""AIC-06: the ``ai_app_entries`` table (migration 0570). Every query names the company.

Functions take a connection and never commit, as the other repositories do.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.application.dpr.project_day import local_date_sql

#: Everything but the photo's bytes.
_SELECT = f"""
    SELECT e.id, e.organization_id, e.user_id, e.app_name, e.tool, e.title, e.method, e.path, e.params, e.body,
           e.project_id, e.site_id, e.review_group, e.mode, e.status, e.lines, e.said, e.flags, e.amount, e.record_id,
           e.error, e.photo IS NOT NULL AS has_photo, e.decided_by, e.decided_at, e.reason, e.seen_at, e.created_at,
           {local_date_sql('e.created_at', 'e.organization_id')} AS created_day,
           u.full_name AS person, u.role::text AS person_role, d.full_name AS decided_by_name,
           p.name AS project_name, s.name AS site_name
      FROM ai_app_entries e
      JOIN users u ON u.id = e.user_id
      LEFT JOIN users d ON d.id = e.decided_by
      LEFT JOIN projects p ON p.id = e.project_id
      LEFT JOIN sites s ON s.id = e.site_id
"""
#: The same entry sent again within this time is the app trying twice, not a second delivery.
SAME_WITHIN = "10 minutes"
#: A save that never came back (a restart in the middle) can be tried again after this; the same idempotency key goes.
STUCK_AFTER = "2 minutes"

#: Where a record named in a path lives, to find its project and site: parameter -> table.
_RECORDS = {
    "activity_id": "activities", "issue_id": "site_issues", "receipt_id": "material_receipts",
    "usage_id": "material_usage", "expense_id": "expenses", "machine_id": "equipment", "sheet_id": "wage_sheets",
    "wo_id": "work_orders", "order_id": "purchase_orders", "rfq_id": "rfqs", "count_id": "stock_counts",
}
#: Ids shown to the reviewer by name: field -> (words, table, name column, is per company).
_NAMES = {
    "material_id": ("Material", "materials_catalog", "name", True),
    "vendor_id": ("Supplier", "vendors", "name", True),
    "worker_id": ("Worker", "workforce_workers", "name", True),
    "account_id": ("Account", "money_accounts", "name", True),
    "category_id": ("Category", "expense_categories", "name", True),
    "machine_id": ("Machine", "equipment", "name", True),
    "unit_id": ("Unit", "units_of_measure", "code", False),
    "default_unit_id": ("Unit", "units_of_measure", "code", False),
    "from_site_id": ("From site", "sites", "name", True),
    "to_site_id": ("To site", "sites", "name", True),
}


def as_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


async def _rows(conn: AsyncConnection, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(r) for r in (await conn.execute(sa.text(sql), params)).mappings()]


async def place_of(conn: AsyncConnection, org: uuid.UUID, ids: dict[str, Any]) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """(project, site) an entry is about, from its own ids: the site, the project, else the record it changes.
    Another company's id finds nothing."""
    site = as_uuid(ids.get("site_id") or ids.get("from_site_id") or ids.get("to_site_id"))
    if site:
        found = await _rows(conn, "SELECT project_id, id FROM sites WHERE id = :i AND organization_id = :o",
                            {"i": site, "o": org})
        if found:
            return found[0]["project_id"], found[0]["id"]
    project = as_uuid(ids.get("project_id"))
    if project:
        found = await _rows(conn, "SELECT id FROM projects WHERE id = :i AND organization_id = :o", {"i": project, "o": org})
        if found:
            return found[0]["id"], None
    for field, table in _RECORDS.items():
        record = as_uuid(ids.get(field))
        if record:
            found = await _rows(conn, f"SELECT project_id, site_id FROM {table} "  # noqa: S608 -- names from this file
                                      "WHERE id = :i AND organization_id = :o", {"i": record, "o": org})
            if found:
                return found[0]["project_id"], found[0]["site_id"]
    return None, None


async def name_of(conn: AsyncConnection, org: uuid.UUID, field: str, value: Any) -> tuple[str, str] | None:
    """(words, name) of an id in an entry, from the company's own lists; None when it is not one this names."""
    known, record = _NAMES.get(field), as_uuid(value)
    if known is None or record is None:
        return None
    words, table, column, per_company = known
    own = " AND organization_id = :o" if per_company else ""
    found = await _rows(conn, f"SELECT {column} AS name FROM {table} WHERE id = :i{own}",  # noqa: S608
                        {"i": record, **({"o": org} if per_company else {})})
    return (words, str(found[0]["name"])) if found else (words, "not found in Mesiri")


#: What a correction or an undo is about, in words: a reviewer never accepts "undo" of something unnamed.
_RECORD_WORDS = {
    "receipt_id": "SELECT concat_ws(' ', r.quantity::float8, u.code, m.name, 'received', r.occurred_date) AS words "
                  "FROM material_receipts r LEFT JOIN materials_catalog m ON m.id = r.material_id "
                  "LEFT JOIN units_of_measure u ON u.id = r.unit_id WHERE r.id = :i AND r.organization_id = :o",
    "usage_id": "SELECT concat_ws(' ', r.quantity::float8, u.code, m.name, 'used', r.occurred_date) AS words "
                "FROM material_usage r LEFT JOIN materials_catalog m ON m.id = r.material_id "
                "LEFT JOIN units_of_measure u ON u.id = r.unit_id WHERE r.id = :i AND r.organization_id = :o",
    "expense_id": "SELECT concat_ws(' ', '₹' || amount::float8, description, occurred_date) AS words "
                  "FROM expenses WHERE id = :i AND organization_id = :o",
    "activity_id": "SELECT concat_ws(', ', narrative, activity_date) AS words "
                   "FROM activities WHERE id = :i AND organization_id = :o",
    "issue_id": "SELECT narrative AS words FROM site_issues WHERE id = :i AND organization_id = :o",
}


async def record_words(conn: AsyncConnection, org: uuid.UUID, ids: dict[str, Any]) -> str | None:
    for field, sql in _RECORD_WORDS.items():
        record = as_uuid(ids.get(field))
        if record:
            found = await _rows(conn, sql, {"i": record, "o": org})
            return str(found[0]["words"] or "An existing record")[:200] if found else None
    return None


async def names_in(conn: AsyncConnection, org: uuid.UUID, what: str) -> list[str]:
    """The company's material or supplier names, for the near-name check."""
    table = {"material": "materials_catalog", "supplier": "vendors"}[what]
    return [r["name"] for r in await _rows(
        conn, f"SELECT name FROM {table} WHERE organization_id = :o AND name IS NOT NULL",  # noqa: S608
        {"o": org})]


async def aliases_of(conn: AsyncConnection, org: uuid.UUID, material_id: Any) -> list[str]:
    return [r["alias_text"] for r in await _rows(
        conn, "SELECT alias_text FROM material_aliases WHERE organization_id = :o AND material_id = :m",
        {"o": org, "m": as_uuid(material_id)})]


async def add(conn: AsyncConnection, row: dict[str, Any], *, again: bool = False) -> tuple[dict[str, Any], bool]:
    """Keep an entry. Answers (entry, True), or the same entry sent moments ago and False (``again``: the person
    said it is another one). The lock makes two calls at the same moment one."""
    await conn.execute(sa.text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                       {"k": f"{row['user_id']}:{row['fingerprint']}"})
    if not again:
        same = await _rows(conn, "SELECT id FROM ai_app_entries WHERE user_id = :u AND organization_id = :o "
                                 "AND fingerprint = :f AND status NOT IN ('sent_back', 'withdrawn', 'refused') "
                                 f"AND created_at > now() - interval '{SAME_WITHIN}' ORDER BY created_at DESC LIMIT 1",
                           {"u": row["user_id"], "o": row["organization_id"], "f": row["fingerprint"]})
        if same:
            found = await get(conn, row["organization_id"], same[0]["id"])
            assert found is not None
            return found, False
    new = await _rows(conn, """
        INSERT INTO ai_app_entries (organization_id, user_id, app_name, tool, title, method, path, params, body,
            fingerprint, project_id, site_id, review_group, mode, status, lines, said, flags, amount, claimed_at)
        VALUES (:organization_id, :user_id, :app_name, :tool, :title, :method, :path, CAST(:params AS jsonb),
            CAST(:body AS jsonb), :fingerprint, :project_id, :site_id, :review_group, :mode, :status,
            CAST(:lines AS jsonb), :said, CAST(:flags AS jsonb), :amount, now()) RETURNING id""",
        {**row, **{k: json.dumps(row[k], ensure_ascii=False, default=str) for k in ("params", "body", "lines", "flags")}})
    entry = await get(conn, row["organization_id"], new[0]["id"])
    assert entry is not None
    return entry, True


async def get(conn: AsyncConnection, org: uuid.UUID, entry_id: Any) -> dict[str, Any] | None:
    found = as_uuid(entry_id)
    rows = await _rows(conn, _SELECT + " WHERE e.id = :i AND e.organization_id = :o", {"i": found, "o": org}) if found else []
    return rows[0] if rows else None


async def claim(conn: AsyncConnection, org: uuid.UUID, entry_id: Any) -> bool:
    """Take a held entry to save it. Only one caller gets it, however many tap Accept at once."""
    return bool(await _rows(conn, "UPDATE ai_app_entries SET status = 'saving', claimed_at = now(), error = NULL "
                                  "WHERE id = :i AND organization_id = :o AND status = 'pending' RETURNING id",
                            {"i": as_uuid(entry_id), "o": org}))


async def settle(conn: AsyncConnection, org: uuid.UUID, entry_id: Any, *, from_status: tuple[str, ...], status: str,
                 record_id: str | None = None, error: str | None = None, decided_by: uuid.UUID | None = None,
                 reason: str | None = None) -> bool:
    """Move an entry to its next state, only from the states named: a second decision finds nothing to change."""
    return bool(await _rows(conn, """
        UPDATE ai_app_entries SET status = :s, record_id = COALESCE(:r, record_id), error = :e,
               decided_by = COALESCE(:by, decided_by), reason = COALESCE(:why, reason),
               decided_at = CASE WHEN CAST(:by AS uuid) IS NULL THEN decided_at ELSE now() END
         WHERE id = :i AND organization_id = :o AND status = ANY(:f) RETURNING id""",
        {"s": status, "r": record_id, "e": error, "by": decided_by, "why": reason, "i": as_uuid(entry_id), "o": org,
         "f": list(from_status)}))


async def seen(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID, entry_id: Any) -> bool:
    return bool(await _rows(conn, "UPDATE ai_app_entries SET seen_at = now() WHERE id = :i AND organization_id = :o "
                                  "AND user_id = :u AND status = 'sent_back' RETURNING id",
                            {"i": as_uuid(entry_id), "o": org, "u": user_id}))


async def mine(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID, limit: int = 30) -> list[dict[str, Any]]:
    return await _rows(conn, _SELECT + " WHERE e.organization_id = :o AND e.user_id = :u "
                                       "ORDER BY e.created_at DESC LIMIT :n", {"o": org, "u": user_id, "n": limit})


async def others(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID, groups: list[str],
                 statuses: tuple[str, ...], limit: int = 500) -> list[dict[str, Any]]:
    """Other people's entries of the kinds this person checks (their projects are filtered by ``rules.in_scope``)."""
    if not groups:
        return []
    # A save cut off by a restart goes back to waiting; its idempotency key keeps a second save from doubling it.
    await conn.execute(sa.text("UPDATE ai_app_entries SET status = 'pending' WHERE organization_id = :o AND mode = 'hold' "
                               f"AND status = 'saving' AND claimed_at < now() - interval '{STUCK_AFTER}'"), {"o": org})
    order = "ASC" if set(statuses) <= {"pending", "saving", "unchecked"} else "DESC"
    return await _rows(conn, _SELECT + " WHERE e.organization_id = :o AND e.user_id <> :u AND e.review_group = ANY(:g) "
                                       f"AND e.status = ANY(:s) ORDER BY e.created_at {order} LIMIT :n",
                       {"o": org, "u": user_id, "g": groups, "s": list(statuses), "n": limit})


async def sent_back_to(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID) -> list[dict[str, Any]]:
    return await _rows(conn, _SELECT + " WHERE e.organization_id = :o AND e.user_id = :u AND e.status = 'sent_back' "
                                       "AND e.seen_at IS NULL ORDER BY e.decided_at DESC LIMIT 100", {"o": org, "u": user_id})


async def set_photo(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID, entry_id: Any, data: bytes,
                    content_type: str) -> bool:
    """The person's own entry, while it is not decided."""
    return bool(await _rows(conn, "UPDATE ai_app_entries SET photo = :d, photo_type = :t WHERE id = :i "
                                  "AND organization_id = :o AND user_id = :u "
                                  "AND status IN ('pending', 'unchecked', 'saved') RETURNING id",
                            {"d": data, "t": content_type, "i": as_uuid(entry_id), "o": org, "u": user_id}))


async def photo(conn: AsyncConnection, org: uuid.UUID, entry_id: Any) -> tuple[bytes, str] | None:
    rows = await _rows(conn, "SELECT photo, photo_type FROM ai_app_entries WHERE id = :i AND organization_id = :o "
                             "AND photo IS NOT NULL", {"i": as_uuid(entry_id), "o": org})
    return (bytes(rows[0]["photo"]), str(rows[0]["photo_type"])) if rows else None
