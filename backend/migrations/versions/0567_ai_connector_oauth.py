"""AIC-01: Mesiri in ChatGPT, Claude and Gemini (MCP connector), the OAuth sign-in.

Asked 29 Nov 2026 and approved in session ("approved, build it with read-only first"). Design:
docs/architecture/ai-connector.md.

Additive only:

- ``oauth_clients``: an AI app that registered itself (OAuth dynamic client registration). No company:
  ChatGPT registers once and many companies' people sign in through it. Public clients (PKCE, no secret).
- ``oauth_codes``: a one-time sign-in code, kept as a hash, good for 5 minutes, with the PKCE challenge.
- ``oauth_grants``: one person's "yes" to one app: who, which company, which app, the scope (``read``),
  the refresh token as a hash, last used, revoked. Revoking a grant stops its tokens at the next call.
  Row level security by company, like every company table.

Revision ID: 0567
Revises: 0566
Create Date: 2026-11-29
"""

from __future__ import annotations

from alembic import op

revision = "0567"
down_revision = "0566"
branch_labels = None
depends_on = None

_RULE = "mesiri_tenant() IS NULL OR organization_id = mesiri_tenant()"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE oauth_clients (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            client_id text NOT NULL UNIQUE,
            client_name text NOT NULL DEFAULT '',
            redirect_uris jsonb NOT NULL DEFAULT '[]',
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE oauth_grants (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            client_id text NOT NULL REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
            scope text NOT NULL DEFAULT 'read',
            refresh_hash text,
            created_at timestamptz NOT NULL DEFAULT now(),
            last_used_at timestamptz,
            revoked_at timestamptz
        )""")
    op.execute("CREATE INDEX ix_oauth_grants_user ON oauth_grants (user_id) WHERE revoked_at IS NULL")
    op.execute("CREATE UNIQUE INDEX uq_oauth_grants_refresh ON oauth_grants (refresh_hash) WHERE refresh_hash IS NOT NULL")
    op.execute("ALTER TABLE oauth_grants ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON oauth_grants USING ({_RULE}) WITH CHECK ({_RULE})")
    op.execute("""
        CREATE TABLE oauth_codes (
            code_hash text PRIMARY KEY,
            grant_id uuid NOT NULL REFERENCES oauth_grants(id) ON DELETE CASCADE,
            redirect_uri text NOT NULL,
            code_challenge text NOT NULL,
            expires_at timestamptz NOT NULL,
            used_at timestamptz
        )""")


def downgrade() -> None:
    for table in ("oauth_codes", "oauth_grants", "oauth_clients"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
