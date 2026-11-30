# ADR-018: Leads in and outcomes out through pluggable lead/CRM connectors

- Status: Accepted
- Date: 2026-11-24
- Source: Decision with the user

## Context

Clients keep leads in different places: CSV exports, Google Sheets, monday.com, VICIdial lists,
other CRMs. Each also wants call outcomes written back where they work.

## Decision

- One connector interface for lead sources and outcome sinks (PRD FR-1.1 `CrmConnector`).
  A connector can **pull** leads (poll), **receive** leads (inbound webhook) and **push**
  outcomes back after the call.
- Field mapping between the client's columns and our lead/outcome fields lives in
  `tenant.yaml`, not in code.
- Implementation order: **CSV first** (import + export, the pilot), then Google Sheets, then
  monday.com, then others as clients need them.
- Per-call lead data is passed to the agent as dynamic variables via the initiation webhook.
  It never modifies the pack or the knowledge base.

## Consequences

- A new CRM is one connector + contract tests; the core does not change (ADR-010).
- Our Postgres `leads` and ledger tables stay the source of truth; the CRM is a mirror.
- Pushing outcomes must be idempotent and retried, since CRM APIs fail and rate-limit.
