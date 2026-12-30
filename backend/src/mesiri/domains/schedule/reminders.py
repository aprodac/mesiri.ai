"""ST-04 (8 Nov 2026): the schedule comes to people on WhatsApp; nobody has to open it to find a delay.

Two notes, queued like the other reminders (``application/procurement/alerts.queue_reminders``; outside the 24-hour
window they wait for the person's next message, no Meta template):

- **Delay alert**, once a day, to the people who run the project (owner, admin, project manager on it), only when
  something is late or behind: what, by how much, what it pushes, and the forecast finish against the contract.
  Nothing when all is on time.
- **This week**, on Monday, to everyone on the project with WhatsApp (not finance): what starts, runs and should
  finish this week, and what is already late, so the site works in the planned order. It ends by reminding them
  that their usual work updates fill the schedule.

Each person gets it in their reply language, by the same rule as the material reminders (ST-11, ``alerts.language_of``:
none chosen is Manglish; Hindi and Hinglish are English for now). Work names stay as the schedule has them.

Only projects that have a schedule (dated activities) and are not closed or still a tender get either note.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.domains.schedule import logic

DELAY_RULE = "schedule_delays"
WEEK_RULE = "schedule_this_week"
MANAGER_ROLES = ("ADMIN", "OWNER", "SUPER_ADMIN", "PROJECT_MANAGER")
#: Roles that get the Monday note (everyone who works on a project; finance does not run the site).
WEEK_ROLES = ("ADMIN", "OWNER", "SUPER_ADMIN", "PROJECT_MANAGER", "SITE_ENGINEER", "SUPERVISOR")

_WORDS: dict[str, dict[str, str]] = {
    "english": {
        "day": "{n} day", "days": "{n} days", "done": ", {n}% done", "now": ", {n}% now", "milestone": "milestone ",
        "late": "*{a}* is {days} late{done}", "not_started": "*{a}* has not started (planned {d})",
        "behind": "*{a}* is behind{done}", "pace": ": at this pace it finishes {d}",
        "pace_today": ": starting today it finishes {d}", "pushes": " and pushes {names}", "more": "and {n} more.",
        "title": "⏱️ *{p}* schedule", "finish_contract": "Forecast finish {f}, {days} after the contract date ({t}).",
        "finish_plan": "Forecast finish {f}, {days} after the plan ({t}).",
        "where": "Planning › Schedule on the dashboard.",
        "week": "📅 *This week at {p}* ({a} - {b})", "starts": "Starts: ", "finishes": "Should finish: ",
        "continues": "Continues: ", "waiting": "⚠️ Should have started: ", "week_late": "⚠️ Late: ",
        "send": "Send your work updates as usual: they fill in the schedule.",
    },
    "manglish": {
        "day": "{n} divasam", "days": "{n} divasam", "done": ", {n}% theernnu", "now": ", ippol {n}%",
        "milestone": "milestone ",
        "late": "*{a}* {days} late aanu{done}", "not_started": "*{a}* thudangiyittilla (plan {d})",
        "behind": "*{a}* pinnilaanu{done}", "pace": ": ee reethiyil poyaal {d}-nu theerum",
        "pace_today": ": innu thudangiyaal {d}-nu theerum", "pushes": ". Ithu kaaranam vaikunnathu: {names}",
        "more": "vere {n} ennam koodi.",
        "title": "⏱️ *{p}* schedule",
        "finish_contract": "Theeraan saadhyatha {f}-nu, contract date-inekkaal ({t}) {days} vaiki.",
        "finish_plan": "Theeraan saadhyatha {f}-nu, plan-inekkaal ({t}) {days} vaiki.",
        "where": "Dashboard-il Planning › Schedule nokkuka.",
        "week": "📅 *{p}: ee aazhcha* ({a} - {b})", "starts": "Thudangunnathu: ", "finishes": "Theerendathu: ",
        "continues": "Thudarunnathu: ", "waiting": "⚠️ Thudangendathaayirunnu: ", "week_late": "⚠️ Late: ",
        "send": "Work update pathivu pole ayakkuka: schedule athil ninnu update aakum.",
    },
    "malayalam": {
        "day": "{n} ദിവസം", "days": "{n} ദിവസം", "done": ", {n}% തീർന്നു", "now": ", ഇപ്പോൾ {n}%",
        "milestone": "മൈൽസ്റ്റോൺ ",
        "late": "*{a}* {days} വൈകി{done}", "not_started": "*{a}* തുടങ്ങിയിട്ടില്ല (പ്ലാൻ {d})",
        "behind": "*{a}* പിന്നിലാണ്{done}", "pace": ": ഈ രീതിയിൽ പോയാൽ {d}-ന് തീരും",
        "pace_today": ": ഇന്ന് തുടങ്ങിയാൽ {d}-ന് തീരും", "pushes": ". ഇതു കാരണം വൈകുന്നത്: {names}",
        "more": "വേറെ {n} എണ്ണം കൂടി.",
        "title": "⏱️ *{p}* ഷെഡ്യൂൾ",
        "finish_contract": "തീരാൻ സാധ്യത {f}-ന്, കരാർ തീയതിയേക്കാൾ ({t}) {days} വൈകി.",
        "finish_plan": "തീരാൻ സാധ്യത {f}-ന്, പ്ലാനിനേക്കാൾ ({t}) {days} വൈകി.",
        "where": "ഡാഷ്ബോർഡിൽ Planning › Schedule നോക്കുക.",
        "week": "📅 *{p}: ഈ ആഴ്ച* ({a} - {b})", "starts": "തുടങ്ങുന്നത്: ", "finishes": "തീരേണ്ടത്: ",
        "continues": "തുടരുന്നത്: ", "waiting": "⚠️ തുടങ്ങേണ്ടതായിരുന്നു: ", "week_late": "⚠️ വൈകിയത്: ",
        "send": "വർക്ക് അപ്ഡേറ്റ് പതിവുപോലെ അയക്കുക: ഷെഡ്യൂൾ അതിൽ നിന്ന് പുതുക്കും.",
    },
}


def _day(d: datetime.date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def _days(n: int, w: dict[str, str]) -> str:
    return w["day" if n == 1 else "days"].format(n=n)


def delay_message(project_name: str, schedule: dict[str, Any], language: str = "english") -> str | None:
    """The owner / PM note, or None when nothing is late or behind."""
    acts = [a for a in schedule["activities"] if a["state"] in (logic.LATE, logic.BEHIND)]
    if not acts:
        return None
    w = _WORDS[language]
    acts.sort(key=lambda a: (a["state"] != logic.LATE, -(a["slip_days"] or a["days_late"] or 0)))
    names = {a["id"]: a["name"] for a in schedule["activities"]}
    lines = []
    for a in acts[:3]:
        done = w["done"].format(n=a["progress"]) if a["progress"] is not None else ""
        not_started = not a["actual_start"] and not a["progress"]
        if a["state"] == logic.LATE:
            what = w["late"].format(a=a["name"], days=_days(a["days_late"], w), done=done)
        elif not_started:
            what = w["not_started"].format(a=a["name"], d=_day(a["start"]))
        else:
            what = w["behind"].format(a=a["name"], done=done)
        if a["forecast_end"] and a["slip_days"]:
            what += w["pace_today" if not_started else "pace"].format(d=_day(a["forecast_end"]))
        pushed = [names[x["id"]] for x in schedule["activities"] if x["pushed_days"] and any(
            p["id"] == a["id"] for p in x["after"])]
        if pushed:
            what += w["pushes"].format(names=", ".join(pushed[:3]))
        lines.append("• " + what + ".")
    more = len(acts) - 3
    if more > 0:
        lines.append("• " + w["more"].format(n=more))
    s = schedule["summary"]
    if s.get("forecast_finish") and s.get("slip_days"):
        lines.append(w["finish_contract" if s.get("contract_finish") else "finish_plan"].format(
            f=_day(s["forecast_finish"]), days=_days(s["slip_days"], w),
            t=_day(s.get("contract_finish") or s.get("planned_finish"))))
    return "\n".join([w["title"].format(p=project_name), *lines, w["where"]])


def week_message(project_name: str, schedule: dict[str, Any], today: datetime.date,
                 language: str = "english") -> str | None:
    """The Monday note: this week's work in order, and what is already late. None when the week is empty."""
    week_end = today + logic.DAY * 6
    late = [a for a in schedule["activities"] if a["state"] == logic.LATE]
    starting, running, finishing, waiting = [], [], [], []
    for a in schedule["activities"]:
        if not a["start"] or a["state"] in (logic.DONE, logic.LATE):
            continue
        if today <= a["start"] <= week_end:
            starting.append(a)
        elif a["start"] < today and a["end"] >= today:
            if not a["actual_start"] and not a["progress"]:
                waiting.append(a)  # should be running, has not started
            else:
                (finishing if a["end"] <= week_end else running).append(a)
    if not (starting or running or finishing or waiting or late):
        return None
    w = _WORDS[language]
    parts = []
    if starting:
        parts.append(w["starts"] + ", ".join(
            f"{a['name']} ({w['milestone'] if a['milestone'] else ''}{_day(a['start'])})" for a in starting[:5]))
    if finishing:
        parts.append(w["finishes"] + ", ".join(
            f"{a['name']} ({_day(a['end'])}{w['now'].format(n=a['progress']) if a['progress'] is not None else ''})"
            for a in finishing[:5]))
    if running:
        parts.append(w["continues"] + ", ".join(a["name"] for a in running[:5]))
    if waiting:
        parts.append(w["waiting"] + ", ".join(f"{a['name']} ({_day(a['start'])})" for a in waiting[:5]))
    if late:
        parts.append(w["week_late"] + ", ".join(f"{a['name']} ({_days(a['days_late'], w)})" for a in late[:5]))
    return "\n".join([w["week"].format(p=project_name, a=_day(today), b=_day(week_end)), *parts, w["send"]])


async def _people(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID, roles: tuple[str, ...]) -> list:
    """Active people with WhatsApp in these roles who are on the project (org-wide admins and owners always are)."""
    return (await conn.execute(text(
        "SELECT DISTINCT u.id FROM users u LEFT JOIN project_members m ON m.user_id = u.id AND m.project_id = :p "
        "WHERE u.organization_id = :org AND u.status = 'active' AND u.whatsapp_number IS NOT NULL "
        "AND upper(u.role) = ANY(:roles) AND (m.id IS NOT NULL OR upper(u.role) IN ('ADMIN', 'OWNER', 'SUPER_ADMIN'))"),
        {"org": org, "p": project_id, "roles": list(roles)})).scalars().all()


async def queue_schedule_reminders(conn: AsyncConnection, organization_id: uuid.UUID, today: datetime.date) -> int:
    from mesiri.application.procurement.alerts import language_of
    from mesiri.domains.schedule import store
    from mesiri.infrastructure.postgres.repositories.notifications import (
        PostgresNotificationRepository,
    )

    projects = (await conn.execute(text(
        "SELECT p.id, p.name FROM projects p WHERE p.organization_id = :org AND COALESCE(p.status, '') <> 'archived' "
        "AND p.stage NOT IN ('tender', 'closed') AND EXISTS (SELECT 1 FROM work_packages w WHERE w.project_id = p.id "
        "AND w.planned_start IS NOT NULL)"), {"org": organization_id})).mappings().all()
    languages = {row.id: language_of(row.reply_language) for row in (await conn.execute(text(
        "SELECT id, reply_language FROM users WHERE organization_id = :org"), {"org": organization_id})).all()}
    repo = PostgresNotificationRepository(conn)
    queued = 0
    for proj in projects:
        schedule = await store.load(conn, organization_id, proj["id"], today)
        notes = [(DELAY_RULE, {k: delay_message(proj["name"], schedule, k) for k in _WORDS}, MANAGER_ROLES)]
        if today.weekday() == 0:
            notes.append((WEEK_RULE, {k: week_message(proj["name"], schedule, today, k) for k in _WORDS}, WEEK_ROLES))
        for rule, note, roles in notes:
            if note["english"] is None:
                continue
            for user_id in await _people(conn, organization_id, proj["id"], roles):
                async with conn.begin_nested():
                    claimed = await repo.claim(
                        organization_id=organization_id, rule_key=rule, subject_id=f"{proj['id']}:{user_id}",
                        occurred_on=today, recipient_user_id=user_id, project_id=proj["id"], site_id=None,
                        payload={"message": note[languages[user_id]], "hold_until_window": True, "hold_days": 1})
                queued += 1 if claimed else 0
    return queued
