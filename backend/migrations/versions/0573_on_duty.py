"""On-duty location for site engineers (MOB-26, asked in session by Ilan 29 Dec 2026: "Build on-duty mode").

See docs/plans/on-duty-plan.md. Additive only, and nothing records until a company turns it on:

- ``site_pins``: where a site is on the map and how far around it still counts as "at the site".
- ``duty_shifts``: one check-in to check-out of one person. The phone makes the id, so a check-in kept with no signal is
  saved once. At most one is open per person.
- ``duty_marks``: what was seen while on duty: at the site or how far from it, an update sent, a reason given. The
  distance is kept; the position itself never is.
- ``duty_consents``: who agreed to which wording of the notice, and when.

Tenant row-level security like 0533. Downgrade refuses while there are check-ins.

Revision ID: 0573
Revises: 0572
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op

revision = "0573"
down_revision = "0572"
branch_labels = None
depends_on = None

_RULE = "mesiri_tenant() IS NULL OR organization_id = mesiri_tenant()"
_TABLES = ("site_pins", "duty_shifts", "duty_marks", "duty_consents")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE site_pins (
            site_id uuid PRIMARY KEY REFERENCES sites(id) ON DELETE CASCADE,
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            lat numeric(9, 6) NOT NULL,
            lon numeric(9, 6) NOT NULL,
            radius_m integer NOT NULL DEFAULT 200,
            set_by uuid REFERENCES users(id) ON DELETE SET NULL,
            set_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_site_pins_where CHECK (lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180),
            CONSTRAINT ck_site_pins_radius CHECK (radius_m BETWEEN 50 AND 2000)
        )""")
    op.execute("CREATE INDEX ix_site_pins_org ON site_pins (organization_id)")
    op.execute("""
        CREATE TABLE duty_shifts (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            site_id uuid NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
            day date NOT NULL,
            started_at timestamptz NOT NULL,
            ended_at timestamptz,
            photo_key text,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_duty_shifts_order CHECK (ended_at IS NULL OR ended_at >= started_at)
        )""")
    op.execute("CREATE INDEX ix_duty_shifts_org_day ON duty_shifts (organization_id, day)")
    op.execute("CREATE UNIQUE INDEX uq_duty_shifts_open ON duty_shifts (user_id) WHERE ended_at IS NULL")
    op.execute("""
        CREATE TABLE duty_marks (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            shift_id uuid REFERENCES duty_shifts(id) ON DELETE CASCADE,
            project_id uuid REFERENCES projects(id) ON DELETE CASCADE,
            day date NOT NULL,
            kind text NOT NULL,
            at timestamptz NOT NULL,
            received_at timestamptz NOT NULL DEFAULT now(),
            state text NOT NULL,
            at_site_id uuid REFERENCES sites(id) ON DELETE SET NULL,
            distance_m integer,
            accuracy_m integer,
            mocked boolean NOT NULL DEFAULT false,
            what text,
            CONSTRAINT ck_duty_marks_kind CHECK (kind IN ('in', 'seen', 'sent', 'reason', 'out')),
            CONSTRAINT ck_duty_marks_state CHECK (state IN ('site', 'away', 'unknown'))
        )""")
    op.execute("CREATE INDEX ix_duty_marks_shift ON duty_marks (shift_id, at)")
    op.execute("CREATE INDEX ix_duty_marks_org_day ON duty_marks (organization_id, day, user_id)")
    op.execute("""
        CREATE TABLE duty_consents (
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            version integer NOT NULL,
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            agreed_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, version)
        )""")
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({_RULE}) WITH CHECK ({_RULE})")


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM duty_shifts) THEN "
               "RAISE EXCEPTION 'Check-ins exist; downgrading would lose them'; END IF; END $$")
    for table in reversed(_TABLES):
        op.execute(f"DROP TABLE {table}")
