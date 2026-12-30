"""SA-12: event alerts to the super admins: once, in one message, by SA-11's rules."""

from __future__ import annotations

import datetime as dt
from contextlib import asynccontextmanager
from typing import Any

import pytest

from mesiri.application.organizations import platform_events
from mesiri.application.organizations.platform_events import PlatformEvent
from mesiri.domains.organizations import platform_settings as spec
from mesiri.infrastructure.redis.client import FakeRedis
from runtime import ops_events
from runtime.ops_alerts import OpsAlerts
from runtime.ops_events import OpsEvents, note_undelivered, start_ops_events

AFTERNOON = dt.datetime(2026, 12, 30, 9, 0, tzinfo=dt.UTC)
NIGHT = dt.datetime(2026, 12, 30, 16, 5, tzinfo=dt.UTC)  # 21:35 in India
ADMIN = "919000000001"


class FakeSender:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.templates: list[tuple] = []

    async def send_text(self, _wa_id: str, body: str) -> bool:
        self.texts.append(body)
        return True

    async def send_template(self, _wa_id: str, *, name: str, language: str, body_params=()) -> bool:
        self.templates.append((name, tuple(body_params)))
        return True


class Alerts(OpsAlerts):
    def __init__(self, setting: dict | None = None, **kw: Any) -> None:
        super().__init__(db=None, redis=FakeRedis(), now=lambda: AFTERNOON, **kw)
        self._value = {**spec.DEFAULT_OPS_ALERTS, **(setting or {})}

    async def _settings_and_recipients(self):
        return self._value, frozenset({ADMIN})


class Db:
    @asynccontextmanager
    async def transaction(self):
        yield None


@pytest.fixture(autouse=True)
def happenings(monkeypatch):
    found = [PlatformEvent("a", "🆕 New company: Acme"), PlatformEvent("b", "📄 DPR late: Acme, Tower A")]

    async def fake_events(_conn, *, now):
        return found

    async def fake_summary(_conn, *, now):
        return "🌙 *Mesiri today*\nMessages: 42 from 9 people"

    monkeypatch.setattr(platform_events, "current_events", fake_events)
    monkeypatch.setattr(platform_events, "evening_summary", fake_summary)
    ops_events._undelivered.clear()
    yield found
    ops_events._undelivered.clear()


async def test_everything_new_is_one_message_and_told_once(happenings) -> None:
    sender = FakeSender()
    events = OpsEvents(Alerts(sender=sender), Db(), FakeRedis(), build="abc1234")
    assert await events.check(AFTERNOON) == 3
    [message] = sender.texts
    assert "New company: Acme" in message and "Tower A" in message and "abc1234" in message
    assert await events.check(AFTERNOON) == 0
    happenings.append(PlatformEvent("c", "🤝 Acme asked to continue with Mesiri"))
    assert await events.check(AFTERNOON) == 1
    assert len(sender.texts) == 2 and "New company" not in sender.texts[1]


async def test_failed_deliveries_are_counted_by_reason() -> None:
    sender = FakeSender()
    events = OpsEvents(Alerts(sender=sender), Db(), FakeRedis())
    for _ in range(3):
        note_undelivered(131042, "Business eligibility payment issue")
    await events.check(AFTERNOON)
    assert "did not deliver 3 messages: Business eligibility payment issue (131042)" in sender.texts[0]


async def test_the_webhook_feeds_the_failed_deliveries() -> None:
    from ingress.receiver import _log_failed_statuses

    status = {"id": "wamid.1", "status": "failed", "recipient_id": ADMIN,
              "errors": [{"code": 131026, "title": "Message undeliverable"}]}
    _log_failed_statuses({"entry": [{"changes": [{"field": "messages", "value": {"statuses": [status]}}]}]})
    assert ops_events._undelivered == {("131026", "Message undeliverable"): 1}


@pytest.mark.parametrize("off", [{"enabled": False}, {"events": False}])
async def test_the_switches_turn_it_off(off) -> None:
    sender = FakeSender()
    assert await OpsEvents(Alerts(off, sender=sender), Db(), FakeRedis()).check(NIGHT) == 0
    assert sender.texts == []


async def test_the_summary_is_asked_for_and_goes_once_after_half_past_nine() -> None:
    sender = FakeSender()
    events = OpsEvents(Alerts({"events": False, "evening_summary": True}, sender=sender), Db(), FakeRedis())
    await events.check(AFTERNOON)
    assert sender.texts == []
    await events.check(NIGHT)
    await events.check(NIGHT)
    assert sender.texts == ["🌙 *Mesiri today*\nMessages: 42 from 9 people"]


async def test_outside_the_window_the_template_carries_it() -> None:
    async def long_ago(_wa: str):
        return AFTERNOON - dt.timedelta(days=3)

    sender = FakeSender()
    alerts = Alerts(sender=sender, last_inbound_at=long_ago, approved_templates=frozenset({"mesiri_ops_alert"}))
    await OpsEvents(alerts, Db(), FakeRedis()).check(AFTERNOON)
    [(name, (service, summary))] = sender.templates
    assert (name, service) == ("mesiri_ops_alert", "update")
    assert "New company: Acme; " in summary and "\n" not in summary


def test_not_started_where_error_alerts_are_off(monkeypatch) -> None:
    alerts = Alerts(sender=FakeSender(), live=False)
    assert start_ops_events(alerts, None, None, build="x") is None
    monkeypatch.setenv("MESIRI_OPS_ALERTS", "off")
    assert start_ops_events(Alerts(sender=FakeSender()), None, None, build="x") is None
