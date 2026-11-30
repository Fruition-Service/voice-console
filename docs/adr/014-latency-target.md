# ADR-014: Turn latency target: p50 <= 1.2 s, p95 <= 2.0 s

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 14

## Context

Callers hang up on slow agents.

## Decision

Measured from end of caller speech to first agent audio, per step, on real calls. The decision tool's own budget is p95 <= 800 ms including network. Real-time components run in the callers' region.

## Consequences

A latency spike on a real call is a day-1 task. Callers' region is still open.
