# ADR-023: Fruition's own B2B sales first; True Voice Hub becomes the demo tenant

- Status: Accepted
- Date: 2026-12-02
- Source: User, grilling session 2026-12-01/02, after the meeting with Nikhil (Fruition)
- Supersedes: ADR-017 (Client A scope) for new work

## Context

True Voice Hub was lost as a client. Fruition wants an outbound sales agent for its own business:
introduce Fruition and the reason for the call, qualify, answer objections (including "how did
you get my number"), then hand off to a salesperson live, book a meeting, or create a follow-up.

## Decision

- New tenant `fruition` with pack `fruition-sales`. B2B, Australia first, then NZ and wider
  APAC, the Middle East and Europe. No deadline.
- `client-a` stays as a **demo tenant** (`lifecycle: demo`): browser test calls only, never
  dialled. It is the engine's regression fixture.
- The engine is generalised (pack schema v2): objection categories, the classifier context, the
  handoff role and the handoff paths live in the pack. Only `do_not_call` and `wrong_person` stay
  in core code. Spec: `docs/specs/tenancy-v2.md`.
- Handoff order for a qualified prospect comes from `pack.on_qualified`; Fruition uses
  transfer → book meeting → follow-up. A CRM item is written for every call whatever the
  outcome (CRM v1, a later step).
- Every lead needs a declared source (tenant `lead_policy`), enforced at import now and before
  every dial later; the agent answers "how did you get my number" from that lead's source.
- Fruition content is FAKE until Nikhil's material arrives; the agent description is frozen then.

## Consequences

- Contracts 2.0.0. True Voice Hub's debt categories moved into its own pack.
- New outcomes `meeting_booked`, `follow_up`; actions `book_meeting`, `create_followup`; event
  `handoff`.
- ADR-017 is historical: it describes the demo tenant, not a client.
