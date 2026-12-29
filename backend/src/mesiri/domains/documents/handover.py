"""The handover pack (DOC-07): one ZIP to give the client when the project is handed over.

What goes in: the current drawings, approvals, test reports and handover papers (warranties, as-built) in Documents,
the cube tests' lab reports, site photos in a folder per room, and a quality record as a PDF. Photos follow the one
rule for a photo that may leave the company (``client_view.view.approved_photos``). What never does: a document marked restricted, the
contract, BOQ and work order folders, replaced revisions, or any cost.

Plan: docs/plans/closeout-plan.md.
"""

from __future__ import annotations

import datetime
import logging
import re
import tempfile
import uuid
import zipfile
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.domains.client_view.view import approved_photos
from mesiri.domains.documents import store
from mesiri.domains.quality import logic as quality
from mesiri.domains.quality import store as quality_store

_log = logging.getLogger(__name__)

#: The folders of the pack, in order: Documents folder -> its name in the ZIP.
FOLDERS = {"drawing": "1 Drawings", "approval": "2 Approvals", "test_report": "3 Test reports",
           "handover": "4 Warranties and handover papers"}
PHOTO_FOLDER = "5 Site photos"
#: Photos of work that was sent without a room.
NO_ROOM = "Other site work"
#: The newest photos of each room go in; the page and the pack say how many did not.
PHOTOS_PER_ROOM = 20
PHOTOS_READ = 3000
CUBE_FOLDER = f"{FOLDERS['test_report']}/Cube tests"
#: The most a pack holds: it is made on the server's disk, one file in memory at a time.
MAX_PACK_BYTES = 300 * 1024 * 1024
_STATE_WORDS = {"passed": "Passed", "low": "Under the grade", "due": "Result due", "early_low": "Low at 7 days",
                "waiting": "Waiting"}


async def contents(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, today: datetime.date) -> dict[str, Any]:
    """The pack's documents (with their storage keys), checks and cube tests."""
    docs = [d for d in await store.listing(conn, org, project_id, see_restricted=False) if d["folder"] in FOLDERS]
    checks = await quality_store.checks(conn, org, project_ids=None, project_id=project_id, site_id=None)
    cubes = await quality_store.cubes(conn, org, project_ids=None, project_id=project_id, site_id=None)
    for c in cubes:
        c["state"] = quality.cube_state(c["grade"], c["cast_on"], c["strength_7"], c["strength_28"], today)["state"]
    photos, more = by_room(await approved_photos(conn, org, project_id, limit=PHOTOS_READ))
    return {"documents": docs, "checks": checks, "cubes": cubes, "photos": photos, "more_photos": more}


def by_room(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """The newest ``PHOTOS_PER_ROOM`` of each room (rows come newest first), each with its ``folder``, and how many
    more there are. Two sites can both have a "Ground Floor", so the site is a folder when there is more than one."""
    many_sites = len({r["site_id"] for r in rows}) > 1
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    held: dict[str, int] = {}
    more = 0
    for r in rows:
        parts = [r["site_name"] or "Site"] if many_sites else []
        parts += list(r["place"]) or [NO_ROOM]
        folder = "/".join(_safe(x) for x in parts)
        if (folder, r["media_object_key"]) in seen:  # one photo kept on two entries of a room
            continue
        seen.add((folder, r["media_object_key"]))
        if held.get(folder, 0) >= PHOTOS_PER_ROOM:
            more += 1
            continue
        held[folder] = held.get(folder, 0) + 1
        out.append({"key": r["media_object_key"], "folder": folder, "in_room": bool(r["place"]), "day": r["day"],
                    "work": r["work_type"]})
    return sorted(out, key=lambda p: (not p["in_room"], p["folder"], p["day"])), more


def outline(found: dict[str, Any]) -> dict[str, Any]:
    """What the page shows before the download: files per folder and how the quality record stands."""
    docs = found["documents"]
    return {
        "folders": [{"key": key, "count": sum(d["folder"] == key for d in docs)} for key in FOLDERS],
        "files": len(docs), "size_bytes": sum(int(d["size_bytes"] or 0) for d in docs),
        "too_big": sum(int(d["size_bytes"] or 0) for d in docs) > MAX_PACK_BYTES,
        "photos": len(found["photos"]), "rooms": len({p["folder"] for p in found["photos"] if p["in_room"]}),
        "more_photos": found["more_photos"],
        "checks": len(found["checks"]), "checks_passed": sum(c["passed_at"] is not None for c in found["checks"]),
        "cubes": len(found["cubes"]), "cubes_passed": sum(c["state"] == "passed" for c in found["cubes"]),
    }


def _safe(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", name)).strip(" .")[:120] or "file"


def file_name(doc: dict[str, Any]) -> str:
    """"A-101 Ground floor plan (Rev B).pdf": how the client finds it."""
    ext = doc["file_name"].rsplit(".", 1)[-1].lower() if "." in doc["file_name"] else "bin"
    words = " ".join(x for x in (doc["number"], doc["title"] if doc["title"] != doc["number"] else None) if x)
    rev = f" (Rev {doc['revision']})" if doc["revision"] else ""
    return f"{_safe(words + rev)}.{_safe(ext)}"


def quality_record(project: str, found: dict[str, Any], company: dict[str, Any], generated_at: str) -> bytes:
    """Every check and cube set as recorded: a result under the grade is printed, never left out."""
    from mesiri.domains.reports.period import pdf as look

    doc = look._doc(generated_at)
    look._band(doc, company, "Quality record", f"As on {generated_at[:10]}", project)
    look._heading(doc, "Checks before key work")
    look._table(doc, ["No.", "Check", "Place", "Result", "Passed by", "On"],
                [[quality.ref(c["number"]), c["title"], c["place_name"] or c["site_name"] or "",
                  "Passed" if c["passed_at"] else "Not passed yet", c["passed_by_name"] or "",
                  c["passed_at"].date().isoformat() if c["passed_at"] else ""] for c in found["checks"]],
                [14, 56, 40, 26, 26, 18], "No checks recorded.")
    look._heading(doc, "Concrete cube tests", "Average strength of each set in N/mm2, as the lab reported it.")
    look._table(doc, ["Concrete", "Grade", "Cast on", "7 days", "28 days", "Result"],
                [[c["title"], f"M{c['grade']}", c["cast_on"].isoformat(),
                  "" if c["strength_7"] is None else f"{c['strength_7']:f}",
                  "" if c["strength_28"] is None else f"{c['strength_28']:f}", _STATE_WORDS[c["state"]]]
                 for c in found["cubes"]], [66, 18, 24, 20, 20, 32], "No cube tests recorded.")
    return bytes(doc.output())


async def build(project: str, found: dict[str, Any], storage: Any, record: bytes):
    """The ZIP as an open temporary file at its start. A file storage cannot read is named in "Not included.txt"."""
    out = tempfile.TemporaryFile()  # noqa: SIM115 -- the response reads it, then closes it
    try:
        used: set[str] = set()
        missing: list[str] = []
        files = [(f"{FOLDERS[d['folder']]}/{file_name(d)}", d["object_key"]) for d in found["documents"]]
        for c in found["cubes"]:
            for age in quality.AGES:
                if key := c[f"report_{age}_key"]:
                    ext = key.rsplit(".", 1)[-1] if "." in key else "bin"
                    words = f"{c['title']} M{c['grade']} {c['cast_on']} {age} days"
                    files.append((f"{CUBE_FOLDER}/{_safe(words)}.{_safe(ext)}", key))
        first_photo = len(files)
        for p in found["photos"]:
            ext = p["key"].rsplit(".", 1)[-1] if "." in p["key"].rsplit("/", 1)[-1] else "jpg"
            words = _safe(f"{p['day']} {(p['work'] or 'Site work').replace('_', ' ').capitalize()}")
            files.append((f"{PHOTO_FOLDER}/{p['folder']}/{words}.{_safe(ext)}", p["key"]))
        size, no_space = 0, 0
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as pack:
            pack.writestr("Quality record.pdf", record)
            for i, (name, key) in enumerate(files):
                stem, dot, ext = name.rpartition(".")
                n = 2
                while name.lower() in used:
                    name, n = f"{stem} ({n}){dot}{ext}", n + 1
                used.add(name.lower())
                try:
                    data = (await storage.get_object(key)).data
                except Exception:  # noqa: BLE001 -- one lost file must not stop the pack, but is said
                    _log.warning("handover_pack.file_unreadable key=%s", key)
                    missing.append(name)
                    continue
                # A photo's size is not kept, so the room left in the pack is counted here; papers always go in.
                if i >= first_photo and size + len(data) > MAX_PACK_BYTES:
                    no_space += 1
                    continue
                size += len(data)
                pack.writestr(name, data)
            notes = []
            if missing:
                notes.append("These files could not be read when the pack was made:\n" + "\n".join(missing))
            if left := found["more_photos"] + no_space:
                notes.append(f"{left} more site photos are not in this pack: ask for them if you need them.")
            if notes:
                pack.writestr("Not included.txt", "\n\n".join(notes) + "\n")
        out.seek(0)
        return out
    except BaseException:
        out.close()
        raise
