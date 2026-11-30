# ADR-006: Redis call state with write-through to Postgres

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 6

## Context

The decision tool needs per-call state within its latency budget, and we need a durable record.

## Decision

Per-call state lives in Redis keyed by `conversation_id`, written through to Postgres.

## Consequences

Redis is on the hot path and must be in the callers' region.
