# voice-orchestrator

Fruition's outbound voice-agent orchestrator on ElevenLabs. **ElevenLabs writes, Groq steers**: the
ElevenLabs agent writes every reply. This service is the `decide_next_step` webhook tool the agent
calls at decision points, plus the pack compiler, scheduler, compliance gate, post-call ledger and
scanner.

Product spec: [`docs/prd/PRD.md`](docs/prd/PRD.md). Decisions: [`docs/adr/`](docs/adr/).
Open questions: [`docs/open-questions.md`](docs/open-questions.md).

## Prerequisites

- Python 3.12, [uv](https://docs.astral.sh/uv/), Docker
- No keys are needed to run locally. For what to request before real calls, see
  [`docs/setup/access-checklist.md`](docs/setup/access-checklist.md).

## Run locally

Everything in Docker:

```bash
cp .env.example .env      # placeholders are fine for local dev
make up                   # Postgres (pgvector) + Redis + api + worker
make migrate              # apply migrations
curl localhost:8000/ready # {"status":"ok","checks":{"postgres":"ok","redis":"ok"}}
make down
```

Or run the API on the host with hot reload against the Docker databases:

```bash
make deps                 # Postgres + Redis only
make migrate
make dev                  # uvicorn --reload on :8000
make worker               # arq worker, in a second terminal
```

## Checks

```bash
make check                # ruff + mypy + pytest (integration tests need Docker running)
```

## Layout

```
src/voice_orchestrator/   contracts decision compiler scheduler gate knowledge
                          ledger scanner releases connectors api workers
tenants/<client>/         tenant.yaml
packs/<client>/<pack>/    pack.yaml · lines.yaml · knowledge/ · tests/
elevenlabs/               generated agent configs (CLI-managed)
migrations/               Alembic, hand-written
tests/                    contract golden rules unit integration e2e
docs/                     prd adr specs setup plan kickoff reference
.claude/                  Claude Code harness: settings, hooks, subagents
```
