"""Contract tests for on-duty location (MOB-26) on Postgres: check-in to check-out, what waits on the phone, who sees
whom, and that no position is ever saved.

Requires a live Postgres reachable via Settings().postgres.dsn() -- run with `pytest -m integration`.
"""

from __future__ import annotations

import datetime
import uuid
from zoneinfo import ZoneInfo

import pytest

from .test_quality_contract import (  # noqa: F401 -- fixtures
    PNG,
    _exec,
    _exec_read,
    _member,
    _org,
    _user,
    client,
    co,
    test_engine,
)

pytestmark = pytest.mark.integration
AT_SITE = {"lat": 10.0159, "lon": 76.3419, "accuracy_m": 12}
AWAY = {"lat": 10.0430, "lon": 76.3419, "accuracy_m": 12}
NOW = datetime.datetime.now(tz=datetime.UTC)


def at(minutes_ago: float) -> str:
    return (NOW - datetime.timedelta(minutes=minutes_ago)).isoformat()


def day_of(minutes_ago: float) -> str:
    return (NOW - datetime.timedelta(minutes=minutes_ago)).astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()


async def _on(client, co):  # noqa: F811
    """On-duty mode on, with the main building on the map."""
    assert (await client.put("/duty/settings", json={"enabled": True, "start_by": "09:30"}, headers=co["admin"])).status_code == 200
    pin = await client.put(f"/duty/sites/{co['main']}", json={**{k: AT_SITE[k] for k in ("lat", "lon")}, "radius_m": 200}, headers=co["pm"])
    assert pin.status_code == 200 and pin.json()["radius_m"] == 200


def _in(co, minutes_ago: float, **body) -> dict:  # noqa: F811
    return {"id": str(uuid.uuid4()), "site_id": str(co["main"]), "at": at(minutes_ago), "fix": AT_SITE, "photo": PNG,
            "notice_version": 1, **body}


def _mark(shift_id, minutes_ago: float, fix, kind="seen", **more) -> dict:
    return {"id": str(uuid.uuid4()), "kind": kind, "at": at(minutes_ago), "shift_id": shift_id, "fix": fix, **more}


async def test_off_until_an_admin_turns_it_on(client, co):  # noqa: F811
    assert (await client.get("/duty/me", headers=co["arun"])).json()["enabled"] is False
    assert (await client.post("/duty/in", json=_in(co, 1), headers=co["arun"])).status_code == 403
    for who in ("pm", "arun", "fin"):
        assert (await client.put("/duty/settings", json={"enabled": True}, headers=co[who])).status_code == 403
    bad = await client.put("/duty/settings", json={"enabled": True, "start_by": "nine"}, headers=co["admin"])
    assert bad.status_code == 422


async def test_a_day_from_check_in_to_check_out(client, co, test_engine):  # noqa: F811
    await _on(client, co)
    body = _in(co, 180)
    first = await client.post("/duty/in", json=body, headers=co["arun"])
    assert first.status_code == 201 and first.json()["state"] == "site"
    assert (await client.post("/duty/in", json=body, headers=co["arun"])).json()["status"] == "already_in"
    me = (await client.get("/duty/me", headers=co["arun"])).json()
    assert me["agreed"] and me["open_shift"]["id"] == body["id"]

    marks = [_mark(body["id"], 180 - i, AT_SITE) for i in range(10, 60, 10)]
    marks += [_mark(body["id"], 180 - i, AWAY) for i in range(60, 120, 10)]
    marks += [_mark(body["id"], 75, AWAY, kind="sent", what="Attendance: 14 workers")]
    marks += [_mark(body["id"], 180 - i, AT_SITE) for i in range(120, 180, 10)]
    before, stranger = _mark(body["id"], 200, AWAY), _mark(str(uuid.uuid4()), 50, AWAY)
    sent = (await client.post("/duty/marks", json={"marks": [*marks, before, stranger]}, headers=co["arun"])).json()
    assert sent["saved"] == [x["id"] for x in marks] and sent["dropped"] == [before["id"]] and sent["wait"] == [stranger["id"]]
    await client.post("/duty/marks", json={"marks": marks}, headers=co["arun"])  # sent again: nothing doubles

    out = await client.post(f"/duty/shifts/{body['id']}/out", json={"at": at(0), "fix": AT_SITE}, headers=co["arun"])
    assert out.json()["status"] == "out"
    after = _mark(body["id"], -1, AWAY)
    assert (await client.post("/duty/marks", json={"marks": [after]}, headers=co["arun"])).json()["dropped"] == [after["id"]]

    url = f"/duty/people/{co['arun_id']}?date={day_of(180)}"
    seen = (await client.get(url, headers=co["admin"])).json()
    s = seen["shifts"][0]
    assert [(x["state"], x["minutes"]) for x in s["spells"]] == [("site", 60), ("away", 60), ("site", 60)]
    assert s["spells"][1]["distance_m"] > 2900 and s["updates"][0]["what"] == "Attendance: 14 workers"
    assert s["photo_url"].endswith(".png") and {"away", "sent_away"} <= {f["code"] for f in s["flags"]}
    # The person says why, and only on their own check-in.
    why = {"from": s["spells"][1]["from"], "reason": "Cement supplier"}
    assert (await client.post(f"/duty/shifts/{body['id']}/reason", json=why, headers=co["pm"])).status_code == 404
    assert (await client.post(f"/duty/shifts/{body['id']}/reason", json=why, headers=co["arun"])).status_code == 201
    s = (await client.get(url, headers=co["pm"])).json()["shifts"][0]
    assert s["spells"][1]["reason"] == "Cement supplier"

    # No table on this feature's side holds where the person was, only how far.
    cols = {r.column_name for r in await _exec_read(test_engine, "SELECT column_name FROM information_schema.columns "
                                                                "WHERE table_name IN ('duty_marks', 'duty_shifts')")}
    assert not cols & {"lat", "lon", "latitude", "longitude"}


async def test_what_waited_on_the_phone(client, co):  # noqa: F811
    await _on(client, co)
    body = _in(co, 60)
    # The check-out reaches Mesiri first: 409, so the phone tries again after the check-in.
    assert (await client.post(f"/duty/shifts/{body['id']}/out", json={"at": at(5)}, headers=co["arun"])).status_code == 409
    assert (await client.post("/duty/in", json=body, headers=co["arun"])).status_code == 201
    assert (await client.post(f"/duty/shifts/{body['id']}/out", json={"at": at(5)}, headers=co["arun"])).status_code == 200
    # A clock moved forward or far back is refused.
    for minutes in (-30, 60 * 24 * 5):
        assert (await client.post("/duty/in", json=_in(co, minutes), headers=co["arun"])).status_code == 422
    # Checking in again closes one left open.
    await client.post("/duty/in", json=_in(co, 4), headers=co["arun"])
    again = _in(co, 2)
    assert (await client.post("/duty/in", json=again, headers=co["arun"])).status_code == 201
    assert (await client.get("/duty/me", headers=co["arun"])).json()["open_shift"]["id"] == again["id"]


async def test_off_duty_only_the_sending_is_noted(client, co, test_engine):  # noqa: F811
    await _on(client, co)
    m = _mark(None, 1, AWAY, kind="sent", what="Voice note", site_id=str(co["main"]))
    look = _mark(None, 1, AWAY)
    res = (await client.post("/duty/marks", json={"marks": [m, look]}, headers=co["arun"])).json()
    assert res == {"saved": [m["id"]], "dropped": [look["id"]], "wait": []}
    row = (await _exec_read(test_engine, "SELECT state, distance_m FROM duty_marks WHERE id = :i", i=uuid.UUID(m["id"])))[0]
    assert (row.state, row.distance_m) == ("unknown", None)
    arun = (await client.get(f"/duty/day?date={day_of(1)}", headers=co["admin"])).json()["people"][0]
    assert "sent_off_duty" in {f["code"] for f in arun["flags"]}


async def test_who_sees_whom(client, co, test_engine):  # noqa: F811
    await _on(client, co)
    body = _in(co, 30)
    await client.post("/duty/in", json=body, headers=co["arun"])
    day = day_of(30)
    for who in ("arun", "fin"):
        for path in (f"/duty/day?date={day}", f"/duty/people/{co['arun_id']}?date={day}", "/duty/sites"):
            assert (await client.get(path, headers=co[who])).status_code == 403
        assert (await client.put(f"/duty/sites/{co['main']}", json={"lat": 1, "lon": 1}, headers=co[who])).status_code == 403
    assert (await client.post("/duty/in", json=_in(co, 1), headers=co["pm"])).status_code == 403
    assert [p["name"] for p in (await client.get(f"/duty/day?date={day}", headers=co["admin"])).json()["people"]] == ["Arun Kumar"]

    # A project manager of another project, and a site-limited one, see nobody.
    other = uuid.uuid4()
    await _exec(test_engine, "INSERT INTO projects (id, organization_id, name, created_at, updated_at) VALUES (:i, :o, 'Other', now(), now())",
                i=other, o=co["org"])
    pm2, pm2_h = await _user(test_engine, co["org"], "PROJECT_MANAGER", "Other PM", {"mode": "custom_projects", "projects": []})
    await _member(test_engine, other, pm2, "PROJECT_MANAGER")
    pm3, pm3_h = await _user(test_engine, co["org"], "PROJECT_MANAGER", "Annex PM", {"mode": "custom_projects", "projects": []})
    await _member(test_engine, co["project"], pm3, "PROJECT_MANAGER", site_id=co["annex"])
    for h in (pm2_h, pm3_h):
        assert (await client.get(f"/duty/day?date={day}", headers=h)).json()["people"] == []
        assert (await client.get(f"/duty/people/{co['arun_id']}?date={day}", headers=h)).status_code == 404

    # Another company: no person, no site, no check-in.
    org2 = await _org(test_engine)
    _, admin2 = await _user(test_engine, org2, "ADMIN", "Rival Admin")
    _, eng2 = await _user(test_engine, org2, "SITE_ENGINEER", "Rival Engineer")
    await client.put("/duty/settings", json={"enabled": True}, headers=admin2)
    assert (await client.get(f"/duty/day?date={day}", headers=admin2)).json()["people"] == []
    assert (await client.get(f"/duty/people/{co['arun_id']}?date={day}", headers=admin2)).status_code == 404
    assert (await client.put(f"/duty/sites/{co['main']}", json={"lat": 1, "lon": 1}, headers=admin2)).status_code == 404
    assert (await client.post("/duty/in", json=_in(co, 1), headers=eng2)).status_code == 404
    assert (await client.post("/duty/in", json=body, headers=eng2)).status_code == 404
    assert (await client.post(f"/duty/shifts/{body['id']}/out", json={"at": at(0)}, headers=eng2)).status_code == 404


async def test_the_evening_message_goes_once_to_the_admin(client, co, test_engine):  # noqa: F811
    from mesiri.domains.presence.reminders import RULE, queue_duty_summary

    evening = NOW.astimezone(ZoneInfo("Asia/Kolkata")).replace(hour=19, minute=30)
    async with test_engine.begin() as conn:
        assert await queue_duty_summary(conn, co["org"], evening.date(), evening) == 0  # off
    await _on(client, co)
    await client.post("/duty/in", json=_in(co, 1, photo=None), headers=co["arun"])
    async with test_engine.begin() as conn:
        assert await queue_duty_summary(conn, co["org"], evening.date(), evening.replace(hour=15)) == 0  # not yet
        assert await queue_duty_summary(conn, co["org"], evening.date(), evening) == 1
        assert await queue_duty_summary(conn, co["org"], evening.date(), evening) == 0
    rows = await _exec_read(test_engine, "SELECT payload ->> 'message' AS m FROM notifications WHERE organization_id = :o AND rule_key = :r",
                            o=co["org"], r=RULE)
    assert len(rows) == 1 and "Arun Kumar" in rows[0].m and "No photo" in rows[0].m
