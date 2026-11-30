# ADR-013: Scheduler pins a pack version per call; 5-10% canary

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 13

## Context

Pack changes must roll out safely per client.

## Decision

The scheduler pins a pack version on every call, sticky by lead ID hash. First launch ramps: simulations, 5 internal calls, 20 calls/day for 3 days, then full. Updates run as a 5-10% canary. Promote at 50+ calls with zero breaches, eval pass rate at least the current version's, and tool p95 on target. Rollback is one command; in-flight calls finish on their version.

## Consequences

Published pack versions are immutable.
