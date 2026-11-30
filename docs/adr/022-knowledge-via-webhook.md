# ADR-022: Knowledge served by our webhook, not the ElevenLabs knowledge base

- Status: Accepted
- Date: 2026-11-25
- Source: User, 2026-11-25. Settles the open point in ADR-007.

## Context

ADR-007 chose pgvector but left open whether to use the ElevenLabs built-in knowledge base
instead. Regulated clients (Client A) need to know exactly which approved text the agent was
given on each call, per tenant.

## Decision

- Knowledge lives in our Postgres (pgvector, Voyage embeddings, ADR-019), one namespace per
  tenant + pack, RLS. The ElevenLabs knowledge base is not used.
- Two kinds of knowledge:
  1. **Approved answers**: one per objection/question category, from `lines.yaml` or the pack's
     `knowledge/` folder. `decide_next_step` returns them as `approved_line` by **category
     lookup**: no vector search. Groq labels the category.
  2. **Reference documents**: FAQs, product docs. Used only when the category is `other` (open
     question): vector search with a score threshold; below it, the pack's handoff line. The
     retrieved passage goes back as `instructions` context, not as a verbatim line.
- Sources: **pack folder** (reviewed like code), **file upload** (PDF, DOCX, Markdown via API),
  **website URL** (crawl the given pages). Google Drive / Notion later as more sources behind the
  same interface.
- Every retrieval (chunk IDs, scores, source) is written to the ledger with the decision.

## Consequences

- New contracts: `KnowledgeSource`, `KnowledgeDocument`, `KnowledgeChunk`, `KnowledgeHit`.
- Client A needs no vector search at launch: its knowledge is ~20 approved answers.
- Knowledge changes produce a new knowledge version pinned with the pack version, so a call can
  be replayed against what it was given.
