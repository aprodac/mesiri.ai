"""A client can be switched off (WEB-97): kept with its projects and bills, no longer offered for a new contract.

Additive only: ``clients.active``, true for every client there is.

Revision ID: 0574
Revises: 0573
Create Date: 2026-12-30
"""

from __future__ import annotations

from alembic import op

revision = "0574"
down_revision = "0573"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE clients ADD COLUMN active boolean NOT NULL DEFAULT true")


def downgrade() -> None:
    op.execute("ALTER TABLE clients DROP COLUMN active")
