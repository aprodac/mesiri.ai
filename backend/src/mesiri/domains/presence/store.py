"""PostgreSQL reads and writes for on-duty location (MOB-26, 0573). Never commits."""

from __future__ import annotations

import datetime
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.application.dpr.project_day import zone_sql
from mesiri.domains.presence.logic import Pin, Where


async def _rows(conn: AsyncConnection, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(r) for r in (await conn.execute(text(sql), params)).mappings().all()]


async def zone(conn: AsyncConnection, org: uuid.UUID) -> str:
    """The company's zone by the shared rule: the "UTC" a new company starts with means India."""
    return (await conn.execute(text(f"SELECT {zone_sql(':o')}"), {"o": org})).scalar_one()


async def sites(conn: AsyncConnection, org: uuid.UUID) -> list[dict[str, Any]]:
    """Every working site of the company with its pin, if any."""
    return await _rows(conn, """
        SELECT s.id AS site_id, s.name AS site_name, s.project_id, p.name AS project_name, pin.lat, pin.lon, pin.radius_m,
               pin.set_at, u.full_name AS set_by_name
          FROM sites s JOIN projects p ON p.id = s.project_id
          LEFT JOIN site_pins pin ON pin.site_id = s.id
          LEFT JOIN users u ON u.id = pin.set_by
         WHERE s.organization_id = :o AND COALESCE(s.status, 'active') = 'active' ORDER BY p.name, s.name""", o=org)


async def pins(conn: AsyncConnection, org: uuid.UUID) -> list[tuple[uuid.UUID, Pin]]:
    """(project, pin) of every pinned site."""
    rows = await _rows(conn, "SELECT s.project_id, pin.* FROM site_pins pin JOIN sites s ON s.id = pin.site_id "
                             "WHERE pin.organization_id = :o", o=org)
    return [(r["project_id"], Pin(r["site_id"], float(r["lat"]), float(r["lon"]), r["radius_m"])) for r in rows]


async def set_pin(conn: AsyncConnection, org: uuid.UUID, site_id: uuid.UUID, lat: float, lon: float, radius_m: int,
                  by: uuid.UUID) -> None:
    await conn.execute(text(
        "INSERT INTO site_pins (site_id, organization_id, lat, lon, radius_m, set_by) VALUES (:s, :o, :lat, :lon, :r, :by) "
        "ON CONFLICT (site_id) DO UPDATE SET lat = EXCLUDED.lat, lon = EXCLUDED.lon, radius_m = EXCLUDED.radius_m, "
        "set_by = EXCLUDED.set_by, set_at = now()"),
        {"s": site_id, "o": org, "lat": round(lat, 6), "lon": round(lon, 6), "r": radius_m, "by": by})


async def drop_pin(conn: AsyncConnection, org: uuid.UUID, site_id: uuid.UUID) -> None:
    await conn.execute(text("DELETE FROM site_pins WHERE site_id = :s AND organization_id = :o"), {"s": site_id, "o": org})


async def agreed(conn: AsyncConnection, user_id: uuid.UUID, version: int) -> bool:
    return (await conn.execute(text("SELECT 1 FROM duty_consents WHERE user_id = :u AND version = :v"),
                               {"u": user_id, "v": version})).first() is not None


async def agree(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID, version: int) -> None:
    await conn.execute(text("INSERT INTO duty_consents (user_id, version, organization_id) VALUES (:u, :v, :o) "
                            "ON CONFLICT DO NOTHING"), {"u": user_id, "v": version, "o": org})


async def shift(conn: AsyncConnection, shift_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any] | None:
    rows = await _rows(conn, "SELECT * FROM duty_shifts WHERE id = :i" + (" FOR UPDATE" if lock else ""), i=shift_id)
    return rows[0] if rows else None


async def end_open(conn: AsyncConnection, user_id: uuid.UUID, before: datetime.datetime) -> None:
    """A check-in left open ends at the last thing seen in it, when the person checks in again."""
    await conn.execute(text("""
        UPDATE duty_shifts d SET ended_at = GREATEST(d.started_at, LEAST(:before, COALESCE(
            (SELECT max(m.at) FROM duty_marks m WHERE m.shift_id = d.id), d.started_at)))
         WHERE d.user_id = :u AND d.ended_at IS NULL"""), {"u": user_id, "before": before})


async def start(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID, shift_id: uuid.UUID, project_id: uuid.UUID,
                site_id: uuid.UUID, at: datetime.datetime, day: datetime.date, photo_key: str | None) -> None:
    await conn.execute(text(
        "INSERT INTO duty_shifts (id, organization_id, user_id, project_id, site_id, day, started_at, photo_key) "
        "VALUES (:i, :o, :u, :p, :s, :d, :at, :k)"),
        {"i": shift_id, "o": org, "u": user_id, "p": project_id, "s": site_id, "d": day, "at": at, "k": photo_key})


async def end(conn: AsyncConnection, shift_id: uuid.UUID, at: datetime.datetime) -> None:
    await conn.execute(text("UPDATE duty_shifts SET ended_at = :at WHERE id = :i"), {"i": shift_id, "at": at})


async def mark(conn: AsyncConnection, org: uuid.UUID, user_id: uuid.UUID, *, mark_id: uuid.UUID, shift_id: uuid.UUID | None,
               project_id: uuid.UUID | None, day: datetime.date, kind: str, at: datetime.datetime, where: Where,
               accuracy_m: float | None = None, mocked: bool = False, what: str | None = None) -> bool:
    done = await conn.execute(text(
        "INSERT INTO duty_marks (id, organization_id, user_id, shift_id, project_id, day, kind, at, state, at_site_id, "
        "distance_m, accuracy_m, mocked, what) VALUES (:i, :o, :u, :s, :p, :d, :k, :at, :st, :site, :dist, :acc, :m, :w) "
        "ON CONFLICT (id) DO NOTHING"),
        {"i": mark_id, "o": org, "u": user_id, "s": shift_id, "p": project_id, "d": day, "k": kind, "at": at, "st": where.state,
         "site": where.at_site_id, "dist": where.distance_m,
         "acc": None if accuracy_m is None else min(round(accuracy_m), 100_000), "m": mocked, "w": what})
    return done.rowcount > 0


async def day_shifts(conn: AsyncConnection, org: uuid.UUID, day: datetime.date, user_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    return await _rows(conn, """
        SELECT d.*, s.name AS site_name, p.name AS project_name, EXISTS (SELECT 1 FROM site_pins x WHERE x.site_id = d.site_id) AS pinned
          FROM duty_shifts d JOIN sites s ON s.id = d.site_id JOIN projects p ON p.id = d.project_id
         WHERE d.organization_id = :o AND d.day = :d AND (CAST(:u AS uuid) IS NULL OR d.user_id = :u) ORDER BY d.started_at""",
                       o=org, d=day, u=user_id)


async def open_shift(conn: AsyncConnection, user_id: uuid.UUID) -> dict[str, Any] | None:
    rows = await _rows(conn, "SELECT * FROM duty_shifts WHERE user_id = :u AND ended_at IS NULL", u=user_id)
    return rows[0] if rows else None


async def day_marks(conn: AsyncConnection, org: uuid.UUID, day: datetime.date, user_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """The day's marks: those of its shifts (a night shift's run past midnight), and updates sent off duty that day."""
    return await _rows(conn, """
        SELECT m.*, s.name AS at_site_name FROM duty_marks m LEFT JOIN sites s ON s.id = m.at_site_id
         WHERE m.organization_id = :o AND (CAST(:u AS uuid) IS NULL OR m.user_id = :u)
           AND (m.shift_id IN (SELECT id FROM duty_shifts WHERE organization_id = :o AND day = :d) OR (m.shift_id IS NULL AND m.day = :d))
         ORDER BY m.at, m.received_at""", o=org, d=day, u=user_id)


async def engineers(conn: AsyncConnection, org: uuid.UUID) -> list[dict[str, Any]]:
    """The people on-duty mode is for, with the projects and sites they work on."""
    return await _rows(conn, """
        SELECT u.id, u.full_name AS name, array_agg(m.project_id) AS project_ids, u.created_at
          FROM users u JOIN project_members m ON m.user_id = u.id
         WHERE u.organization_id = :o AND u.status = 'active' AND upper(u.role) = 'SITE_ENGINEER'
         GROUP BY u.id, u.full_name, u.created_at ORDER BY u.full_name""", o=org)
