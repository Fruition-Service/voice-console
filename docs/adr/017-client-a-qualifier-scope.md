# ADR-017: Client A (True Voice Hub): AI replaces the stage-1 qualifier only

- Status: Superseded by ADR-023 (client lost 2026-12-01; client-a is now the demo tenant)
- Date: 2026-11-24
- Source: Decision with the user; client materials in `docs/truevoicehub/`

## Context

True Voice Hub runs US debt-settlement outbound calls in three human stages: a qualifier
(5 questions, then transfer), a closer (credit pull with DOB/SSN, bank details, e-sign) and a QC
call. Their live dialer is VICIdial.

## Decision

- The ElevenLabs agent replaces **stage 1 only**. Qualified callers are transferred to a human
  closer; stages 2 and 3 stay human. The agent never asks for SSN, date of birth or bank details.
- The agent runs the whole conversation. `decide_next_step` is called after each qualifying
  answer and on objections. **Qualification is decided by code** (`rules/`), not by an LLM:
  decision maker, unsecured debt >= $7,000, agrees to close cards, agrees to pay >= 2% of debt
  monthly (program payment = max($250, 2% of debt)), employment recorded. Groq only labels
  objections and intent.
- Demo telephony: ~~a Twilio trial number~~ superseded by ADR-020 (browser conversations first,
  telephony connector later). VICIdial is a later connector.
- Compliance content (AI disclosure, identity, do-not-call wording, consent) uses placeholders for
  now and is reviewed before any non-test call. Leads are assumed to have consent in test. The
  test-number allowlist stays enforced regardless.

## Consequences

- Every qualify/disqualify result is exact, explainable (a reason code) and in the ledger.
- The closer receives a handoff summary with the five answers.
- VICIdial bridges calls into the agent over SIP, which ElevenLabs sees as inbound. That needs its
  own ADR when the VICIdial connector is built.
