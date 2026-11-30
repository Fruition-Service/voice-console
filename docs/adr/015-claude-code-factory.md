# ADR-015: Claude Code is the factory, not the runtime

- Status: Accepted
- Date: 2026-11-18
- Source: PRD §15 decision 15

## Context

We build with Claude Code, but agents must not edit what carries legal or structural weight.

## Decision

Claude Code builds the platform and is never part of the call path. Humans own contracts, legal lines, rules, migrations and the harness itself; hooks enforce this (see CLAUDE.md). Every task: spec, plan, human approval, tests, implementation, gates, separate reviewer, human merge.

## Consequences

Start at maturity L0 (pair). Move to L1 (milestone factory) only after contracts are frozen and the gates have caught real failures.
