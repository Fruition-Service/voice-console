"""Knowledge sources and our pgvector store (ADR-007, ADR-022, ADR-024).

FROZEN at contracts 2.0.0 (2026-12-02). Changes need a new ADR and a major version bump.

Two kinds of knowledge, both namespaced per tenant + pack (RLS):
- approved answers: looked up by category, spoken verbatim (usually from lines.yaml);
- reference documents: chunked, embedded, vector-searched inside decide_next_step for
  questions, returned as DecisionResponse.context (never spoken verbatim).
"""

from collections.abc import AsyncIterator, Sequence
from enum import StrEnum
from typing import Literal, Protocol

from pydantic import Field

from voice_orchestrator.contracts._base import Strict


class KnowledgeKind(StrEnum):
    APPROVED_ANSWER = "approved_answer"  # looked up by category, spoken verbatim
    REFERENCE = "reference"  # vector search, used as context only


class KnowledgeDocument(Strict):
    """One source document before chunking. Idempotent by (tenant, pack, uri, content_hash)."""

    tenant_id: str = Field(min_length=1)
    pack_id: str = Field(min_length=1)
    source: Literal["pack_folder", "upload", "url"]
    uri: str = Field(min_length=1)  # "pack://fruition-sales/knowledge/services.md", "https://..."
    kind: KnowledgeKind
    category: str | None = None  # required for approved answers
    title: str
    text: str = Field(min_length=1)
    content_hash: str = Field(min_length=16)  # sha256 hex of text
    is_placeholder: bool = False  # FAKE scaffold content; never used outside demo/test calls


class KnowledgeChunk(Strict):
    """One embedded passage as stored (table knowledge_chunks, first knowledge migration)."""

    chunk_id: str
    tenant_id: str
    pack_id: str
    document_uri: str
    document_title: str
    content_hash: str
    ordinal: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=4000)
    embedding_model: str  # "text-embedding-3-small"
    embedding_dimensions: int = Field(gt=0)  # 1536


class KnowledgeHit(Strict):
    chunk_id: str
    document_uri: str
    document_title: str = ""
    text: str
    score: float = Field(ge=-1.0, le=1.0)  # cosine similarity


class KnowledgeSource(Protocol):
    source: str

    def fetch(self, tenant_id: str, pack_id: str) -> AsyncIterator[KnowledgeDocument]: ...


class Embedder(Protocol):
    model: str
    dimensions: int

    async def embed(
        self, texts: Sequence[str], *, input_type: Literal["document", "query"]
    ) -> list[list[float]]: ...


class KnowledgeStore(Protocol):
    async def ingest(self, docs: Sequence[KnowledgeDocument]) -> int:
        """Idempotent by content_hash. Returns the number of new chunks."""
        ...

    async def approved_answer(self, tenant_id: str, pack_id: str, category: str) -> str | None: ...

    async def search(
        self, tenant_id: str, pack_id: str, query: str, k: int = 3, min_score: float = 0.5
    ) -> list[KnowledgeHit]:
        """Tenant + pack scoped. Must respect the caller's deadline; never raises on timeout."""
        ...
