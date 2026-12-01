"""Abstract qualification flow overrides and worker action runs, with tenant RLS.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("qualification_flows", "qualification_runs")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE qualification_flows (
          id uuid PRIMARY KEY,
          tenant_id text NOT NULL,
          pack_id text NOT NULL,
          name text NOT NULL,
          flow jsonb NOT NULL DEFAULT '[]'::jsonb,
          rules jsonb NOT NULL DEFAULT '[]'::jsonb,
          lead_rules jsonb NOT NULL DEFAULT '[]'::jsonb,
          computed jsonb NOT NULL DEFAULT '[]'::jsonb,
          is_active boolean NOT NULL DEFAULT false,
          updated_by text,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT uq_qualification_flows_tenant_pack UNIQUE (tenant_id, pack_id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE qualification_runs (
          id uuid PRIMARY KEY,
          tenant_id text NOT NULL,
          pack_id text NOT NULL,
          lead_id text,
          action text NOT NULL,
          status text NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
          payload jsonb NOT NULL DEFAULT '{}'::jsonb,
          result jsonb NOT NULL DEFAULT '{}'::jsonb,
          actor_email text,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_qualification_runs_tenant_created"
        " ON qualification_runs (tenant_id, created_at DESC)"
    )
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
              USING (tenant_id = current_setting('app.tenant_id', true))
              WITH CHECK (tenant_id = current_setting('app.tenant_id', true))
            """
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO orchestrator_app")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
