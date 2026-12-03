# voice-orchestrator

Fruition's outbound voice-agent platform on ElevenLabs. One core serves many clients; each client
gets an industry **pack** (persona, flow, approved lines, knowledge) and its own telephony
connector. Spec: `docs/prd/PRD.md`. Why things are the way they are: `docs/adr/`. Unsettled:
`docs/open-questions.md`.

## Architecture rules (do not break)

1. **ElevenLabs writes, Groq steers.** The ElevenLabs agent writes every reply. Our service is the
   `decide_next_step` webhook tool, called only at decision points. Groq picks `state` and
   `intent` only. Never add a custom LLM endpoint or a sentence-level guard. (ADR-002, ADR-005)
2. **Legal lines are never generated.** First message, disclosure, transfer and close come from
   `lines.yaml` via the compiler as Say Literal nodes. (ADR-003)
3. **Custom code only in connectors.** Packs are declarative. A new client never changes the core.
   (ADR-010)
4. **Tool failure → fallback line, then end or transfer.** `decide_next_step` has an 800 ms
   deadline. (ADR-004)
5. **Multi-tenant everywhere.** `tenant_id` on every row, RLS, per-tenant knowledge namespaces.
   (ADR-008)
6. **Outbound only.** Calls outside production go to allowlisted numbers only. (ADR-011, NFR-9)
7. Claude Code builds the platform; it is never part of the call path. (ADR-015)

## Commands

```bash
make install     # uv sync
make up / down   # full stack in Docker (Postgres+pgvector, Redis, api, worker)
make deps        # Postgres + Redis only, for make dev
make dev         # API with reload on :8000
make worker      # arq worker
make migrate     # alembic upgrade head
make fmt         # ruff fix + format
make check       # ruff + mypy strict + pytest (what CI and the Stop hook run)
```

## Code conventions

- Python 3.12, `src/voice_orchestrator/`, mypy strict, ruff (line length 100).
- Pydantic models for every boundary. Settings via `voice_orchestrator.settings.get_settings()`.
- Async everywhere on the request path. Structured logs via structlog; carry a trace ID (NFR-6).
- Migrations are hand-written in `migrations/versions/`. Never trust `--autogenerate` output blindly.
- Tests: `tests/unit` (no Docker), `tests/integration` (Testcontainers, marked `integration`),
  `tests/contract` (every connector), `tests/golden` (compiler), `tests/rules` (gate, scanner),
  `tests/e2e` (real ElevenLabs, marked `e2e`, skipped by default).

## How to work

Every task runs the same loop: **read the spec in `docs/specs/` → write a plan → a human approves
the plan → write tests → implement → hooks check each edit → the Stop gate runs the suite →
`reviewer` subagent → a human merges.** You never grade your own work.

Definition of done: the spec's acceptance tests exist and pass, `make check` is green, no
protected path changed without approval, and new decisions have an ADR.

## Protected paths (hooks ask a human first)

`src/voice_orchestrator/contracts/` · `packs/**/lines.yaml` · `packs/**/rules.yaml` · scanner and
gate rule files · `migrations/` · `alembic.ini` · `CLAUDE.md` · `.claude/` · `.mcp.json` · `.github/`

Do not work around these hooks with shell redirects or `sed -i`. If a protected change is needed,
say so and let the human make or approve it.

## Hard limits (hooks enforce)

- Never read `.env`, keys or `secrets/`. Variable names are in `.env.example`.
- No live call to a number outside `ALLOWED_TEST_NUMBERS`.
- No push to `main`, force push, `reset --hard` or discarding all changes.
- ElevenLabs CLI against the **staging** workspace only.

## Status

Contracts **2.0.0** (2026-12-02, `docs/specs/tenancy-v2.md`): `knowledge` and `booking` are
**frozen**; everything else is still under review, so do not build features on guessed contracts.
Tenants: `fruition` (active, Fruition's own B2B sales, FAKE content until Nikhil's material
arrives, ADR-023) and `client-a` (True Voice Hub, **demo only**, never dialled). Next: knowledge
ingest/search, CRM v1 + post-call ledger, Cal.com tools, Connect A2A telephony.
