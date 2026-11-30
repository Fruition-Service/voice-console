# ADR-001: ElevenLabs only, at scale

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 1

## Context

We need STT, turn-taking, an LLM and TTS with low latency. The earlier designs considered self-hosted tiers and other vendors (Retell, Vapi).

## Decision

Use ElevenLabs Agents for all voice AI, at pilot and at scale, on the Enterprise plan with volume discount and referral/co-sell. Staging and production workspaces.

## Consequences

Self-hosting tiers are dropped. Our IP is the orchestrator, not the voice stack. Vendor lock-in is accepted; connectors keep telephony portable.
