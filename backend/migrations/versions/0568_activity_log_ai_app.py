"""AIC-02: the Activity log names changes made from ChatGPT, Claude or Gemini (source ``ai_app``).

Widens one CHECK constraint; no row changes. Downgrade relabels ``ai_app`` rows ``web`` (they were made through the
API as that person) before putting the old constraint back.

Revision ID: 0568
Revises: 0567
Create Date: 2026-11-29
"""

from __future__ import annotations

from alembic import op

revision = "0568"
down_revision = "0567"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE activity_log DROP CONSTRAINT IF EXISTS ck_activity_log_source")
    op.execute("ALTER TABLE activity_log ADD CONSTRAINT ck_activity_log_source "
               "CHECK (source IN ('web', 'whatsapp', 'ai_app'))")


def downgrade() -> None:
    op.execute("UPDATE activity_log SET source = 'web' WHERE source = 'ai_app'")
    op.execute("ALTER TABLE activity_log DROP CONSTRAINT IF EXISTS ck_activity_log_source")
    op.execute("ALTER TABLE activity_log ADD CONSTRAINT ck_activity_log_source CHECK (source IN ('web', 'whatsapp'))")
