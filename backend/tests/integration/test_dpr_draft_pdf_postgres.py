"""BE-43: a site report's PDF made while it was a draft is made again once the report is confirmed, so it carries
the AI summary; a draft's is not (integration, real Postgres). Every test rolls back."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import text

from mesiri.application.organizations.create_company import NewCompany, create_company
from mesiri.infrastructure.postgres.repositories.dpr import DRAFT_PDF_SUFFIX, PostgresDprRepository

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


async def test_a_drafts_pdf_waits_again_once_the_report_is_confirmed(conn) -> None:
    company = await create_company(conn, NewCompany(
        name="Draft PDF", owner_name="Owner", owner_phone=f"+91 9{uuid.uuid4().int % 10**9:09d}",
        project_name="P", site_name="S"))
    # Only this test's versions count.
    await conn.execute(text("UPDATE daily_report_versions SET rendered_object_key = 'dpr/other.pdf'"))
    report, version = uuid.uuid4(), uuid.uuid4()
    ids = {"r": report, "v": version, "org": company.organization_id, "p": company.project_id,
           "s": company.site_id, "d": dt.date(2026, 10, 20)}
    await conn.execute(text("INSERT INTO daily_reports (id, organization_id, project_id, site_id, level, report_date, status) "
                            "VALUES (:r, :org, :p, :s, 'SITE', :d, 'DRAFT')"), ids)
    await conn.execute(text("INSERT INTO daily_report_versions (id, daily_report_id, version_no, payload) "
                            "VALUES (:v, :r, 1, '{}')"), ids)
    await conn.execute(text("UPDATE daily_reports SET current_version_id = :v WHERE id = :r"), ids)
    repo = PostgresDprRepository(conn)

    async def waiting():
        return [(r["version_id"], r["frozen"]) for r in await repo.list_unrendered_versions()]

    assert await waiting() == [(version, False)]
    await repo.set_rendered_object_key(version_id=version, object_key=f"dpr/{report}/{version}{DRAFT_PDF_SUFFIX}")
    assert await waiting() == []

    await conn.execute(text("UPDATE daily_reports SET status = 'APPROVED' WHERE id = :r"), ids)
    assert await waiting() == [(version, True)]
    await repo.set_rendered_object_key(version_id=version, object_key=f"dpr/{report}/{version}.pdf")
    assert await waiting() == []
