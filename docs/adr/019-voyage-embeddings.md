# ADR-019: Voyage AI embeddings (voyage-4-lite, 1024 dimensions)

- Status: Superseded by ADR-024 (OpenAI text-embedding-3-small)
- Date: 2026-11-25
- Source: User choice, 2026-11-25

## Context

The knowledge base (pgvector, ADR-007) needs an embedding provider. The model fixes the vector
column size in the first knowledge migration. The user signed up for Voyage AI and put the key in
`.env` as `EMBEDDING_API_KEY`.

## Decision

- Provider: Voyage AI. Model: `voyage-4-lite`. Output dimension: 1024 (the model default).
- `input_type="document"` when ingesting, `input_type="query"` when retrieving.
- The model name and dimension are settings (`EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`) and are
  stored on every knowledge row, so a later change is visible and re-embeddable.
- Knowledge is small (objection answers per pack), so the lite model is enough.

## Consequences

- The first knowledge migration creates `vector(1024)`.
- Voyage 4 models share one embedding space, so `voyage-4` or `voyage-4-large` can later be
  tried for queries without re-embedding documents (verify before relying on it).
- Changing the dimension means a new column and a re-embed job.
- Pricing and free-tier limits: check docs.voyageai.com/docs/pricing; not verified here.
