# ADR-008: Multi-tenant by default; dedicated deployment optional

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 8

## Context

Many clients on one core is the business model.

## Decision

`tenant_id` on every row, Postgres row-level security, per-tenant knowledge namespaces and secret references. A dedicated deployment is available as an option.

## Consequences

Every table and query must carry tenant scope from the first migration.
