"""Console users and their tenant access (docs/specs/console-ui.md).

Users are global (not tenant rows), so no RLS here; access is checked in the API.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE users (
          id uuid PRIMARY KEY,
          email text NOT NULL,
          name text NOT NULL,
          password_hash text NOT NULL,
          role text NOT NULL CHECK (role IN ('admin', 'viewer')),
          is_active boolean NOT NULL DEFAULT true,
          created_at timestamptz NOT NULL DEFAULT now(),
          last_login_at timestamptz
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX uq_users_email ON users (lower(email))")
    op.execute(
        """
        CREATE TABLE user_tenants (
          user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          tenant_id text NOT NULL,
          PRIMARY KEY (user_id, tenant_id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_tenants")
    op.execute("DROP TABLE IF EXISTS users")
