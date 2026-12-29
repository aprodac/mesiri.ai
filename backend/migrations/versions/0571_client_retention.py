"""Retention tracker (UXA-12): when a client's retention falls due, and the money when it comes back.

Every RA bill already stores the retention the client held. Two things were missing:

- ``project_contracts.defects_end_on``: the day the contract's defects period ends, when the retention is due. Empty
  for every existing contract (the page then shows an estimate from the planned finish, marked as one).
- ``client_receipts.kind`` may be ``retention``: held money the client released. Never set against a bill.

Additive: a new empty column and one more allowed value; no existing row changes.

Revision ID: 0571
Revises: 0570
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op

revision = "0571"
down_revision = "0570"
branch_labels = None
depends_on = None


def _kinds(kinds: str) -> None:
    op.execute("ALTER TABLE client_receipts DROP CONSTRAINT ck_client_receipts_kind")
    op.execute(f"ALTER TABLE client_receipts ADD CONSTRAINT ck_client_receipts_kind CHECK (kind IN ({kinds}))")


def upgrade() -> None:
    op.execute("ALTER TABLE project_contracts ADD COLUMN defects_end_on date")
    _kinds("'bill', 'on_account', 'advance', 'retention'")


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM client_receipts WHERE kind = 'retention') THEN "
               "RAISE EXCEPTION 'Retention receipts exist; downgrading would lose what they were for'; END IF; END $$")
    _kinds("'bill', 'on_account', 'advance'")
    op.execute("ALTER TABLE project_contracts DROP COLUMN defects_end_on")
