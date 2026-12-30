"""Event alerts to the super admins on WhatsApp (SA-12).

SA-11 (ops_alerts.py) sends errors. This sends what is not an error but wants a
person: a DPR past its time, a new company, a flagged signup, an owner asking to
continue, a cost spike, messages Meta took but could not deliver, and a new
version going live. The rules are in application/organizations/platform_events.py.

- Checked every 5 minutes by the app. Everything new goes in ONE message.
- Each event is claimed in Redis before it is sent, so several app processes
  and restarts send it once.
- Same people, mute, 24 h window, template and team-group fallback as SA-11,
  and the same switches. `events` in the `ops_alerts` platform setting turns
  these off alone; `evening_summary` (off by default) adds a summary at 9:30 pm.
- Meta reports a failed delivery on the webhook, to whichever app process gets
  it; each process keeps its own count and sends it on its next check, one
  message per error code per day.

A deploy that FAILS never starts this code, so it cannot be told from here: the
deploy workflow's own "Notify failure" step does that.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging
from typing import Any
from zoneinfo import ZoneInfo

from runtime.ops_alerts import OpsAlerts, alerts_switched_off

_log = logging.getLogger("mesiri.ops_events")

CHECK_EVERY_SECONDS = 300
_START_DELAY_SECONDS = 60
#: Longer than anything stays open unanswered for; an open request is told again after this.
_REMEMBER_SECONDS = 30 * 24 * 3600
_SUMMARY_AT = dt.time(21, 30)
_MAX_LINES = 12
_INDIA = ZoneInfo("Asia/Kolkata")

#: (code, title) -> how many, since this process last told anyone.
_undelivered: dict[tuple[str, str], int] = {}


def note_undelivered(code: Any, title: Any) -> None:
    """One message Meta accepted and then reported as failed."""
    key = (str(code or "?"), str(title or "no reason given")[:120])
    if key in _undelivered or len(_undelivered) < 50:
        _undelivered[key] = _undelivered.get(key, 0) + 1


class OpsEvents:
    def __init__(self, alerts: OpsAlerts, db: Any, redis: Any, *, build: str = "unknown") -> None:
        self._alerts = alerts
        self._db = db
        self._redis = redis
        self._build = build

    async def check(self, now: dt.datetime | None = None) -> int:
        """Send what is new; returns how many events that was."""
        now = now or dt.datetime.now(dt.UTC)
        setting = await self._alerts.setting()
        if not setting.get("enabled", True):
            return 0
        lines = await self._new_lines(now) if setting.get("events", True) else []
        if lines:
            shown = lines[:_MAX_LINES]
            if len(lines) > _MAX_LINES:
                shown.append(f"…and {len(lines) - _MAX_LINES} more in the control panel")
            await self._alerts.tell("\n".join(["🔔 *Mesiri update*", *shown]), "; ".join(shown))
        if setting.get("evening_summary", False):
            await self._summary(now)
        return len(lines)

    async def _new_lines(self, now: dt.datetime) -> list[str]:
        from mesiri.application.organizations.platform_events import current_events
        from mesiri.infrastructure.postgres.tenant import tenant_scope

        with tenant_scope(None):
            async with self._db.transaction() as conn:
                events = [(e.key, e.text) for e in await current_events(conn, now=now)]
        today = now.astimezone(_INDIA).date().isoformat()
        for (code, title), count in list(_undelivered.items()):
            many = "1 message" if count == 1 else f"{count} messages"
            events.append(
                (f"undelivered:{code}:{today}", f"📵 WhatsApp did not deliver {many}: {title} ({code})")
            )
        _undelivered.clear()
        if self._build != "unknown":
            events.append((f"deploy:{self._build}", f"🚀 New version is live ({self._build})"))
        return [text for key, text in events if await self._claim(key)]

    async def _summary(self, now: dt.datetime) -> None:
        local = now.astimezone(_INDIA)
        if local.time() < _SUMMARY_AT or not await self._claim(f"summary:{local.date().isoformat()}"):
            return
        from mesiri.application.organizations.platform_events import evening_summary
        from mesiri.infrastructure.postgres.tenant import tenant_scope

        with tenant_scope(None):
            async with self._db.transaction() as conn:
                text = await evening_summary(conn, now=now)
        await self._alerts.tell(text, text)

    async def _claim(self, key: str) -> bool:
        # Hashed: a flagged signup's key holds a phone number.
        name = hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()
        return await self._redis.set_if_absent(f"ops_event:{name}", "1", ttl_seconds=_REMEMBER_SECONDS)


async def ops_events_loop(events: OpsEvents) -> None:
    """Forever; one bad check never stops the next."""
    await asyncio.sleep(_START_DELAY_SECONDS)
    while True:
        try:
            await events.check()
        except Exception:  # noqa: BLE001
            _log.warning("ops_events.check_failed", exc_info=True)
        await asyncio.sleep(CHECK_EVERY_SECONDS)


def start_ops_events(alerts: OpsAlerts | None, db: Any, redis: Any, *, build: str) -> asyncio.Task | None:
    """None where error alerts are off too: tests, local runs, staging."""
    if alerts is None or not alerts.live or alerts_switched_off():
        return None
    return asyncio.create_task(ops_events_loop(OpsEvents(alerts, db, redis, build=build)))
