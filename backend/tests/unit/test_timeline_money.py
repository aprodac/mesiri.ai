"""SEC-02: every record the timeline shows is either site work or money; a new one must be put on one side."""

from mesiri.events.consumers.timeline_projector import AGGREGATE_TABLES
from mesiri.infrastructure.postgres.repositories.timeline import MONEY_AGGREGATES

SITE_WORK = {"material_receipt", "material_usage", "labour_attendance_report", "activity", "site_issue"}


def test_every_timeline_record_is_site_work_or_money():
    assert set(AGGREGATE_TABLES) == SITE_WORK | MONEY_AGGREGATES
    assert not SITE_WORK & MONEY_AGGREGATES
