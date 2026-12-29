"""Quality checks, cube tests and snags (QC-01, asked in session by Ilan 29 Dec 2026: "build quality checks").

See docs/plans/quality-plan.md. Additive only:

- ``quality_checks``: one checklist gone through before key work (``number``: Q-1, Q-2... per project), where, its points
  and their answers (``points`` jsonb: text, answer ok / not_ok / na, note, photo, who, when, whether it was ever not ok),
  and who passed it.
- ``cube_tests``: one set of concrete cubes: where the concrete went, the grade, the day it was cast, and the strength
  at 7 and 28 days.
- ``tasks.kind``: ``task`` (every row today) or ``snag`` (a defect to fix before handover), and
  ``tasks.quality_check_id``: the check a snag came from. A snag is a task of a kind (tasks-plan.md section 3), so it has
  the same people, dates, places, photos and history.

Tenant row-level security like 0533. Downgrade refuses while there are checks, cube tests or snags.

Revision ID: 0572
Revises: 0571
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op

revision = "0572"
down_revision = "0571"
branch_labels = None
depends_on = None

_RULE = "mesiri_tenant() IS NULL OR organization_id = mesiri_tenant()"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE quality_checks (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            site_id uuid REFERENCES sites(id) ON DELETE SET NULL,
            place_id uuid REFERENCES location_nodes(id) ON DELETE SET NULL,
            number integer NOT NULL,
            checklist text NOT NULL,
            title text NOT NULL,
            points jsonb NOT NULL DEFAULT '[]'::jsonb,
            passed_at timestamptz,
            passed_by uuid REFERENCES users(id) ON DELETE SET NULL,
            created_by uuid REFERENCES users(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_quality_checks_project_number UNIQUE (project_id, number),
            CONSTRAINT ck_quality_checks_points CHECK (jsonb_typeof(points) = 'array')
        )""")
    op.execute("CREATE INDEX ix_quality_checks_org_project ON quality_checks (organization_id, project_id, created_at DESC)")
    op.execute("""
        CREATE TABLE cube_tests (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            site_id uuid REFERENCES sites(id) ON DELETE SET NULL,
            place_id uuid REFERENCES location_nodes(id) ON DELETE SET NULL,
            title text NOT NULL,
            grade integer NOT NULL,
            cast_on date NOT NULL,
            strength_7 numeric(6, 2),
            strength_28 numeric(6, 2),
            report_7_key text,
            report_28_key text,
            created_by uuid REFERENCES users(id) ON DELETE SET NULL,
            updated_by uuid REFERENCES users(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_cube_tests_grade CHECK (grade BETWEEN 5 AND 100),
            CONSTRAINT ck_cube_tests_strength CHECK ((strength_7 IS NULL OR strength_7 > 0)
                AND (strength_28 IS NULL OR strength_28 > 0))
        )""")
    op.execute("CREATE INDEX ix_cube_tests_org_project ON cube_tests (organization_id, project_id, cast_on DESC)")
    for table in ("quality_checks", "cube_tests"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({_RULE}) WITH CHECK ({_RULE})")
    op.execute("ALTER TABLE tasks ADD COLUMN kind text NOT NULL DEFAULT 'task', "
               "ADD COLUMN quality_check_id uuid REFERENCES quality_checks(id) ON DELETE SET NULL, "
               "ADD CONSTRAINT ck_tasks_kind CHECK (kind IN ('task', 'snag'))")


def downgrade() -> None:
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM quality_checks) OR EXISTS (SELECT 1 FROM cube_tests) "
               "OR EXISTS (SELECT 1 FROM tasks WHERE kind = 'snag') THEN "
               "RAISE EXCEPTION 'Quality checks, cube tests or snags exist; downgrading would lose them'; END IF; END $$")
    op.execute("ALTER TABLE tasks DROP CONSTRAINT ck_tasks_kind, DROP COLUMN quality_check_id, DROP COLUMN kind")
    op.execute("DROP TABLE cube_tests")
    op.execute("DROP TABLE quality_checks")
