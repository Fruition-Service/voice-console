# ADR-002: ElevenLabs writes, Groq steers

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 2

## Context

A custom-LLM brain that writes every reply adds latency and duplicates what ElevenLabs does well.

## Decision

The ElevenLabs hosted LLM writes every reply (fast model, chosen per pack, version-pinned). Our orchestrator is a webhook tool, `decide_next_step`, called only at decision points: a qualifying answer, an objection or question, before transfer or end. It returns `{state, intent, instructions, approved_line, allowed_next_actions}`. Groq picks `state` and `intent` only and never writes what the caller hears.

## Consequences

No custom LLM endpoint and no sentence-level guard. Steering quality depends on the tool being called at the right moments, which the compiled prompt must enforce.
