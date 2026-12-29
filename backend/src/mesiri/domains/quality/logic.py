"""Quality (QC-01): the rules, pure, no I/O.

**A check** is one checklist gone through before key work ("before the slab is poured"). Each point is OK, not OK or
does not apply. A point that is not OK is put right and answered again; it stays marked as having been not OK. When no
point is open or not OK, someone passes the check by name, and it is locked.

**A cube test** is one set of concrete cubes: the grade (M25 = 25 N/mm2 at 28 days), the day cast, and the lab's average
strength at 7 and 28 days. The colour is a guide for one set, not the code's acceptance of the structure (IS 456 clause
16 also judges the mean of several sets): at 28 days under the grade is low; at 7 days under ``EARLY_SHARE`` of the
grade is an early warning only.

Plan: docs/plans/quality-plan.md.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

OK, NOT_OK, NA = "ok", "not_ok", "na"
ANSWERS = (OK, NOT_OK, NA)
#: The points a check can hold (a checklist's own and those added on site).
MAX_POINTS = 60

#: The ready checklists: key -> (title, points). Short, in site words; a site adds its own points to a check.
CHECKLISTS: dict[str, tuple[str, tuple[str, ...]]] = {
    "slab": ("Before slab concrete", (
        "Shuttering level, tight and well propped",
        "Steel size and spacing match the drawing",
        "Cover blocks in place under all steel",
        "Extra bars at supports and openings",
        "Electrical pipes and sunk areas in place",
        "Shuttering clean and wet",
        "Vibrator, spare needle and cube moulds ready",
    )),
    "column": ("Before column or wall concrete", (
        "Position matches the centre line",
        "Steel size, count and rings match the drawing",
        "Laps at the right height, not all together",
        "Cover blocks on every side",
        "Shuttering plumb and tight at the joints",
        "Old concrete at the base cleaned and rough",
    )),
    "footing": ("Before footing concrete", (
        "Depth and size match the drawing",
        "Soil firm, loose earth and water removed",
        "PCC level and hard",
        "Steel size and spacing match the drawing",
        "Cover blocks under the mat",
        "Column starter bars tied in position",
    )),
    "masonry": ("Block or brick work", (
        "Walls and openings match the drawing",
        "Blocks wetted, or jointing mortar as specified",
        "Line, level and plumb checked",
        "Joints full and staggered",
        "Lintel level and bearing right",
        "Curing arranged",
    )),
    "plaster": ("Before plastering", (
        "Wiring boxes and pipes fixed and tested",
        "Mesh on joints of concrete and block",
        "Surface clean and wet",
        "Level dots set and checked",
        "Mix as specified",
        "Curing arranged",
    )),
    "waterproofing": ("Waterproofing", (
        "Surface clean, dry and repaired",
        "Corners rounded and pipe joints sealed",
        "Coats and thickness as specified",
        "Turned up the walls as specified",
        "Held water for 24 hours or more, no leak",
        "Protected before the next work",
    )),
    "tiling": ("Before tiling", (
        "Waterproofing passed where needed",
        "Tile type and shade match the approval",
        "Slope to the drain checked",
        "Layout and cut tiles agreed",
        "Levels marked at doors",
    )),
    "services": ("Before closing pipes and wiring", (
        "Pipes tested under pressure, no leak",
        "Drain slope and water flow checked",
        "Wiring points match the drawing",
        "Earthing continuous",
        "Photos taken of everything to be covered",
    )),
    "handover": ("Room handover", (
        "Doors and windows open, close and lock",
        "Paint even, no marks or cracks",
        "Tiles sound, joints filled",
        "Taps, drains and flush work, no leak",
        "Every switch, socket and light works",
        "Room clean",
    )),
}
#: A check with only the points the person writes.
OWN = "own"

#: Under this share of the grade, a 7-day result is an early warning (ordinary cement usually reaches about two thirds).
EARLY_SHARE = Decimal("0.65")
AGES = (7, 28)


def ref(number: int) -> str:
    return f"Q-{number}"


def new_points(checklist: str, extra: list[str]) -> list[dict[str, Any]]:
    ready = CHECKLISTS[checklist][1] if checklist != OWN else ()
    return [{"text": t, "answer": None} for t in (*ready, *extra)]


def counts(points: list[dict[str, Any]]) -> dict[str, int]:
    return {"points": len(points), "ok": sum(p["answer"] in (OK, NA) for p in points),
            "not_ok": sum(p["answer"] == NOT_OK for p in points), "left": sum(p["answer"] is None for p in points)}


def state(points: list[dict[str, Any]], passed: bool) -> str:
    """``passed``; ``not_ok`` (something to put right); ``ready`` (all answered, nobody has passed it); ``open``."""
    c = counts(points)
    if passed:
        return "passed"
    if c["not_ok"]:
        return "not_ok"
    return "open" if c["left"] or not points else "ready"


def why_not_pass(points: list[dict[str, Any]]) -> str | None:
    c = counts(points)
    if not points:
        return "Add a point to check first"
    if c["not_ok"]:
        return f"{c['not_ok']} not OK: put {'it' if c['not_ok'] == 1 else 'them'} right and check again"
    if c["left"]:
        return f"{c['left']} still to check"
    return None


def cube_state(grade: int, cast_on: datetime.date, strength_7: Decimal | None, strength_28: Decimal | None,
               today: datetime.date) -> dict[str, Any]:
    """Where one set stands: ``passed`` / ``low`` once the 28-day result is in; before that ``due`` (a result is due and
    not entered: ``due_age``, ``due_on``), ``early_low`` or ``waiting`` (``due_age`` / ``due_on`` say what is next)."""
    if strength_28 is not None:
        return {"state": "passed" if strength_28 >= grade else "low", "due_age": None, "due_on": None}
    day = {age: cast_on + datetime.timedelta(days=age) for age in AGES}
    # A 7-day test missed until the 28-day one is due cannot be done any more.
    age = 7 if strength_7 is None and today < day[28] else 28
    if today >= day[age]:
        name = "due"
    elif strength_7 is not None and strength_7 < grade * EARLY_SHARE:
        name = "early_low"
    else:
        name = "waiting"
    return {"state": name, "due_age": age, "due_on": day[age]}
