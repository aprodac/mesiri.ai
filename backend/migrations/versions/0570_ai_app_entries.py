"""AIC-06: entries people send from an AI app (ChatGPT, Claude, Gemini), and what the reviewer decided.

Asked and decided in session by Ilan, 29 Dec 2026: "hold until accepted", then "let it be choosable or configurable"
(the company setting ``ai_app_entries``). Design: docs/architecture/ai-connector.md.

Additive only. One row per write: the API call as it will be made (route, params, body), what it says in words, and
its state. While a row is ``pending`` nothing is in the company's records: the call is made when a reviewer accepts.

Revision ID: 0570
Revises: 0569
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op

revision = "0570"
down_revision = "0569"
branch_labels = None
depends_on = None

_RULE = "mesiri_tenant() IS NULL OR organization_id = mesiri_tenant()"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ai_app_entries (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            app_name text NOT NULL DEFAULT '',
            tool text NOT NULL,
            title text NOT NULL,
            method text NOT NULL,
            path text NOT NULL,
            params jsonb NOT NULL DEFAULT '{}'::jsonb,
            body jsonb NOT NULL DEFAULT '{}'::jsonb,
            fingerprint text NOT NULL,
            project_id uuid REFERENCES projects(id) ON DELETE SET NULL,
            site_id uuid REFERENCES sites(id) ON DELETE SET NULL,
            review_group text NOT NULL,
            mode text NOT NULL,
            status text NOT NULL,
            lines jsonb NOT NULL DEFAULT '[]'::jsonb,
            said text,
            flags jsonb NOT NULL DEFAULT '[]'::jsonb,
            amount numeric,
            record_id text,
            error text,
            photo bytea,
            photo_type text,
            decided_by uuid REFERENCES users(id) ON DELETE SET NULL,
            decided_at timestamptz,
            reason text,
            seen_at timestamptz,
            claimed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_ai_app_entries_group CHECK (review_group IN ('site', 'expense', 'money')),
            CONSTRAINT ck_ai_app_entries_mode CHECK (mode IN ('hold', 'count', 'own')),
            CONSTRAINT ck_ai_app_entries_status CHECK (status IN
                ('pending', 'saving', 'unchecked', 'accepted', 'saved', 'sent_back', 'withdrawn', 'refused'))
        )""")
    op.execute("CREATE INDEX ix_ai_app_entries_waiting ON ai_app_entries (organization_id, created_at) "
               "WHERE status IN ('pending', 'saving', 'unchecked')")
    op.execute("CREATE INDEX ix_ai_app_entries_user ON ai_app_entries (user_id, created_at DESC)")
    op.execute("CREATE INDEX ix_ai_app_entries_same ON ai_app_entries (user_id, fingerprint, created_at DESC)")
    op.execute("ALTER TABLE ai_app_entries ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON ai_app_entries USING ({_RULE}) WITH CHECK ({_RULE})")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai_app_entries")
