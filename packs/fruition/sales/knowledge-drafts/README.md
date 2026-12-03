# Fruition knowledge drafts (pilot, 2026-12-03)

**DRAFTS. Not ingested.** The knowledge loader only reads `*.md` directly inside
`packs/fruition/sales/knowledge/`, so nothing in this folder reaches the agent. A reviewer
(Josh or Nikhil) approves each file, then it is moved into `knowledge/` with
`is_placeholder: false`, replacing the matching FAKE placeholder.

## Where this came from

Distilled from the Fireflies summaries of 18 client-facing calls (discovery, demo, proposal,
scoping, kick-off and delivery check-ins) held between 2026-11-20 and 2026-12-03, including
one Aircall phone call. Internal meetings (1:1s, team syncs, partner-programme reviews) were
excluded. No raw transcripts were copied into the repo.

## Anonymisation rules applied

- No person names, company names, email addresses, phone numbers or meeting links.
- Clients described by sector and shape only ("a family-owned manufacturer"), never by detail
  that would identify them (exact headcount, founding year, location, regulator codes).
- **No prices, rates, hour estimates, discounts or delivery timelines.** The pack guardrails
  forbid the agent from quoting these unless an approved line exists, and reference context
  can leak into what it says. Commercial detail stays with Nikhil.
- No specific dates, renewal terms or contract states.
- Tool names (monday.com, Xero, Aircall, n8n, Make, Clockify, Claude…) are kept: they are
  public products, and prospects ask about them.

An automated scrub check found no emails, phone numbers, URLs, currency amounts or dates in
these files, and none of the person or company names that appeared in the source calls. That
name list is not stored in the repo, because it is itself personal data. A model-based PII
scan (for example Microsoft Presidio) has not been run yet.

## Review checklist

- [ ] Every scenario in `case-studies.md` is unrecognisable to the client involved, or the
      client has agreed to be referenced.
- [ ] `faq.md` answers match how Fruition actually wants to answer.
- [ ] `services.md` describes services Fruition is happy to sell in AU/NZ.
- [ ] `objection-suggestions.md` lines are approved before any are copied into `lines.yaml`.

| Draft | Replaces | Kind |
|---|---|---|
| `company-overview.md` | `knowledge/company-overview.md` | reference |
| `services.md` | `knowledge/services.md` | reference |
| `customer-problems.md` | new | reference |
| `case-studies.md` | `knowledge/case-studies.md` | reference |
| `faq.md` | `knowledge/faq.md` | reference |
| `objection-suggestions.md` | proposals for `lines.yaml` | not a knowledge file |
