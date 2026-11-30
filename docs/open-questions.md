# Open questions

From PRD §14, plus what scaffolding surfaced. When one is settled, write an ADR and strike it here.

## Decisions

- [ ] Callers' region, which fixes the cloud host and region (ADR-014 needs it).
- [ ] Cloud host and secret store.
- [ ] Telephony per client. For now none: browser tests (ADR-020). Next: ask ElevenLabs to enable
  the Amazon Connect integration; fallback a Telnyx/Plivo SIP number. Client A live: VICIdial.
- [x] ~~Our pgvector knowledge base, or ElevenLabs' built-in one~~: ours, via the webhook (ADR-022).
- [x] ~~Embedding provider and model~~: Voyage `voyage-4-lite`, 1024 dims (ADR-019).
- [x] ~~Background worker library~~: arq (ADR-016).

## ElevenLabs

- [ ] Is the webhook tool timeout configurable per tool?
- [ ] Is the transcript streamed during a call (enables a mid-call scan, FR-13.4)?
- [ ] How is billing handled after a transfer?
- [ ] Enterprise concurrency and burst terms?
- [ ] Is there a partner console for many workspaces?
- [ ] Amazon Connect access; can two agent versions share one Connect flow?

## Client A (True Voice Hub)

- [x] ~~Scope~~: AI replaces the stage-1 qualifier only (ADR-017).
- [ ] Program payment: exact 2% or the 5k-step table in Script TM?
- [ ] One seller identity for the agent (scripts use five names).
- [ ] Which US states are in scope; callback handling.
- [ ] Compliance wording (AI disclosure, DNC, consent): placeholders until reviewed.
- [ ] Who signs off lines and go-live?
- [ ] Callers' timezone and calling hours?
- [ ] Who answers the transfer number during tests?

## Contracts (must be settled before parallel work, FR-1.2)

- [ ] Contracts v1: approved for testing 2026-11-25, **under team review, not frozen** (`docs/specs/contracts-v1.md`). `TelephonyConnector` and
  `DialerConnector` stay draft until telephony work starts (ADR-020).
