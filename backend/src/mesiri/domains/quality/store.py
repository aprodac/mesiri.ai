"""PostgreSQL reads and writes for quality checks and cube tests (QC-01, 0572). Never commits."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.application.dpr.project_day import local_date_sql

_CHECK = f"""
SELECT c.*, {local_date_sql('c.passed_at', 'c.organization_id')} AS passed_day, p.name AS project_name, s.name AS site_name, NULLIF(concat_ws(' / ', lp.name, ln.name), '') AS place_name,
       cu.full_name AS created_by_name, pu.full_name AS passed_by_name,
       (SELECT count(*) FROM tasks t WHERE t.quality_check_id = c.id AND t.status IN ('open', 'doing', 'blocked')) AS snags_open
  FROM quality_checks c
  JOIN projects p ON p.id = c.project_id
  LEFT JOIN sites s ON s.id = c.site_id
  LEFT JOIN location_nodes ln ON ln.id = c.place_id
  LEFT JOIN location_nodes lp ON lp.id = ln.parent_id
  LEFT JOIN users cu ON cu.id = c.created_by
  LEFT JOIN users pu ON pu.id = c.passed_by
"""
_CUBE = """
SELECT c.*, p.name AS project_name, s.name AS site_name, NULLIF(concat_ws(' / ', lp.name, ln.name), '') AS place_name, cu.full_name AS created_by_name
  FROM cube_tests c
  JOIN projects p ON p.id = c.project_id
  LEFT JOIN sites s ON s.id = c.site_id
  LEFT JOIN location_nodes ln ON ln.id = c.place_id
  LEFT JOIN location_nodes lp ON lp.id = ln.parent_id
  LEFT JOIN users cu ON cu.id = c.created_by
"""


def _points(row: dict[str, Any]) -> dict[str, Any]:
    if isinstance(row["points"], str):
        row["points"] = json.loads(row["points"])
    return row


async def _listing(conn: AsyncConnection, select: str, order: str, org: uuid.UUID, project_ids: set[uuid.UUID] | None,
                   project_id: uuid.UUID | None, site_id: uuid.UUID | None) -> list[dict]:
    where, params = ["c.organization_id = :org"], {"org": org}
    if project_ids is not None:
        where.append("c.project_id = ANY(:pids)")
        params["pids"] = list(project_ids)
    for key, value in (("project_id", project_id), ("site_id", site_id)):
        if value is not None:
            where.append(f"c.{key} = :{key}")
            params[key] = value
    rows = await conn.execute(text(f"{select} WHERE {' AND '.join(where)} ORDER BY {order} LIMIT 1000"), params)
    return [dict(r) for r in rows.mappings().all()]


async def checks(conn: AsyncConnection, org: uuid.UUID, *, project_ids: set[uuid.UUID] | None,
                 project_id: uuid.UUID | None, site_id: uuid.UUID | None) -> list[dict]:
    return [_points(r) for r in await _listing(conn, _CHECK, "c.created_at DESC", org, project_ids, project_id, site_id)]


async def cubes(conn: AsyncConnection, org: uuid.UUID, *, project_ids: set[uuid.UUID] | None,
                project_id: uuid.UUID | None, site_id: uuid.UUID | None) -> list[dict]:
    return await _listing(conn, _CUBE, "c.cast_on DESC, c.created_at DESC", org, project_ids, project_id, site_id)


async def check(conn: AsyncConnection, org: uuid.UUID, check_id: uuid.UUID, *, lock: bool = False) -> dict | None:
    row = (await conn.execute(text(_CHECK + " WHERE c.id = :id AND c.organization_id = :org"
                                   + (" FOR UPDATE OF c" if lock else "")),
                              {"id": check_id, "org": org})).mappings().first()
    return _points(dict(row)) if row else None


async def cube(conn: AsyncConnection, org: uuid.UUID, cube_id: uuid.UUID) -> dict | None:
    row = (await conn.execute(text(_CUBE + " WHERE c.id = :id AND c.organization_id = :org"),
                              {"id": cube_id, "org": org})).mappings().first()
    return dict(row) if row else None


async def add_check(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, *, site_id: uuid.UUID | None,
                    place_id: uuid.UUID | None, checklist: str, title: str, points: list[dict],
                    user_id: uuid.UUID) -> uuid.UUID:
    # The project row is locked first, so two checks started at the same moment never get the same number.
    await conn.execute(text("SELECT 1 FROM projects WHERE id = :p FOR UPDATE"), {"p": project_id})
    return (await conn.execute(text(
        "INSERT INTO quality_checks (organization_id, project_id, site_id, place_id, number, checklist, title, points, "
        "created_by) VALUES (:org, :p, :s, :pl, (SELECT COALESCE(MAX(number), 0) + 1 FROM quality_checks WHERE "
        "project_id = :p), :c, :t, CAST(:points AS jsonb), :u) RETURNING id"),
        {"org": org, "p": project_id, "s": site_id, "pl": place_id, "c": checklist, "t": title,
         "points": json.dumps(points), "u": user_id})).scalar_one()


async def set_points(conn: AsyncConnection, check_id: uuid.UUID, points: list[dict]) -> None:
    await conn.execute(text("UPDATE quality_checks SET points = CAST(:points AS jsonb), updated_at = now() WHERE id = :id"),
                       {"id": check_id, "points": json.dumps(points)})


async def set_passed(conn: AsyncConnection, check_id: uuid.UUID, user_id: uuid.UUID) -> None:
    await conn.execute(text("UPDATE quality_checks SET passed_at = now(), passed_by = :u, updated_at = now() "
                            "WHERE id = :id"), {"id": check_id, "u": user_id})


async def add_cube(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, v: dict[str, Any],
                   user_id: uuid.UUID) -> uuid.UUID:
    return (await conn.execute(text(
        "INSERT INTO cube_tests (organization_id, project_id, site_id, place_id, title, grade, cast_on, created_by) "
        "VALUES (:org, :p, :site_id, :place_id, :title, :grade, :cast_on, :u) RETURNING id"),
        {"org": org, "p": project_id, "u": user_id, **v})).scalar_one()


async def set_result(conn: AsyncConnection, cube_id: uuid.UUID, age: int, strength: Any, key: str | None,
                     user_id: uuid.UUID) -> None:
    """The result at 7 or 28 days (``age`` is one of ``logic.AGES``); a report already there stays unless a new one
    comes or the result is taken off."""
    await conn.execute(text(
        f"UPDATE cube_tests SET strength_{age} = :v, updated_by = :u, updated_at = now(), "  # noqa: S608
        f"report_{age}_key = CASE WHEN CAST(:v AS numeric) IS NULL THEN NULL "
        f"ELSE COALESCE(CAST(:key AS text), report_{age}_key) END WHERE id = :id"),
        {"id": cube_id, "v": strength, "key": key, "u": user_id})


async def delete(conn: AsyncConnection, table: str, row_id: uuid.UUID) -> None:
    assert table in ("quality_checks", "cube_tests")
    await conn.execute(text(f"DELETE FROM {table} WHERE id = :id"), {"id": row_id})  # noqa: S608


async def cubes_due(conn: AsyncConnection, org: uuid.UUID, today: Any) -> list[dict]:
    """Sets whose 7 or 28 day test fell due today or in the last three days and has no result yet."""
    rows = await conn.execute(text(
        "SELECT c.id, c.project_id, c.site_id, c.title, c.grade, c.cast_on, p.name AS project_name, s.name AS site_name, "
        "a.age, c.cast_on + a.age AS due_on FROM cube_tests c JOIN projects p ON p.id = c.project_id "
        "LEFT JOIN sites s ON s.id = c.site_id CROSS JOIN (VALUES (7), (28)) AS a(age) "
        "WHERE c.organization_id = :org AND c.strength_28 IS NULL AND (a.age = 28 OR c.strength_7 IS NULL) "
        "AND c.cast_on + a.age BETWEEN CAST(:today AS date) - 3 AND CAST(:today AS date) ORDER BY due_on, c.title"),
        {"org": org, "today": today})
    return [dict(r) for r in rows.mappings().all()]
