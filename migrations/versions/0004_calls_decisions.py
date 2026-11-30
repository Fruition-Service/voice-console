"""Calls and decisions: write-through of Redis call state (ADR-006) and every decide_next_step
request/response with its latency (contracts-v1 §1). Tenant RLS as in 0002.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("calls", "decisions")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE calls (
          tenant_id text NOT NULL,
          conversation_id text NOT NULL,
          lead_id text,
          pack_id text NOT NULL,
          pack_version text NOT NULL,
          state text NOT NULL,
          slots jsonb NOT NULL DEFAULT '{}'::jsonb,
          objections text[] NOT NULL DEFAULT '{}',
          qualified boolean,
          disqualify_reason text,
          outcome text,
          started_at timestamptz NOT NULL,
          updated_at timestamptz NOT NULL,
          PRIMARY KEY (tenant_id, conversation_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_calls_tenant_started ON calls (tenant_id, started_at DESC)")
    op.execute(
        """
        CREATE TABLE decisions (
          id uuid PRIMARY KEY,
          tenant_id text NOT NULL,
          conversation_id text NOT NULL,
          event text NOT NULL,
          intent text NOT NULL,
          state text NOT NULL,
          is_fallback boolean NOT NULL,
          latency_ms integer NOT NULL,
          request jsonb NOT NULL,
          response jsonb NOT NULL,
          created_at timestamptz NOT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_decisions_conversation"
        " ON decisions (tenant_id, conversation_id, created_at)"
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
