# ADR-025: Amazon Connect (A2A) for telephony and transfer; Cal.com booking through our tools

- Status: Accepted
- Date: 2026-12-02
- Source: User, grilling session 2026-12-01/02

## Context

Fruition needs phone numbers, outbound calls and a live transfer to a salesperson, plus meeting
booking when a transfer is not possible. Aircall (used internally) cannot carry an ElevenLabs
agent. ElevenLabs has a limited-availability Amazon Connect integration over A2A.

## Decision

- Telephony: Amazon Connect with the ElevenLabs agent as an external A2A agent. Connect owns the
  numbers and dials (`StartOutboundVoiceContact`); a transfer ends the ElevenLabs session as
  Escalate and the flow routes to the salesperson's target.
- Transfer targets are typed per salesperson in tenant config: `connect_queue`,
  `connect_quick_connect` or `phone`. The engine only says "transfer"; the connector decides how.
- The call summary reaches the salesperson through `UpdateContactAttributes` + a whisper flow
  (A2A returns no data to the flow).
- Booking: Cal.com, called by **our** `available_slots` / `book_meeting` webhook tools, not the
  ElevenLabs integration, so every booking passes the engine and lands in the CRM. Booking is
  idempotent per conversation. Booking contracts are **frozen at 2.0.0**.
- The AWS account, advanced features and the ElevenLabs Connect access request are owned by the
  user (open-questions).

## Consequences

- Connect requires an AWS account with advanced features, the Connect Customer tier and Amazon Q
  in Connect; default quota is 5 concurrent A2A calls per instance.
- Until Connect is live, everything is tested in the browser (ADR-020).
