"""Knowledge base (ADR-007, ADR-022, ADR-024): documents and embedded chunks per tenant + pack.

Embeddings are OpenAI text-embedding-3-small (1536 dims). `embedding` is nullable so documents
can be ingested and keyword-searched before an embedding key is configured; `tsv` backs that
keyword search. Tenant RLS as in 0002.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("knowledge_documents", "knowledge_chunks")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE knowledge_documents (
          id uuid PRIMARY KEY,
          tenant_id text NOT NULL,
          pack_id text NOT NULL,
          source text NOT NULL CHECK (source IN ('pack_folder', 'upload', 'url')),
          uri text NOT NULL,
          kind text NOT NULL CHECK (kind IN ('approved_answer', 'reference')),
          category text,
          title text NOT NULL,
          content_hash text NOT NULL,
          is_placeholder boolean NOT NULL DEFAULT false,
          chunk_count integer NOT NULL DEFAULT 0,
          embedding_model text,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT uq_knowledge_documents_uri UNIQUE (tenant_id, pack_id, uri)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE knowledge_chunks (
          id uuid PRIMARY KEY,
          tenant_id text NOT NULL,
          pack_id text NOT NULL,
          document_id uuid NOT NULL REFERENCES knowledge_documents (id) ON DELETE CASCADE,
          ordinal integer NOT NULL,
          text text NOT NULL,
          embedding vector(1536),
          embedding_model text,
          tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
          created_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT uq_knowledge_chunks_ordinal UNIQUE (document_id, ordinal)
        )
        """
    )
    op.execute("CREATE INDEX ix_knowledge_chunks_scope ON knowledge_chunks (tenant_id, pack_id)")
    op.execute("CREATE INDEX ix_knowledge_chunks_tsv ON knowledge_chunks USING gin (tsv)")
    op.execute(
        "CREATE INDEX ix_knowledge_chunks_embedding ON knowledge_chunks"
        " USING hnsw (embedding vector_cosine_ops)"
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
