# ADR-010: Telephony-agnostic via connectors

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 10

## Context

Clients use ElevenLabs numbers, Twilio, Amazon Connect or their own SIP trunk.

## Decision

One connector interface (`place_call`, `resolve_context`, `handoff`, `capabilities`). Custom code lives only in connectors; packs are declarative. A dialer connector is optional; without one the pacer uses a fixed calls-per-minute cap.

## Consequences

A new client never changes the core. A new telephony type means one new connector plus contract tests.
