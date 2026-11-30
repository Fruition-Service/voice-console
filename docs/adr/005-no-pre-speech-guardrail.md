# ADR-005: No pre-speech guardrail: prevent, detect, auto-pause

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 5

## Context

Checking every sentence before speech would break the latency budget.

## Decision

Prevent with fixed legal lines, a narrow prompt and low temperature. Detect with ElevenLabs eval criteria and a post-call scanner on 100% of calls. A breach auto-pauses that pack version and sets its canary weight to 0. Add a mid-call transcript scan later if ElevenLabs streams transcripts.

## Consequences

Some bad sentences can be spoken before detection. The canary keeps exposure small.
