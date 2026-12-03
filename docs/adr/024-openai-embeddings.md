# ADR-024: OpenAI text-embedding-3-small; retrieval inside decide_next_step

- Status: Accepted
- Date: 2026-12-02
- Source: User, grilling session 2026-12-02
- Supersedes: ADR-019 (Voyage voyage-4-lite)

## Context

The Fruition knowledge base (company, services, proof, FAQs) is reference material the agent
needs during questions. ADR-022 keeps knowledge in our pgvector store. The user chose OpenAI
embeddings and one round trip per decision.

## Decision

- Model `text-embedding-3-small`, 1536 dimensions, stored on every chunk (`KnowledgeChunk`).
- Knowledge lives in the existing Postgres (pgvector), per tenant + pack, RLS.
- Retrieval runs **inside** `decide_next_step` for `question` events labelled `other` (no
  approved answer), within `pack.knowledge.retrieval_budget_ms` (default 250 ms) of the 800 ms
  deadline. On timeout the decision continues without context; it never falls back for that.
- The passage goes back as `DecisionResponse.context` (≤ 600 chars), never as a verbatim line.
- Knowledge contracts are **frozen at 2.0.0**.
- Placeholder (FAKE) documents carry `is_placeholder: true` and are only used on demo/test calls.

## Consequences

- The first knowledge migration creates `vector(1536)`.
- Embedding the query costs one OpenAI call per open question; the budget bounds its latency.
- Changing model or dimension means a new column and a re-embed job.
