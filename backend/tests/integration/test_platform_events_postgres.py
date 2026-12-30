"""SA-12: the super admins' events read from a real Postgres (integration), rolled back."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from mesiri.application.organizations.platform_events import current_events, evening_summary

pytestmark = pytest.mark.integration


@pytest.fixture
async def conn():
    from sqlalchemy.ext.asyncio import create_async_engine

    from mesiri.bootstrap.settings import Settings

    engine = create_async_engine(Settings().postgres.dsn())
    async with engine.connect() as connection:
        tx = await connection.begin()
        yield connection
        await tx.rollback()
    await engine.dispose()


async def test_signup_flag_and_cost_are_events(conn) -> None:
    org = uuid.uuid4()
    name = f"Events Builders {org.hex[:6]}"
    await conn.execute(
        text(
            "INSERT INTO organizations (id, name, deployment_type, db_route, status, signup_source,"
            " trial_started_at, trial_ends_at) VALUES (:id, :name, 'local', 'default', 'trial', 'web',"
            " now(), now() + interval '7 days')"
        ),
        {"id": org, "name": name},
    )
    await conn.execute(
        text(
            "INSERT INTO signup_attempts (id, phone, signup_source, outcome, flags)"
            " VALUES (gen_random_uuid(), '919800000777', 'web', 'allowed', ARRAY['events_test_flag'])"
        )
    )
    await conn.execute(
        text(
            "INSERT INTO provider_executions (id, stage, provider, operation, metered, cost_inr)"
            " VALUES (gen_random_uuid(), 'test', 'openai', 'chat', true, 900000)"
        )
    )
    texts = [e.text for e in await current_events(conn)]
    assert f"🆕 New company: {name} (from web)" in texts
    assert "🚩 Suspicious signup (events test flag), let through" in texts
    assert any(t.startswith("💸 Cost today") for t in texts)
    assert "*Mesiri today*" in await evening_summary(conn)
