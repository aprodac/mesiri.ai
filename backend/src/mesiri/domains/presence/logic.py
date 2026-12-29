"""On-duty location, the rules (MOB-26): where a phone was against the site's circle, and what a day adds up to.

Pure: no database, no clock of its own. The position a phone sends is turned into a distance here and then dropped.
"""

from __future__ import annotations

import datetime
import math
import uuid
from dataclasses import dataclass
from typing import Any

#: The wording of the notice a person agrees to (apps/mobile/src/lib/duty.ts). Raise it when the wording changes.
NOTICE_VERSION = 1
#: A check-in nobody ended stops counting here: a forgotten check-out never follows someone home.
MAX_SHIFT = datetime.timedelta(hours=12)
#: The phone looks about every five minutes. Longer than this between two looks: not known, never "at the site".
MAX_GAP = datetime.timedelta(minutes=20)
#: How far a position can be off and still settle whether someone is inside.
GOOD_ACCURACY_M = 50
LONG_AWAY_MIN = 45
LONG_UNKNOWN_MIN = 30
#: Sent this long after it happened: it waited on the phone.
SENT_LATE = datetime.timedelta(minutes=30)


@dataclass(frozen=True)
class Pin:
    site_id: uuid.UUID
    lat: float
    lon: float
    radius_m: int


@dataclass(frozen=True)
class Where:
    state: str  # site / away / unknown
    at_site_id: uuid.UUID | None = None
    distance_m: int | None = None


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6_371_000 * math.asin(min(1.0, math.sqrt(a)))


def place(lat: float | None, lon: float | None, accuracy_m: float | None, pins: list[Pin], site_id: uuid.UUID) -> Where:
    """Where this position is: at the shift's site, at another of the person's sites (that is work too), or away with
    the distance from the shift's site. Too rough to tell, or the site has no pin: unknown."""
    if lat is None or lon is None:
        return Where("unknown")
    accuracy = max(0.0, accuracy_m if accuracy_m is not None else 0.0)
    slack = min(accuracy, GOOD_ACCURACY_M)
    mine = sorted(pins, key=lambda p: p.site_id != site_id)  # the shift's own site first
    home = next((p for p in mine if p.site_id == site_id), None)
    home_d = distance_m(lat, lon, home.lat, home.lon) if home else None
    shown = round(home_d) if home_d is not None else None
    unsure = False
    for pin in mine:
        d = distance_m(lat, lon, pin.lat, pin.lon)
        if d <= pin.radius_m + slack and accuracy <= pin.radius_m + GOOD_ACCURACY_M:
            return Where("site", pin.site_id, shown)
        if d - accuracy <= pin.radius_m:
            unsure = True
    if home is None or unsure:
        return Where("unknown", None, shown)
    return Where("away", None, shown)


def ends_at(shift: dict[str, Any], now: datetime.datetime) -> tuple[datetime.datetime, bool]:
    """When the shift ends for counting, and whether it is still running."""
    if shift["ended_at"] is not None:
        return shift["ended_at"], False
    limit = shift["started_at"] + MAX_SHIFT
    return (limit, False) if now >= limit else (max(now, shift["started_at"]), True)


def _minutes(delta: datetime.timedelta) -> int:
    return max(0, round(delta.total_seconds() / 60))


def spells(shift: dict[str, Any], marks: list[dict[str, Any]], now: datetime.datetime) -> list[dict[str, Any]]:
    """The shift as stretches of time: at the site, away, or not known. One stray look between two that agree is the
    phone's mistake, not a trip."""
    end, _ = ends_at(shift, now)
    points = [{"at": m["at"], "state": m["state"], "distance_m": m["distance_m"], "at_site_id": m["at_site_id"], "kind": m["kind"]}
              for m in sorted(marks, key=lambda m: m["at"])
              if m["kind"] != "reason" and not (m["kind"] == "sent" and m["state"] == "unknown") and m["at"] <= end]
    for i in range(1, len(points) - 1):
        before, here, after = points[i - 1], points[i], points[i + 1]
        if (here["kind"] == "seen" and before["state"] == after["state"] != here["state"]
                and after["at"] - before["at"] <= MAX_GAP):
            points[i] = {**here, "state": before["state"], "at_site_id": before["at_site_id"], "distance_m": before["distance_m"]}
    out: list[dict[str, Any]] = []

    def add(state: str, start: datetime.datetime, stop: datetime.datetime, distance: int | None, at_site: Any) -> None:
        if stop <= start:
            return
        last = out[-1] if out else None
        if last and last["state"] == state and last["at_site_id"] == at_site:
            last["to"] = stop
            if distance is not None:
                last["distance_m"] = max(last["distance_m"] or 0, distance)
            return
        out.append({"state": state, "from": start, "to": stop, "distance_m": distance, "at_site_id": at_site})

    cursor = shift["started_at"]
    if not points or points[0]["at"] - cursor > MAX_GAP:
        first = points[0]["at"] if points else end
        add("unknown", cursor, first, None, None)
        cursor = first
    for i, p in enumerate(points):
        stop = points[i + 1]["at"] if i + 1 < len(points) else end
        start, cursor = cursor, stop
        if stop - start > MAX_GAP:
            add("unknown", start, stop, None, None)
        else:
            add(p["state"], start, stop, p["distance_m"] if p["state"] == "away" else None,
                p["at_site_id"] if p["state"] == "site" else None)
    for s in out:
        s["minutes"] = _minutes(s["to"] - s["from"])
    reasons = [m for m in marks if m["kind"] == "reason"]
    for s in out:
        if s["state"] != "site":
            s["reason"] = next((r["what"] for r in reversed(reasons) if s["from"] <= r["at"] < s["to"]), None)
    return out


def far(metres: int | None) -> str:
    if metres is None:
        return "away"
    return f"{metres / 1000:.1f} km away" if metres >= 1000 else f"{metres} m away"


def summary(shift: dict[str, Any], marks: list[dict[str, Any]], now: datetime.datetime, *, start_by: datetime.datetime | None,
            pinned: bool) -> dict[str, Any]:
    """One shift in figures, its stretches, and what the office should look at (``flags``, plain words)."""
    end, running = ends_at(shift, now)
    parts = spells(shift, marks, now)
    total = {state: sum(s["minutes"] for s in parts if s["state"] == state) for state in ("site", "away", "unknown")}
    first = next((m for m in marks if m["kind"] == "in"), None)
    sent = [m for m in marks if m["kind"] == "sent"]
    sent_away = [m for m in sent if m["state"] == "away"]
    flags: list[dict[str, str]] = []

    def flag(code: str, text: str) -> None:
        flags.append({"code": code, "text": text})

    if any(m["mocked"] for m in marks):
        flag("mocked", "The phone reported a fake location")
    if not pinned:
        flag("no_pin", "The site has no map location yet, so nothing can be compared")
    elif first is not None and first["state"] == "away":
        flag("in_away", f"Checked in {far(first['distance_m'])}")
    if start_by is not None and shift["started_at"] > start_by:
        flag("late", f"Checked in {_words(_minutes(shift['started_at'] - start_by))} late")
    long_away = [s for s in parts if s["state"] == "away" and s["minutes"] >= LONG_AWAY_MIN]
    if long_away:
        explained = all(s["reason"] for s in long_away)
        flag("away", f"Away {_words(sum(s['minutes'] for s in long_away))}" + (", reason given" if explained else ""))
    if pinned and total["unknown"] >= LONG_UNKNOWN_MIN:
        flag("no_location", f"No location for {_words(total['unknown'])}")
    if sent_away:
        flag("sent_away", f"{len(sent_away)} update{'s' if len(sent_away) > 1 else ''} sent from away")
    if shift["photo_key"] is None:
        flag("no_photo", "No photo at check-in")
    if shift["ended_at"] is None and not running:
        flag("no_out", "Did not check out")
    return {"on_duty": running, "started_at": shift["started_at"], "ended_at": shift["ended_at"],
            "counted_to": end, "minutes": _minutes(end - shift["started_at"]), "site_minutes": total["site"],
            "away_minutes": total["away"], "unknown_minutes": total["unknown"], "spells": parts,
            "now": parts[-1]["state"] if running and parts else None, "sent": len(sent), "flags": flags}


def _words(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest} min" if hours and rest else f"{hours} h" if hours else f"{rest} min"


duration = _words
