# ADR-012: Python and FastAPI

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 12

## Context

The team's strongest stack; good async and typing support.

## Decision

Python 3.12, FastAPI, Pydantic, uv, Postgres + pgvector, Redis, Alembic (hand-written migrations), ruff, mypy strict, pytest with Testcontainers.

## Consequences

One language across the service, workers and tooling.
