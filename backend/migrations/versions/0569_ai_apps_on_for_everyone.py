"""AI apps on for every company (asked in session, 29 Nov 2026: "turn ai apps module on by default for everyone").

Data only, additive, as 0563 did for accounts: ``ai_apps`` is added to ``organization_settings.enabled_modules``
where that list is stored and lacks it, recorded in ``ai_apps_switched_on_0569`` so the downgrade takes it off
exactly there. A company with no stored list gets V1, which now includes ai_apps
(domains/organizations/settings.py). A platform admin can still switch it off per company.

What it turns on: people in the company can connect ChatGPT, Claude or Gemini to Mesiri, as themselves, after
signing in and tapping Allow (ai_connector/, docs/architecture/ai-connector.md). Nothing happens until someone does.

Revision ID: 0569
Revises: 0568
Create Date: 2026-11-29
"""

from __future__ import annotations

from alembic import op

revision = "0569"
down_revision = "0568"
branch_labels = None
depends_on = None

_RULE = "mesiri_tenant() IS NULL OR organization_id = mesiri_tenant()"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ai_apps_switched_on_0569 (
            organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
            switched_on_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("ALTER TABLE ai_apps_switched_on_0569 ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON ai_apps_switched_on_0569 USING ({_RULE}) WITH CHECK ({_RULE})")
    op.execute("""
        INSERT INTO ai_apps_switched_on_0569 (organization_id)
        SELECT organization_id FROM organization_settings
         WHERE key = 'enabled_modules'
           AND jsonb_typeof(value) = 'array'
           AND NOT value @> '["ai_apps"]'::jsonb""")
    op.execute("""
        UPDATE organization_settings s
           SET value = s.value || '["ai_apps"]'::jsonb, updated_at = now()
          FROM ai_apps_switched_on_0569 f
         WHERE s.organization_id = f.organization_id AND s.key = 'enabled_modules'""")


def downgrade() -> None:
    op.execute("""
        UPDATE organization_settings s
           SET value = COALESCE(
                   (SELECT jsonb_agg(m) FROM jsonb_array_elements(s.value) m WHERE m <> '"ai_apps"'::jsonb),
                   '[]'::jsonb),
               updated_at = now()
          FROM ai_apps_switched_on_0569 f
         WHERE s.organization_id = f.organization_id AND s.key = 'enabled_modules'""")
    op.execute("DROP TABLE IF EXISTS ai_apps_switched_on_0569")
