# Spec: tenancy v2 — generic engine, demo tenant, Fruition sales scaffold

- Status: Built 2026-12-02 (iteration 1). Source: grilling session 2026-12-01/02 (ADR-023).
- Contracts: **2.0.0**. Knowledge (`contracts/knowledge.py`) and booking (`contracts/booking.py`)
  are **frozen at 2.0.0**. Everything else stays under review, as before.

## Why

True Voice Hub was lost as a client. The platform now serves Fruition's own outbound B2B sales
first (ADR-023). `client-a` stays as a **demo tenant**: the regression fixture the engine was
generalised from. Nothing about debt relief may remain in core code.

## What changed

### Pack schema v2 (`contracts/pack.py`)

| Field | Meaning |
|---|---|
| `meta.schema_version: 2` | Required. A v1 pack fails to load with a clear error. |
| `persona.handoff_role` | Who the agent hands over to ("the specialist", "Nikhil"). Used in engine instructions instead of a hard-coded word. |
| `classifier.context` | One line for Groq: what kind of call this is. |
| `classifier.categories[]` | Ordered `{id, phrases, description}`. First keyword match wins. Groq may only pick these ids or `other`. |
| `on_qualified[]` | Ordered handoff paths: `transfer`, `book_meeting`, `follow_up`. Default `[transfer]`. |
| `lines.book_meeting` | Approved line when offering a meeting (optional; required if `book_meeting` is a path). |
| `lines.lead_sources{}` | Approved answer to "how did you get my number" per lead source id. |

Core safety categories stay in code and always run first: `do_not_call`, `wrong_person`. A pack
cannot remove them. Category ids with engine meaning: `call_me_later` (callback),
`not_interested` (one approved try, then end), `how_got_my_info` (per-source line when the lead's
source is known).

### Outcomes and actions (`contracts/call.py`, `contracts/decision.py`)

- `Outcome`: + `meeting_booked`, `follow_up`.
- `NextAction`: + `book_meeting`, `create_followup`.
- `DecisionEvent`: + `handoff` with `value` one of `transferred`, `meeting_booked`, `failed`,
  `declined`.
- `DecisionResponse.context`: retrieved knowledge passage (≤ 600 chars), never spoken verbatim.
- `CallState.handoff_path`, `CallState.lead_source`.

### Handoff sequence (engine)

```
last step passes → qualified=True, path = on_qualified[0]
  transfer      → outcome=transferred (as before), actions [transfer]
  book_meeting  → outcome=None, state=handoff, actions [book_meeting, end_call], line book_meeting
  follow_up     → outcome=follow_up, close line "follow_up", actions [create_followup, end_call]
event handoff:
  transferred    → outcome transferred
  meeting_booked → outcome meeting_booked, close line "meeting_booked"
  failed/declined→ next path in on_qualified; none left → follow_up
```

A CRM item is written for every call whatever the outcome (CRM v1, later step); `follow_up` is an
outcome, not the only way a record is made.

### Tenant config (`tenants.py`)

| Field | Meaning |
|---|---|
| `lifecycle: active \| demo` | Demo tenants are never dialled (only browser test calls). |
| `markets: [AU, NZ]` | Market profile codes this tenant may call into. |
| `salespeople[]` | `{id, name, timezone, transfer, booking}`. `transfer.type`: `connect_queue`, `connect_quick_connect` or `phone`. `booking.provider: calcom`. |
| `lead_policy` | `require_source`, `sources{id: {label, basis}}`. Leads without a known source are rejected at import (and, later, before every dial). |

### Market profiles as data (`markets/<CODE>.yaml`, `contracts/market.py`)

`{code, name, region, status, timezones, calling_hours, dnc_registers,
consent_required_for_ai_calls, b2b_dnc_exempt, ai_disclosure, recording_announcement_required,
sources, notes}`. `status: approved | draft | blocked`. Only `approved` profiles can be dialled;
`markets.dial_window_ok(profile, local_time)` checks calling hours and public-holiday policy.
Every profile in this iteration is `draft` or `blocked` until a compliance review.

### Knowledge (frozen 2.0.0)

pgvector, per tenant + pack, OpenAI `text-embedding-3-small` (1536 dims; ADR-024 supersedes
ADR-019). Retrieval runs inside `decide_next_step` (one round trip) only for `question`/`other`,
with `pack.knowledge.retrieval_budget_ms` (default 250); on timeout the call continues without
context. Contracts: `KnowledgeDocument`, `KnowledgeChunk`, `KnowledgeHit`, `Embedder`,
`KnowledgeStore`. Every chunk carries document URI, content hash and embedding model.

### Booking (frozen 2.0.0)

Cal.com through our own tools (ADR-025): `POST /tools/available_slots` and `POST /tools/book_meeting`
(built later). Contracts: `Slot`, `Invitee`, `AvailabilityQuery`, `BookingRequest`,
`BookingResult`, `BookingProvider`, plus the tool request/response bodies. Booking is idempotent
per `conversation_id`.

### Fruition tenant (scaffold, FAKE data)

`tenants/fruition/` and `packs/fruition/sales/`. Every placeholder is marked `FAKE` and must be
replaced from Nikhil's material before any real call. Phone numbers use ACMA's reserved
fictitious ranges.

## Acceptance

- `client-a` pack migrated to v2; all existing engine and integration tests pass unchanged in
  behaviour.
- Engine tests for pack categories, handoff sequence, per-source answers.
- Tenant/market loader tests; lead import rejects a missing/unknown source when required.
- `make check` green.

## Review notes (2026-12-02)

Fixed after review: a `handoff` event can no longer change a final outcome (DNC, follow-up,
meeting booked…); handoff results must name a path the pack offers; `lines.close.follow_up` is
required on every pack (client-a got a follow-up line); lead source is loaded once per call
(150 ms cap) so `lines.lead_sources` is used on real calls; source ids must be lowercase.

Known gaps, decide later:
- A caller who hangs up while being offered meeting times has no outcome until the post-call
  webhook (CRM v1 step) records it; a callback request in that state records `callback` and keeps
  `qualified=true`.
- The qualification workbench still maps "qualify" to `transferred` only, ignoring
  `on_qualified`.
- Rollback: v1 code rejects Redis call states that carry the new fields (`extra="forbid"`); calls
  in flight during a rollback would end on the fallback line (state TTL is 24 h).

## Iteration 2 (2026-12-02): knowledge base and console

- Migration `0006_knowledge`: `knowledge_documents`, `knowledge_chunks` (`vector(1536)` nullable,
  generated `tsv`, HNSW + GIN indexes), tenant RLS.
- `knowledge/`: pack-folder source (Markdown + front matter), chunker, OpenAI embedder, store
  (idempotent ingest by content hash; vector search, keyword fallback when no valid key).
- API: `GET /tenants/{t}/knowledge`, `POST /tenants/{t}/knowledge/ingest` (admin),
  `GET /tenants/{t}/knowledge/search`, `GET /tenants/{t}/markets`.
- `decide_next_step`: open `question` labelled `other` with no approved line gets
  `context` from the knowledge base within `retrieval_budget_ms`; FAKE content only outside
  production.
- Test-call session sends `first_message`, `agent_name`, `handoff_role`, `call_context` so one
  ElevenLabs agent serves every tenant (`docs/setup/fruition-agent.md`).
- Console: Knowledge page (documents, load, search), demo/active tenancy badge, Settings shows
  salespeople, markets and lead sources, Pack shows handoff order, categories, per-source lines.

## Not in this iteration

Booking tool endpoints, CRM v1 tables, Connect connector,
dial-time enforcement of markets/source (the gate), console pages for the Fruition tenant.
