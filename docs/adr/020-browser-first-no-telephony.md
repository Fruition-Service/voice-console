# ADR-020: Build and test without telephony first

- Status: Accepted
- Date: 2026-11-25
- Source: Twilio trial no longer usable for free (user, 2026-11-25). Supersedes the demo-telephony
  line of ADR-017.

## Context

ADR-017 planned a Twilio trial number for the Client A demo. Twilio's free path is no longer
available to us. Alternatives checked on 2026-11-25:

- **Amazon Connect**: ElevenLabs has a native integration (Connect owns the call, the ElevenLabs
  agent owns the conversation, no SIP). It is in limited availability, must be enabled on the
  ElevenLabs workspace and the AWS account, and is paid. Good long-term fit: it works like
  VICIdial for Client A (the dialer starts the call, the AI talks).
- **Amazon Chime SDK Voice Connector as a SIP trunk**: possible on paper, no documented pairing
  with ElevenLabs.
- **Telnyx / Plivo SIP**: a few dollars for a number; usable if a real call is needed early.

## Decision

- Build and test everything through ElevenLabs browser conversations (dashboard Preview, later
  the SDK). Contracts, CSV connector, rules, `decide_next_step`, post-call webhook, ledger,
  compiler and scanner do not depend on how the conversation started.
- Telephony is added later as a connector. First candidate: Amazon Connect, requested from
  ElevenLabs alongside the enterprise plan. Fallback: a paid SIP number (Telnyx or Plivo).
- The live-call allowlist (`ALLOWED_TEST_NUMBERS`) and its hook stay in place for when telephony
  arrives.

## Consequences

- Until telephony exists we cannot measure phone-network latency, a real warm transfer, or
  voicemail / no-answer handling. In browser tests, transfer is recorded as an outcome and the
  conversation ends.
- The outbound-call path (`POST /v1/convai/twilio/outbound-call`) is not built yet.
- M0's "latency spike on a real call" becomes "latency on a browser conversation"; the phone
  number is measured when telephony lands.
