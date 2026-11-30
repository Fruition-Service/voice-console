# ADR-009: One ElevenLabs agent per client pack

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 9

## Context

Clients may want their own ElevenLabs account or ours.

## Decision

One ElevenLabs agent per client pack, deployed to the Fruition workspace (pilot) or the client's workspace (later). One agent version per pack version.

## Consequences

The compiler must be idempotent and target either workspace mode.
