"""Leads, lead imports and the tenant do-not-call list, with row-level security (ADR-008, ADR-021).

The app connects as the owner but runs tenant work under the NOLOGIN role `orchestrator_app`
(SET LOCAL ROLE), so RLS applies even when the login role is a superuser.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("lead_imports", "leads", "dnc_numbers")


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'orchestrator_app') THEN
            CREATE ROLE orchestrator_app NOLOGIN;
          END IF;
        END $$;
        """
    )
    op.execute(
        """
        CREATE TABLE lead_imports (
          id uuid PRIMARY KEY,
          tenant_id text NOT NULL,
          pack_id text NOT NULL,
          source text NOT NULL,
          report jsonb NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_lead_imports_tenant ON lead_imports (tenant_id, created_at DESC)")
    op.execute(
        """
        CREATE TABLE leads (
          id uuid PRIMARY KEY,
          tenant_id text NOT NULL,
          pack_id text NOT NULL,
          external_id text,
          phone_e164 text,
          first_name text,
          last_name text,
          state text,
          timezone text,
          consent boolean,
          attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
          status text NOT NULL CHECK (status IN ('ready', 'rejected', 'called', 'done')),
          reason_codes text[] NOT NULL DEFAULT '{}',
          raw jsonb NOT NULL DEFAULT '{}'::jsonb,
          import_id uuid REFERENCES lead_imports (id),
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT uq_leads_tenant_external UNIQUE (tenant_id, external_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_leads_tenant_phone ON leads (tenant_id, phone_e164)")
    op.execute("CREATE INDEX ix_leads_tenant_status ON leads (tenant_id, status)")
    op.execute(
        """
        CREATE TABLE dnc_numbers (
          tenant_id text NOT NULL,
          phone_e164 text NOT NULL,
          source text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (tenant_id, phone_e164)
        )
        """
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
