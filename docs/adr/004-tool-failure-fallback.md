# ADR-004: Tool failure: say the fallback line, then end or transfer

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 4

## Context

ElevenLabs may not let us set a per-tool timeout, and Groq or our service can fail mid-call.

## Decision

`decide_next_step` enforces its own 800 ms deadline and returns a fallback response on timeout or error. The compiled prompt carries a rule: if the tool fails, say the pack's fallback line, then end or transfer.

## Consequences

A degraded call ends politely instead of improvising. Pilot acceptance AC5 tests this with the service down.
