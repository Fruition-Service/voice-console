# ADR-007: pgvector knowledge base per tenant + pack

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 7

## Context

Clients bring product knowledge; answers must stay inside it.

## Decision

Ingest PDF/DOCX/Markdown into pgvector, one namespace per tenant + pack with row-level security. Retrieve only in Q&A and objection states, with a score threshold; below it, return the handoff line.

## Consequences

Settled by ADR-022: ours, served through `decide_next_step`; the ElevenLabs knowledge base is not used.
