# ADR-016: arq for background workers

- Status: Accepted
- Date: 2026-11-24
- Source: Scaffold, 2026-11-24

## Context

The PRD left the worker library open (arq, Celery, Procrastinate). Jobs include knowledge ingest, post-call processing, scanning and scheduling.

## Decision

Use arq: async, small, and backed by the Redis we already run.

## Consequences

No new infrastructure. Exactly-once post-call processing comes from the Postgres inbox (FR-12.2), not from the queue.
