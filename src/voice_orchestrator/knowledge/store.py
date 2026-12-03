"""pgvector knowledge store per tenant + pack (ADR-022, ADR-024). All access is tenant-scoped RLS.

Vector search when an embedder is configured and chunks are embedded; otherwise Postgres keyword
search over the same chunks, so the console and decisions still work without an embedding key.
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import structlog
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from voice_orchestrator import tables
from voice_orchestrator.contracts import KnowledgeDocument, KnowledgeHit
from voice_orchestrator.db import tenant_tx
from voice_orchestrator.knowledge.embed import EmbeddingError, OpenAIEmbedder
from voice_orchestrator.knowledge.pack_source import chunk_text

log = structlog.get_logger(__name__)

SearchMode = Literal["vector", "keyword"]


@dataclass
class IngestReport:
    documents: int = 0
    unchanged: int = 0
    chunks: int = 0
    embedded_chunks: int = 0
    removed: int = 0
    mode: SearchMode = "keyword"
    warning: str | None = None
    titles: list[str] = field(default_factory=list)


@dataclass
class SearchResult:
    mode: SearchMode
    hits: list[KnowledgeHit]
    warning: str | None = None


def _vector_literal(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.7f}" for x in vec) + "]"


_WORD = re.compile(r"[a-z0-9]{2,}")


def _or_query(query: str) -> str | None:
    words = sorted(set(_WORD.findall(query.lower())))
    return " | ".join(words) if words else None


async def ingest(
    engine: AsyncEngine,
    docs: Sequence[KnowledgeDocument],
    *,
    tenant_id: str,
    pack_id: str,
    embedder: OpenAIEmbedder | None,
    embedder_off_reason: str | None = None,
    prune_source: str | None = "pack_folder",
) -> IngestReport:
    """Idempotent by content hash. Re-embeds a document whose chunks lack embeddings once an
    embedder is available. Removes documents of `prune_source` no longer present."""
    report = IngestReport(mode="vector" if embedder else "keyword", warning=embedder_off_reason)
    for doc in docs:
        if doc.tenant_id != tenant_id or doc.pack_id != pack_id:
            raise ValueError(f"document {doc.uri} is not in {tenant_id}/{pack_id}")
    chunked = {doc.uri: chunk_text(doc.text) for doc in docs}

    async with tenant_tx(engine, tenant_id) as conn:
        existing = {
            r.uri: r
            for r in await conn.execute(
                select(tables.knowledge_documents).where(
                    tables.knowledge_documents.c.pack_id == pack_id
                )
            )
        }
    for doc in docs:
        old = existing.get(doc.uri)
        needs_vectors = embedder is not None and (old is None or old.embedding_model is None)
        if old is not None and old.content_hash == doc.content_hash and not needs_vectors:
            report.unchanged += 1
            report.titles.append(doc.title)
            continue
        pieces = chunked[doc.uri]
        vectors: list[list[float]] | None = None
        if embedder is not None:
            try:
                vectors = await embedder.embed(pieces, input_type="document")
            except EmbeddingError as exc:
                log.warning("knowledge_embed_failed", uri=doc.uri, error=str(exc))
                report.mode, report.warning = "keyword", f"embedding failed: {exc}"
                embedder = None
        async with tenant_tx(engine, tenant_id) as conn:
            doc_id = await _upsert_document(
                conn, doc, old.id if old else None, len(pieces), vectors, embedder
            )
            await conn.execute(
                text("DELETE FROM knowledge_chunks WHERE document_id = :d"), {"d": doc_id}
            )
            for i, piece in enumerate(pieces):
                await conn.execute(
                    text(
                        "INSERT INTO knowledge_chunks"
                        " (id, tenant_id, pack_id, document_id, ordinal, text, embedding,"
                        "  embedding_model)"
                        " VALUES (:id, :t, :p, :d, :o, :text, CAST(:v AS vector), :m)"
                    ),
                    {
                        "id": uuid.uuid4(),
                        "t": tenant_id,
                        "p": pack_id,
                        "d": doc_id,
                        "o": i,
                        "text": piece,
                        "v": _vector_literal(vectors[i]) if vectors else None,
                        "m": embedder.model if vectors and embedder else None,
                    },
                )
        report.documents += 1
        report.chunks += len(pieces)
        report.embedded_chunks += len(pieces) if vectors else 0
        report.titles.append(doc.title)

    if prune_source is not None:
        keep = {d.uri for d in docs}
        gone = [r.id for uri, r in existing.items() if r.source == prune_source and uri not in keep]
        if gone:
            async with tenant_tx(engine, tenant_id) as conn:
                await conn.execute(
                    delete(tables.knowledge_documents).where(
                        tables.knowledge_documents.c.id.in_(gone)
                    )
                )
            report.removed = len(gone)
    return report


async def _upsert_document(
    conn: AsyncConnection,
    doc: KnowledgeDocument,
    existing_id: uuid.UUID | None,
    chunk_count: int,
    vectors: list[list[float]] | None,
    embedder: OpenAIEmbedder | None,
) -> uuid.UUID:
    values = {
        "source": doc.source,
        "kind": doc.kind.value,
        "category": doc.category,
        "title": doc.title,
        "content_hash": doc.content_hash,
        "is_placeholder": doc.is_placeholder,
        "chunk_count": chunk_count,
        "embedding_model": embedder.model if vectors and embedder else None,
    }
    if existing_id is not None:
        await conn.execute(
            update(tables.knowledge_documents)
            .where(tables.knowledge_documents.c.id == existing_id)
            .values(**values, updated_at=text("now()"))
        )
        return existing_id
    new_id = uuid.uuid4()
    await conn.execute(
        tables.knowledge_documents.insert().values(
            id=new_id, tenant_id=doc.tenant_id, pack_id=doc.pack_id, uri=doc.uri, **values
        )
    )
    return new_id


async def search(
    engine: AsyncEngine,
    *,
    tenant_id: str,
    pack_id: str,
    query: str,
    k: int = 3,
    min_score: float = 0.5,
    embedder: OpenAIEmbedder | None,
    embed_timeout_s: float = 5.0,
    include_placeholders: bool = True,
) -> SearchResult:
    """Tenant + pack scoped. Vector first when possible; keyword otherwise or on failure."""
    query = query.strip()[:500]
    if not query:
        return SearchResult(mode="keyword", hits=[])
    warning: str | None = None
    if embedder is not None:
        try:
            [vec] = await embedder.embed([query], input_type="query", timeout_s=embed_timeout_s)
            hits = await _vector_search(
                engine, tenant_id, pack_id, vec, k, min_score, include_placeholders
            )
            return SearchResult(mode="vector", hits=hits)
        except EmbeddingError as exc:
            warning = f"vector search unavailable: {exc}"
    hits = await _keyword_search(engine, tenant_id, pack_id, query, k, include_placeholders)
    return SearchResult(mode="keyword", hits=hits, warning=warning)


_SELECT_HIT = (
    "SELECT c.id::text AS chunk_id, d.uri AS document_uri, d.title AS document_title, c.text"
)


async def _vector_search(
    engine: AsyncEngine,
    tenant_id: str,
    pack_id: str,
    vec: Sequence[float],
    k: int,
    min_score: float,
    include_placeholders: bool,
) -> list[KnowledgeHit]:
    sql = text(
        _SELECT_HIT + ", 1 - (c.embedding <=> CAST(:v AS vector)) AS score"
        " FROM knowledge_chunks c JOIN knowledge_documents d ON d.id = c.document_id"
        " WHERE c.pack_id = :p AND c.embedding IS NOT NULL"
        " AND (:ph OR NOT d.is_placeholder)"
        " ORDER BY c.embedding <=> CAST(:v AS vector) LIMIT :k"
    )
    async with tenant_tx(engine, tenant_id) as conn:
        rows = (
            await conn.execute(
                sql, {"v": _vector_literal(vec), "p": pack_id, "k": k, "ph": include_placeholders}
            )
        ).mappings()
        hits = [_hit(r) for r in rows]
    return [h for h in hits if h.score >= min_score]


async def _keyword_search(
    engine: AsyncEngine,
    tenant_id: str,
    pack_id: str,
    query: str,
    k: int,
    include_placeholders: bool,
) -> list[KnowledgeHit]:
    tsq = _or_query(query)
    if tsq is None:
        return []
    sql = text(
        _SELECT_HIT + ", ts_rank_cd(c.tsv, q) AS rank"
        " FROM knowledge_chunks c JOIN knowledge_documents d ON d.id = c.document_id,"
        " to_tsquery('english', :q) q"
        " WHERE c.pack_id = :p AND c.tsv @@ q AND (:ph OR NOT d.is_placeholder)"
        " ORDER BY rank DESC LIMIT :k"
    )
    async with tenant_tx(engine, tenant_id) as conn:
        rows = (
            await conn.execute(sql, {"q": tsq, "p": pack_id, "k": k, "ph": include_placeholders})
        ).mappings()
        out = []
        for r in rows:
            rank = float(r["rank"])
            out.append(
                KnowledgeHit(
                    chunk_id=r["chunk_id"],
                    document_uri=r["document_uri"],
                    document_title=r["document_title"],
                    text=r["text"],
                    score=round(rank / (rank + 1), 4),  # 0..1, comparable within one query only
                )
            )
    return out


def _hit(r: object) -> KnowledgeHit:
    m = dict(r)  # type: ignore[call-overload]
    return KnowledgeHit(
        chunk_id=m["chunk_id"],
        document_uri=m["document_uri"],
        document_title=m["document_title"],
        text=m["text"],
        score=max(-1.0, min(1.0, round(float(m["score"]), 4))),
    )


async def list_documents(
    engine: AsyncEngine, tenant_id: str, pack_id: str
) -> list[dict[str, object]]:
    async with tenant_tx(engine, tenant_id) as conn:
        rows = await conn.execute(
            select(tables.knowledge_documents)
            .where(tables.knowledge_documents.c.pack_id == pack_id)
            .order_by(tables.knowledge_documents.c.title)
        )
        return [
            {
                "uri": r.uri,
                "title": r.title,
                "kind": r.kind,
                "category": r.category,
                "source": r.source,
                "is_placeholder": r.is_placeholder,
                "chunk_count": r.chunk_count,
                "embedding_model": r.embedding_model,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in rows
        ]
