"""Knowledge sources and our pgvector store (ADR-007, ADR-019, ADR-022)."""

from collections.abc import AsyncIterator, Sequence
from enum import StrEnum
from typing import Literal, Protocol

from voice_orchestrator.contracts._base import Strict


class KnowledgeKind(StrEnum):
    APPROVED_ANSWER = "approved_answer"  # looked up by category, spoken verbatim
    REFERENCE = "reference"  # vector search, used as context only


class KnowledgeDocument(Strict):
    tenant_id: str
    pack_id: str
    source: Literal["pack_folder", "upload", "url"]
    uri: str
    kind: KnowledgeKind
    category: str | None = None
    title: str
    text: str
    content_hash: str


class KnowledgeHit(Strict):
    chunk_id: str
    document_uri: str
    text: str
    score: float


class KnowledgeSource(Protocol):
    source: str

    def fetch(self, tenant_id: str, pack_id: str) -> AsyncIterator[KnowledgeDocument]: ...


class KnowledgeStore(Protocol):
    async def ingest(self, docs: Sequence[KnowledgeDocument]) -> int:
        """Idempotent by content_hash. Returns the number of new chunks."""
        ...

    async def approved_answer(self, tenant_id: str, pack_id: str, category: str) -> str | None: ...

    async def search(
        self, tenant_id: str, pack_id: str, query: str, k: int = 3, min_score: float = 0.5
    ) -> list[KnowledgeHit]: ...
