"""On-duty location, the rules (MOB-26)."""

from __future__ import annotations

import datetime as dt
import uuid

from mesiri.domains.presence import logic
from mesiri.domains.presence.reminders import message

SITE, OTHER = uuid.uuid4(), uuid.uuid4()
PINS = [logic.Pin(SITE, 10.0159, 76.3419, 200), logic.Pin(OTHER, 10.0500, 76.3419, 200)]
T0 = dt.datetime(2026, 12, 29, 3, 30, tzinfo=dt.UTC)  # 9:00 in India


def m(minutes: float, state: str = "site", kind: str = "seen", **more):
    return {"kind": kind, "at": T0 + dt.timedelta(minutes=minutes), "state": state, "at_site_id": SITE if state == "site" else None,
            "distance_m": 3000 if state == "away" else 10, "mocked": False, "what": None, **more}


def shift(ended: float | None = None, photo: str | None = "k"):
    return {"started_at": T0, "ended_at": None if ended is None else T0 + dt.timedelta(minutes=ended), "photo_key": photo}


def day(marks, ended=None, now=600, **more):
    return logic.summary(shift(ended, **more), marks, T0 + dt.timedelta(minutes=now), start_by=T0 + dt.timedelta(minutes=30), pinned=True)


def codes(figures) -> list[str]:
    return [f["code"] for f in figures["flags"]]


def test_distance_and_place() -> None:
    assert 1105 < logic.distance_m(10, 76, 10.01, 76) < 1118
    assert logic.place(10.0160, 76.3420, 10, PINS, SITE) == logic.Where("site", SITE, 16)
    away = logic.place(10.0300, 76.3419, 10, PINS, SITE)
    assert away.state == "away" and 1500 < away.distance_m < 1650
    # Another of one's own sites is work; the distance shown stays from the site checked in at.
    assert logic.place(10.0501, 76.3419, 10, PINS, SITE).at_site_id == OTHER


def test_a_rough_position_settles_nothing() -> None:
    assert logic.place(10.0180, 76.3419, 900, PINS, SITE).state == "unknown"  # 230 m off, give or take 900 m
    assert logic.place(10.0159, 76.3419, 3000, PINS, SITE).state == "unknown"  # "exactly here", but it could be anywhere
    assert logic.place(10.2000, 76.3419, 900, PINS, SITE).state == "away"  # 16 km: away all the same
    assert logic.place(None, None, None, PINS, SITE).state == "unknown"
    assert logic.place(10.0159, 76.3419, 10, [], SITE).state == "unknown"  # no pin


def test_left_and_came_back() -> None:
    marks = [m(0, kind="in"), *[m(i) for i in range(5, 60, 5)], *[m(i, "away") for i in range(60, 160, 5)], *[m(i) for i in range(160, 300, 5)], m(300, kind="out")]
    d = day(marks, ended=300)
    assert [(s["state"], s["minutes"]) for s in d["spells"]] == [("site", 60), ("away", 100), ("site", 140)]
    assert (d["site_minutes"], d["away_minutes"], d["unknown_minutes"], d["minutes"]) == (200, 100, 0, 300)
    assert codes(d) == ["away"] and d["flags"][0]["text"] == "Away 1 h 40 min" and not d["on_duty"]
    d = day([*marks, m(60, "unknown", kind="reason", what="Cement supplier")], ended=300)
    assert d["spells"][1]["reason"] == "Cement supplier" and d["flags"][0]["text"] == "Away 1 h 40 min, reason given"


def test_one_stray_look_is_not_a_trip() -> None:
    d = day([m(0, kind="in"), m(5), m(10, "away"), m(15), m(20, kind="out")], ended=20)
    assert d["site_minutes"] == 20 and d["away_minutes"] == 0


def test_a_silent_phone_is_not_known_never_present() -> None:
    d = day([m(0, kind="in"), m(5), m(65), m(70, kind="out")], ended=70)
    assert (d["site_minutes"], d["unknown_minutes"]) == (10, 60) and codes(d) == ["no_location"]
    # Checked in and nothing more: only what was seen counts, and it stops after 12 hours.
    d = day([m(0, kind="in")], now=2000)
    assert d["unknown_minutes"] == 720 and d["site_minutes"] == 0 and not d["on_duty"] and "no_out" in codes(d)


def test_still_on_duty() -> None:
    d = day([m(0, kind="in"), m(5), m(10)], now=12)
    assert d["on_duty"] and d["now"] == "site" and d["site_minutes"] == 12 and d["flags"] == []
    assert day([m(0, kind="in"), m(5), m(10)], now=60)["now"] == "unknown"


def test_what_the_office_looks_at() -> None:
    d = day([m(0, "away", kind="in", mocked=True), m(5, "away", kind="sent", what="Attendance"), m(10, "away", kind="out")], ended=10, photo=None)
    assert codes(d) == ["mocked", "in_away", "sent_away", "no_photo"]
    late = logic.summary({**shift(5)}, [m(0, kind="in"), m(5, kind="out")], T0, start_by=T0 - dt.timedelta(minutes=75), pinned=True)
    assert late["flags"][0]["text"] == "Checked in 1 h 15 min late"


def test_evening_message() -> None:
    fine = {"name": "Raju", "flags": [], "shifts": [1], "site_minutes": 500, "minutes": 510}
    odd = {"name": "Anu", "flags": [{"code": "away", "text": "Away 3 h 25 min"}], "shifts": [1], "site_minutes": 313, "minutes": 518}
    absent = {"name": "Biju", "flags": [{"code": "not_in", "text": "Has not checked in"}], "shifts": [], "site_minutes": 0, "minutes": 0}
    text = message(T0.date(), [odd, absent, fine])
    assert "*Anu*: at site 5 h 13 min of 8 h 38 min" in text and "• Away 3 h 25 min" in text and "1 other:" in text
    assert message(T0.date(), [fine]) is None
    assert message(T0.date(), [absent]) is None  # nobody came: a holiday, not news
