# ADR-026: Market compliance profiles as data

- Status: Accepted
- Date: 2026-12-02
- Source: User, grilling session 2026-12-02

## Context

Fruition will call into several countries (AU first, then NZ, SG, India, the Middle East,
Europe), each with its own calling hours, Do Not Call registers, consent rules for AI calls and
disclosure duties. Hard-coding these would put law into code.

## Decision

- One reviewed YAML file per market: `markets/<CODE>.yaml` (`contracts/market.py`): calling
  hours in the prospect's local time, DNC registers, whether consent is required for AI calls,
  AI disclosure wording, recording announcement, sources and notes.
- `status: approved | draft | blocked`. Only approved markets can be dialled. Every profile starts
  as draft or blocked until a compliance review.
- A tenant lists the markets it may call (`tenant.markets`).
- `markets.dial_blockers()` is the pure check; dial-time enforcement joins the compliance gate
  with telephony.

## Consequences

- Adding a country is a data change plus a review, not a code change.
- AU is drafted from ACMA guidance; NZ is a draft; SG, IN, AE and GB are blocked placeholders.
