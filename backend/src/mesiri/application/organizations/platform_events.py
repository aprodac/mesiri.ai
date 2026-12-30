"""What a super admin should hear about on WhatsApp (SA-12), beyond errors.

The same rules and reads as the control panel's Overview (SA-18), so the two
can't disagree: late DPRs, open "continue with Mesiri" requests and company
status come from there; the signup flags from `signup_attempts` (SS-09); cost
from the usage-cost repository (SA-05).

Each event carries a `key` naming that one happening ("this project's DPR for
this day"). The sender (assistant: runtime/ops_events.py) sends a key once.
Read-only, and the rules are pure so they test without a database.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from mesiri.application.automations.scheduling import local_now
from mesiri.application.organizations.companies_overview import CompanyOverview, list_companies
from mesiri.application.organizations.platform_overview import late_dprs, platform_overview
from mesiri.application.projects.auto_dpr import send_deadline_or_default
from mesiri.infrastructure.postgres.repositories.platform_activity import (
    PostgresPlatformActivityRepository,
)
from mesiri.infrastructure.postgres.repositories.usage_costs import PostgresUsageCostRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

_INDIA = ZoneInfo("Asia/Kolkata")

#: How far back a signup is still news. Longer than any restart, shorter than the sender's memory of it.
SIGNUP_LOOKBACK = dt.timedelta(hours=24)
#: Companies people create themselves; one a super admin created is not news to them.
SELF_SERVE_SOURCES = frozenset({"whatsapp", "web", "api"})
#: Today's cost is a spike when it is both this much and this many times a usual day (the 7 days before).
COST_SPIKE_MIN_INR = 500.0
COST_SPIKE_TIMES = 2.0
COST_BASELINE_DAYS = 7


@dataclass(frozen=True, slots=True)
class PlatformEvent:
    key: str
    text: str


def late_dpr_events(late: list[dict[str, Any]], now: dt.datetime) -> list[PlatformEvent]:
    out = []
    for p in late:
        day = local_now(timezone_name=p["reporting_timezone"] or "UTC", now_utc=now).date()
        due = send_deadline_or_default(p["dpr_send_deadline"])
        out.append(
            PlatformEvent(
                f"late_dpr:{p['id']}:{day.isoformat()}",
                f"📄 DPR late: {p['organization_name']}, {p['name']} (due {due}, not sent)",
            )
        )
    return out


def company_events(companies: list[CompanyOverview], now: dt.datetime) -> list[PlatformEvent]:
    out = []
    for c in companies:
        if (
            c.signup_source in SELF_SERVE_SOURCES
            and c.created_at is not None
            and now - c.created_at <= SIGNUP_LOOKBACK
        ):
            how = "WhatsApp" if c.signup_source == "whatsapp" else c.signup_source
            out.append(PlatformEvent(f"signup:{c.id}", f"🆕 New company: {c.name} (from {how})"))
        if c.open_continue_requests > 0:
            # A second request later is a new event; the same open one is not.
            out.append(
                PlatformEvent(
                    f"continue:{c.id}:{c.continue_requested_at or ''}",
                    f"🤝 {c.name} asked to continue with Mesiri",
                )
            )
    return out


def flagged_signup_events(rows: list[dict[str, Any]]) -> list[PlatformEvent]:
    """One per attempt that earned a flag. The number stays out: the control panel has it."""
    out = []
    for r in rows:
        flags = ", ".join(str(f).replace("_", " ") for f in r["flags"])
        what = "refused" if r["outcome"] == "refused" else "let through"
        # Per number, day and flags: someone trying ten times is one event.
        day = r["created_at"].astimezone(_INDIA).date().isoformat()
        out.append(
            PlatformEvent(
                f"flagged:{r['phone']}:{day}:{flags}",
                f"🚩 Suspicious signup ({flags}), {what}",
            )
        )
    return out


def cost_spike_event(
    today_inr: float, days: list[dict[str, Any]], today: dt.date
) -> PlatformEvent | None:
    """`days` are per-day costs; days with none count as zero."""
    first = today - dt.timedelta(days=COST_BASELINE_DAYS)
    before = sum(float(d["total_cost_inr"] or 0) for d in days if first <= d["day"] < today)
    usual = before / COST_BASELINE_DAYS
    if today_inr < COST_SPIKE_MIN_INR or today_inr < usual * COST_SPIKE_TIMES:
        return None
    return PlatformEvent(
        f"cost:{today.isoformat()}",
        f"💸 Cost today is ₹{today_inr:,.0f}; a usual day is ₹{usual:,.0f}",
    )


async def current_events(
    conn: AsyncConnection, *, now: dt.datetime | None = None
) -> list[PlatformEvent]:
    """Everything true now that a super admin should have heard about."""
    now = now or dt.datetime.now(dt.UTC)
    today = now.astimezone(_INDIA).date()
    late, _due, _sent = late_dprs(await PostgresPlatformActivityRepository(conn).dpr_projects(), now)
    flagged = (
        await conn.execute(
            sa.text(
                "SELECT phone, created_at, outcome, flags FROM signup_attempts"
                " WHERE created_at >= :since AND cardinality(flags) > 0 ORDER BY created_at"
            ),
            {"since": now - SIGNUP_LOOKBACK},
        )
    ).mappings()
    flagged_rows = [dict(r) for r in flagged]
    since = dt.datetime.combine(
        today - dt.timedelta(days=COST_BASELINE_DAYS), dt.time.min, tzinfo=_INDIA
    )
    days = await PostgresUsageCostRepository(conn).costs_by_day(
        since=since, until=None, organization_id=None
    )
    today_inr = sum(float(d["total_cost_inr"] or 0) for d in days if d["day"] == today)
    spike = cost_spike_event(today_inr, days, today)
    return [
        *company_events(await list_companies(conn, now=now), now),
        *flagged_signup_events(flagged_rows),
        *late_dpr_events(late, now),
        *([spike] if spike else []),
    ]


def summary_text(overview: dict[str, Any]) -> str:
    """The evening summary: the Overview's own numbers. Pure."""
    t, c = overview["today"], overview["companies"]
    lines = [
        "🌙 *Mesiri today*",
        f"Messages: {t['messages']} from {t['active_people']} people in {t['active_companies']} companies",
        f"DPRs: {t['dprs_sent']} sent" + (f", {t['dprs_late']} late" if t["dprs_late"] else ""),
        f"Companies: {c['active']} paying, {c['trial']} on trial",
        f"Cost: ₹{float(t['cost_inr'] or 0):,.0f}",
    ]
    if overview["attention"]:
        lines += ["", "*Needs you*"]
        lines += [f"• {i['title']}: {i['count']}" for i in overview["attention"]]
    return "\n".join(lines)


async def evening_summary(conn: AsyncConnection, *, now: dt.datetime | None = None) -> str:
    return summary_text(await platform_overview(conn, now=now))
