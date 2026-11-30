# ADR-021: Lead pre-qualification on every import and sync

- Status: Accepted
- Date: 2026-11-25
- Source: User, 2026-11-25

## Context

Leads arrive as CSV/XLSX uploads or through CRM connectors (ADR-018). Many rows should never be
dialled: bad numbers, no consent, do-not-call, or leads that cannot qualify (e.g. listed debt
under $7,000). Finding that out on a call wastes money and creates compliance risk.

## Decision

- Every lead that enters (upload, pull, webhook) runs through a **lead screen** before it is
  stored as callable. One code path for all sources.
- Two layers of checks:
  1. **Core hygiene** (every tenant, in code): valid E.164 phone, consent = true, not on the
     tenant's DNC list, not a duplicate (tenant + phone, tenant + external_id), required mapped
     fields present, timezone resolvable.
  2. **Pack lead rules** (per pack, in `rules.yaml` under `lead_rules`, same `Rule` model as call
     rules): e.g. `listed_debt gte 7000`, `state in [allowed states]`. A rule whose field is
     missing in the source **passes** (the call asks the question instead).
- Failed leads are **held, not dropped**: stored with status `rejected` and reason codes, never
  called. Passing leads get status `ready`.
- Every import/sync returns an **import report**: totals, ready, rejected by reason code, and
  row-level errors. The report is stored.
- Upload formats: `.csv` and `.xlsx`. Legacy `.xls` is rejected with a "save as .xlsx" message.
- Interface now: `POST /tenants/{tenant_id}/leads/import` (multipart) + `make leads-import`.
  No UI yet.
- The call-time compliance gate (FR-7.2: calling hours, attempt cap, DNC re-check) still runs
  before each call; the screen does not replace it.

## Consequences

- New contracts: `LeadStatus`, `LeadCheck`, `ImportReport`; `RuleSet` gains `lead_rules` and an
  `in` operator.
- The national DNC registry check is a later source plugged into the same screen.
