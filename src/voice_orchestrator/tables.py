"""SQLAlchemy Core table definitions for queries. Schema is owned by the hand-written migrations;
never autogenerate from this file."""

from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, Table, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

metadata = MetaData()

lead_imports = Table(
    "lead_imports",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("tenant_id", Text, nullable=False),
    Column("pack_id", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("report", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
)

leads = Table(
    "leads",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("tenant_id", Text, nullable=False),
    Column("pack_id", Text, nullable=False),
    Column("external_id", Text),
    Column("phone_e164", Text),
    Column("first_name", Text),
    Column("last_name", Text),
    Column("state", Text),
    Column("timezone", Text),
    Column("consent", Boolean),
    Column("attributes", JSONB, nullable=False),
    Column("status", Text, nullable=False),
    Column("reason_codes", ARRAY(Text), nullable=False),
    Column("raw", JSONB, nullable=False),
    Column("import_id", UUID(as_uuid=True)),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

dnc_numbers = Table(
    "dnc_numbers",
    metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("phone_e164", Text, primary_key=True),
    Column("source", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
)

users = Table(
    "users",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("email", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("is_active", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("last_login_at", DateTime(timezone=True)),
)

user_tenants = Table(
    "user_tenants",
    metadata,
    Column("user_id", UUID(as_uuid=True), primary_key=True),
    Column("tenant_id", Text, primary_key=True),
)

calls = Table(
    "calls",
    metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("conversation_id", Text, primary_key=True),
    Column("lead_id", Text),
    Column("pack_id", Text, nullable=False),
    Column("pack_version", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("slots", JSONB, nullable=False),
    Column("objections", ARRAY(Text), nullable=False),
    Column("qualified", Boolean),
    Column("disqualify_reason", Text),
    Column("outcome", Text),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

decisions = Table(
    "decisions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("tenant_id", Text, nullable=False),
    Column("conversation_id", Text, nullable=False),
    Column("event", Text, nullable=False),
    Column("intent", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("is_fallback", Boolean, nullable=False),
    Column("latency_ms", Integer, nullable=False),
    Column("request", JSONB, nullable=False),
    Column("response", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

qualification_flows = Table(
    "qualification_flows",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("tenant_id", Text, nullable=False),
    Column("pack_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("flow", JSONB, nullable=False),
    Column("rules", JSONB, nullable=False),
    Column("lead_rules", JSONB, nullable=False),
    Column("computed", JSONB, nullable=False),
    Column("is_active", Boolean, nullable=False),
    Column("updated_by", Text),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

qualification_runs = Table(
    "qualification_runs",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("tenant_id", Text, nullable=False),
    Column("pack_id", Text, nullable=False),
    Column("lead_id", Text),
    Column("action", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("result", JSONB, nullable=False),
    Column("actor_email", Text),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

# Knowledge (migration 0006). Chunk embeddings and the tsvector are queried with SQL text in
# voice_orchestrator.knowledge.store (no pgvector SQLAlchemy type needed).
knowledge_documents = Table(
    "knowledge_documents",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("tenant_id", Text, nullable=False),
    Column("pack_id", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("uri", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("category", Text),
    Column("title", Text, nullable=False),
    Column("content_hash", Text, nullable=False),
    Column("is_placeholder", Boolean, nullable=False),
    Column("chunk_count", Integer, nullable=False),
    Column("embedding_model", Text),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)
