# voice-orchestrator

Fruition's multi-tenant outbound voice-agent orchestration platform on ElevenLabs. **ElevenLabs writes, Groq steers**: ElevenLabs' hosted LLM speaks every turn; our server owns state progression, deterministic rules, legal lines, lead screening, async workers, and the operator console.

> Product Spec: [PRD](docs/prd/PRD.md) · Open Questions: [Open Questions](docs/open-questions.md) · Decisions: [ADR Index](docs/adr/README.md) · Specs: [Specs](docs/specs/README.md)

---

## Architecture Overview

The platform isolates **shared core logic** (`src/voice_orchestrator/`), **per-client configuration** (`tenants/`), and **industry capabilities** (`packs/`) across three runtime bands plus the Next.js operator console:

```mermaid
flowchart TB
    subgraph Console["Operator Console (web/)"]
        UI["Next.js App Router (:3000)"]
        Proxy["/api/* Same-Origin Proxy"]
        UI --> Proxy
    end

    subgraph Realtime["Real-Time Call Path (<= 800 ms tool budget)"]
        Caller["Caller / Browser Mic"]
        EL["ElevenLabs Agent (STT + LLM + TTS + Say Literal)"]
        ToolsAPI["POST /tools/decide_next_step"]
        DecSvc["DecisionService + Pure Engine"]
        Classify["Keyword Matcher -> Groq Classifier"]
        Caller <-->|"WSS / Audio + Transcript"| EL
        EL -->|"Tool Webhook + X-Tool-Secret"| ToolsAPI
        ToolsAPI --> DecSvc
        DecSvc --> Classify
    end

    subgraph Control["Control & Qualification Plane"]
        API["FastAPI Server (:8000)"]
        Gate["Lead Screening Gate + Tabular Import"]
        Qual["Qualification Service (Flow Overrides & Pool)"]
        Loader["Pack & Tenant YAML Loaders"]
        Proxy --> API
        API --> Gate
        API --> Qual
        API --> Loader
    end

    subgraph Data["State, Streams & Storage"]
        Redis[("Redis 7 (CallState, Streams, arq Queue)")]
        PG[("Postgres 16 + pgvector (RLS via tenant_tx)")]
        Worker["arq Worker (persist_decision_job, lead_action_job)"]
        DecSvc -->|"CallState + XADD Stream"| Redis
        DecSvc -.->|"Enqueue"| Worker
        API -->|"SSE /calls/{id}/events & /qualification/events"| UI
        API -->|"Enqueue Actions"| Worker
        Worker -->|"Idempotent Write-Through"| PG
        Worker -->|"Progress XADD"| Redis
        API --> PG
    end

    subgraph Config["Declarative Isolation Layers"]
        Tenants["tenants/<id>/tenant.yaml (CRM map, vars, agents)"]
        Packs["packs/<client>/<pack>/ (pack.yaml, lines.yaml, rules.yaml)"]
        Loader --> Tenants
        Loader --> Packs
    end
```

---

## Live Data & Qualification Data Flow

Both **voice calls** and **pool qualification actions** stream updates in real time over Redis Streams + SSE while keeping Postgres writes durable inside the `arq` worker:

```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator Browser (web/)
    participant API as FastAPI (api/)
    participant EL as ElevenLabs Agent
    participant Dec as DecisionService & Pure Engine
    participant Redis as Redis (CallState + Streams)
    participant Arq as arq Worker (workers/)
    participant PG as Postgres (RLS tenant_tx)

    Note over Op,EL: Flow A — Lead Pool & Qualification Workbench
    Op->>API: POST /tenants/{t}/qualification/actions (qualify_pool / step_answer)
    API->>PG: Insert qualification_runs (queued)
    API->>Redis: XADD qual:{tenant} (queued) + Enqueue lead_action_job
    Arq->>Redis: XADD qual:{tenant} (running)
    Arq->>PG: Evaluate screen_rows / decide() & update leads, calls, decisions
    Arq->>Redis: XADD qual:{tenant} (done)
    Redis-->>Op: EventSource SSE (/qualification/events?after=$)

    Note over Op,EL: Flow B — Live Browser / Outbound Voice Call
    Op->>API: POST /tenants/{t}/test-call/session
    API->>EL: Request signed_url + dynamic_variables
    Op<-->EL: WSS Audio + Live Transcript (onMessage)
    EL->>API: POST /tools/decide_next_step (event, slot, value, utterance)
    API->>Dec: Run under 800 ms timeout (keywords -> Groq if needed -> decide())
    Dec->>Redis: SET call:{tenant}:{conv} (CallState, 24h TTL)
    Dec-->>EL: DecisionResponse (state, intent, instructions, approved_line)
    Dec->>Redis: XADD decisions:{tenant}:{conv}
    Redis-->>Op: EventSource SSE (/calls/{conv}/events)
    Dec->>Arq: Enqueue persist_decision_job
    Arq->>PG: Upsert calls + decisions + DNC/lead status
```

---

## Core Concepts & Reference Index

Every concrete building block in the codebase links directly to its implementation, spec, and architectural decision record:

| Concept | Purpose & Design | Code Reference | Spec & ADRs |
|---|---|---|---|
| **Typed Contracts v1** | `Strict` (`extra="forbid"`) internal schemas & `Lenient` third-party schemas; `CrmConnector` & `KnowledgeStore` Protocols | [`contracts/`](src/voice_orchestrator/contracts/__init__.py) | [`contracts-v1.md`](docs/specs/contracts-v1.md) |
| **Decision Tool & Engine** | Server-authoritative state machine (`decide()`), loose spoken slot parsing, 800 ms deadline + safe fallback | [`decision/service.py`](src/voice_orchestrator/decision/service.py), [`decision/engine.py`](src/voice_orchestrator/decision/engine.py), [`decision/parse.py`](src/voice_orchestrator/decision/parse.py) | [`decision-engine.md`](docs/specs/decision-engine.md), [ADR-002](docs/adr/002-elevenlabs-writes-groq-steers.md), [ADR-004](docs/adr/004-tool-failure-fallback.md), [ADR-005](docs/adr/005-no-pre-speech-guardrail.md) |
| **Objection Classifier** | Two-tier regex keyword matcher first (`do_not_call` on every event); Groq (`llama-3.1-8b-instant`) only on miss | [`decision/classify.py`](src/voice_orchestrator/decision/classify.py) | [ADR-002](docs/adr/002-elevenlabs-writes-groq-steers.md) |
| **Fixed Legal Lines** | Opener, disclosure, DNC, transfer, close, and approved rebuttals spoken verbatim (`Say Literal`), human-owned | [`packs/client-a/qualifier/lines.yaml`](packs/client-a/qualifier/lines.yaml), [`contracts/pack.py`](src/voice_orchestrator/contracts/pack.py) | [ADR-003](docs/adr/003-fixed-legal-lines.md), [`client-a-qualifier.md`](docs/specs/client-a-qualifier.md) |
| **Tenants & Declarative Packs** | Separates client CRM/vars/agents (`tenant.yaml`) from industry flow/lines/rules (`pack.yaml`, `rules.yaml`) | [`tenants.py`](src/voice_orchestrator/tenants.py), [`compiler/loader.py`](src/voice_orchestrator/compiler/loader.py), [`tenants/client-a/tenant.yaml`](tenants/client-a/tenant.yaml) | [ADR-009](docs/adr/009-one-agent-per-pack.md), [ADR-017](docs/adr/017-client-a-qualifier-scope.md) |
| **Multi-Tenant RLS** | Every tenant row isolated by `SET LOCAL ROLE orchestrator_app` + `app.tenant_id` in Postgres transactions | [`db.py`](src/voice_orchestrator/db.py), [`tables.py`](src/voice_orchestrator/tables.py), [`migrations/versions/`](migrations/versions) | [ADR-008](docs/adr/008-multi-tenant.md) |
| **Call State & SSE Streams** | Tenant-keyed Redis JSON (`call:{t}:{conv}`) and Redis Streams (`decisions:{t}:{conv}`, `qual:{t}`) replayed via SSE | [`decision/store.py`](src/voice_orchestrator/decision/store.py), [`api/deps.py`](src/voice_orchestrator/api/deps.py), [`api/calls.py`](src/voice_orchestrator/api/calls.py) | [ADR-006](docs/adr/006-redis-call-state.md) |
| **`arq` Background Workers** | Durable Postgres decision write-through (`persist_decision_job`) and user-triggered pool/step actions (`lead_action_job`) | [`workers/worker.py`](src/voice_orchestrator/workers/worker.py), [`decision/persist.py`](src/voice_orchestrator/decision/persist.py) | [ADR-016](docs/adr/016-arq-workers.md) |
| **Lead Screening & Connectors** | `.csv`/`.xlsx` parsing, E.164 normalization, timezone resolution, DNC/consent/duplicate checks, idempotent upsert | [`gate/lead_screen.py`](src/voice_orchestrator/gate/lead_screen.py), [`gate/rules.py`](src/voice_orchestrator/gate/rules.py), [`connectors/lead_import.py`](src/voice_orchestrator/connectors/lead_import.py) | [`lead-connectors.md`](docs/specs/lead-connectors.md), [ADR-018](docs/adr/018-lead-crm-connectors.md), [ADR-021](docs/adr/021-lead-prequalification.md) |
| **Abstract Qualification Workbench** | Dynamic flow/rule overrides (`qualification_flows`), 50-lead pool batch qualification, and Step Runner UI | [`qualification/service.py`](src/voice_orchestrator/qualification/service.py), [`api/qualification.py`](src/voice_orchestrator/api/qualification.py), [`qualification/page.tsx`](web/src/app/t/[tenant]/qualification/page.tsx) | [`0005_qualification_flows.py`](migrations/versions/0005_qualification_flows.py) |
| **Operator Console & Auth** | Next.js 16 UI proxying `/api/*` to FastAPI; `scrypt` password hashes + HMAC `fo_session` cookie + `X-Admin-Key` | [`web/`](web/src/app), [`auth.py`](src/voice_orchestrator/auth.py), [`users.py`](src/voice_orchestrator/users.py), [`api/auth.py`](src/voice_orchestrator/api/auth.py) | [`console-ui.md`](docs/specs/console-ui.md), [ADR-020](docs/adr/020-browser-first-no-telephony.md) |
| **Git Isolation & AWS CD** | 3-horizon branching (`develop` → `main` → `deploy-*`), GitHub Rulesets, EC2 + Caddy TLS, OIDC + SSM deploy | [`git-branching-and-security.md`](docs/setup/git-branching-and-security.md), [`aws-deployment.md`](docs/setup/aws-deployment.md), [`deploy.yml`](.github/workflows/deploy.yml) | [`provision-ec2.sh`](infra/aws/provision-ec2.sh), [`docker-compose.prod.yml`](docker-compose.prod.yml) |
| **Planned M1/M2 Modules** | Pack compiler, `pgvector` knowledge base, post-call ledger, compliance scanner, canary releases, scheduler, telephony | [`compiler/`](src/voice_orchestrator/compiler/__init__.py), [`knowledge/`](src/voice_orchestrator/knowledge/__init__.py), [`ledger/`](src/voice_orchestrator/ledger/__init__.py), [`scanner/`](src/voice_orchestrator/scanner/__init__.py), [`releases/`](src/voice_orchestrator/releases/__init__.py), [`scheduler/`](src/voice_orchestrator/scheduler/__init__.py) | [`PRD.md`](docs/prd/PRD.md), [ADR-007](docs/adr/007-pgvector-knowledge.md), [ADR-013](docs/adr/013-version-pinning-canary.md), [ADR-019](docs/adr/019-voyage-embeddings.md), [ADR-022](docs/adr/022-knowledge-via-webhook.md) |

---

## Local Quickstart

### Prerequisites
- Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Docker Desktop, Node.js 20+ (for `web/`)
- Local placeholders work with no external API keys ([`.env.example`](.env.example)). For live browser test calls, see [`docs/setup/access-checklist.md`](docs/setup/access-checklist.md) and [`docs/setup/test-agent.md`](docs/setup/test-agent.md).

### 1. Run Full Backend Stack in Docker + Console on Host

```bash
cp .env.example .env            # fill keys later for live ElevenLabs / Groq calls
make up                         # Postgres (pgvector) + Redis + api (:8000) + worker (arq)
make migrate                    # apply Alembic migrations 0001..0005

# Seed console users and the 50-lead sample pool
make user-create EMAIL=admin@fruitionservices.io NAME="Admin" ROLE=admin
make leads-import TENANT=client-a FILE=tenants/client-a/samples/leads-50.csv

# Start Next.js console (:3000)
make web-install                # first time only
make web
```

### 2. Hybrid Host Dev Mode (Hot Reload)

```bash
make deps                       # Postgres + Redis only in Docker
make migrate
make dev                        # Terminal 1: uvicorn --reload on :8000
make worker                     # Terminal 2: arq worker
make web                        # Terminal 3: Next.js console on :3000
```

### 3. Verification Commands

```bash
make fmt                        # ruff fix + format
make lint                       # ruff check + format check
make typecheck                  # mypy --strict
make test-unit                  # fast unit tests (no Docker)
make check                      # ruff + mypy + all unit & Testcontainers integration tests
cd web && npm run lint && npm run build
```

---

## Teammate Onboarding & Development Workflow

1. **Issue Tracking (Linear)**: Pick or create an issue in Linear (`VO-*`), linked to our Epics in [`docs/setup/linear-workflow.md`](docs/setup/linear-workflow.md).
2. **Branching (3-Horizon Isolation)**:
   - Branch off `develop`: `git checkout -b feature/vo-<id>-<short-name> develop`.
   - PR into **`develop`** (Horizon 1) → CI (`check`) must pass.
   - Promote **`develop` → `main`** via PR (Horizon 2).
   - Client deployments promote **`main` → `deploy-{{client_abbr}}`** intentionally via PR (Horizon 3, e.g. `deploy-tvh`).
   - Full rules: [`docs/setup/git-branching-and-security.md`](docs/setup/git-branching-and-security.md).
3. **Architecture & Protected Paths ([`CLAUDE.md`](CLAUDE.md))**:
   - **Never** commit `.env`, keys, or client secrets.
   - **Human review required** on `src/voice_orchestrator/contracts/`, `packs/**/lines.yaml`, `packs/**/rules.yaml`, `migrations/`, `CLAUDE.md`, `.claude/`, and `.github/`.
   - **Outbound safety**: Calls outside `production` are restricted to `ALLOWED_TEST_NUMBERS`.
