# Fruition knowledge base (pack `fruition-sales`)

**Everything in this folder is FAKE placeholder content** (2026-12-02) so the knowledge pipeline
can be built and tested. Each file starts with `is_placeholder: true`; placeholder chunks must
never be used outside demo or test calls.

Real content comes from Nikhil (see the request list in the grilling session notes). When it
arrives, replace these files one for one and set `is_placeholder: false`.

| File | Holds |
|---|---|
| `company-overview.md` | Who Fruition is, regions, partnerships |
| `services.md` | Offerings, who they're for, typical engagement shapes |
| `case-studies.md` | Proof points approved for use on calls |
| `faq.md` | Common questions with approved short answers |

Format: Markdown with YAML front matter (`title`, `kind: reference | approved_answer`,
`category` for approved answers, `is_placeholder`). Ingest is built in the knowledge step
(docs/specs/tenancy-v2.md, ADR-024).
