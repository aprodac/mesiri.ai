"""SA-12: which happenings a super admin is told about, without a database."""

from __future__ import annotations

import datetime as dt
import uuid

from mesiri.application.organizations.companies_overview import CompanyOverview, SetupProgress
from mesiri.application.organizations.platform_events import (
    company_events,
    cost_spike_event,
    flagged_signup_events,
    late_dpr_events,
    summary_text,
)

NOW = dt.datetime(2026, 12, 30, 17, 0, tzinfo=dt.UTC)  # 22:30 in India
TODAY = dt.date(2026, 12, 30)


def _company(name: str, **kw) -> CompanyOverview:
    base = dict(
        id=uuid.uuid4(), name=name, deployment_type="saas", db_route="default", status="trial",
        effective_status="trial", trial_started_at=NOW, trial_ends_at=NOW, trial_days_left=7,
        converted_at=None, signup_source="whatsapp", created_at=NOW - dt.timedelta(hours=1),
        updated_at=None,
        setup=SetupProgress(has_team=True, has_site=True, first_update_at=None, first_dpr_sent_at=None),
    )
    return CompanyOverview(**{**base, **kw})


def test_a_self_made_company_is_news_for_a_day() -> None:
    told = company_events(
        [
            _company("New"),
            _company("Old", created_at=NOW - dt.timedelta(days=2)),
            _company("Ours", signup_source="superadmin"),
            _company("Learner", signup_source="sandbox"),
        ],
        NOW,
    )
    assert [e.text for e in told] == ["🆕 New company: New (from WhatsApp)"]


def test_a_second_request_to_continue_is_told_again() -> None:
    c = _company("Acme", created_at=None, open_continue_requests=1, continue_requested_at="2026-12-30")
    later = _company("Acme", id=c.id, created_at=None, open_continue_requests=1, continue_requested_at="2027-01-05")
    [first], [second] = company_events([c], NOW), company_events([later], NOW)
    assert "asked to continue" in first.text
    assert first.key != second.key


def test_a_late_dpr_is_one_event_per_local_day() -> None:
    p = {"id": uuid.uuid4(), "name": "Tower A", "organization_name": "Acme",
         "reporting_timezone": "Asia/Kolkata", "dpr_send_deadline": "21:00"}
    [event] = late_dpr_events([p], NOW)
    assert event.key.endswith(":2026-12-30")
    assert "Acme, Tower A" in event.text and "21:00" in event.text


def test_repeated_flagged_tries_are_one_event_without_the_number() -> None:
    row = {"phone": "919876543210", "created_at": NOW, "outcome": "refused", "flags": ["many_phones_one_ip"]}
    a, b = flagged_signup_events([row, {**row, "created_at": NOW - dt.timedelta(hours=2)}])
    assert a.key == b.key
    assert "919876543210" not in a.text and "many phones one ip" in a.text and "refused" in a.text


def test_cost_spike_needs_both_a_floor_and_a_jump() -> None:
    usual = [{"day": TODAY - dt.timedelta(days=i), "total_cost_inr": 300} for i in range(1, 8)]
    assert cost_spike_event(599, usual, TODAY) is None  # not twice a usual day
    spike = cost_spike_event(700, usual, TODAY)
    assert spike is not None and "₹700" in spike.text and "₹300" in spike.text
    assert cost_spike_event(400, [], TODAY) is None  # small money is never a spike


def test_the_evening_summary_says_what_needs_a_person() -> None:
    overview = {
        "today": {"messages": 42, "active_people": 9, "active_companies": 4, "dprs_sent": 3,
                  "dprs_late": 1, "cost_inr": "1234.5"},
        "companies": {"active": 2, "trial": 5},
        "attention": [{"title": "DPRs late today", "count": 1}],
    }
    text = summary_text(overview)
    assert "42 from 9 people in 4 companies" in text and "3 sent, 1 late" in text
    assert "• DPRs late today: 1" in text
    assert "Needs you" not in summary_text({**overview, "attention": []})
