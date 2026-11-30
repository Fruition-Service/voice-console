# PRD: Fruition Voice Orchestrator

| | |
|---|---|
| Status | Draft v1 — for review by Vineet |
| Date | 2026-11-20 |
| Owners | Priyanshu Kumar, Vineet |
| Scope | Engineering only. Commercials, legal and team split are handled separately. |
| Companion | `checklist.html` — every requirement below as a trackable item |

---

## 1. Summary

Fruition builds an outbound voice-agent platform on ElevenLabs. The **orchestrator is Fruition's IP**: one core that decides what each call should do next. **Industry packs** give each client its own persona, flow, approved lines and knowledge. A new client is onboarded by adding a pack and connecting their telephony, never by changing the core.

Design rule: **ElevenLabs writes, Groq steers.** ElevenLabs' hosted LLM writes every reply. Our orchestrator is a webhook tool, `decide_next_step`, called only at decision points. Groq picks the next state and intent; it never writes what the caller hears.

## 2. Goals and non-goals

**Goals**
- G1. One core platform serving many clients, multi-tenant by default.
- G2. Plug-and-play client onboarding: pack + connectors, no core code changes.
- G3. Telephony-agnostic: ElevenLabs numbers, Twilio, Amazon Connect, client SIP trunk.
- G4. Words with legal weight are never generated.
- G5. Turn latency p50 ≤ 1.2 s, p95 ≤ 2.0 s (end of caller speech → first agent audio).
- G6. Per-client canary releases with one-command rollback.
- G7. Built with a Claude Code harness that grows into a software factory.

**Non-goals (for now)**
- Inbound calls. Outbound only.
- Speech-to-speech models.
- Self-hosting STT/TTS or other voice vendors (Retell, Vapi).
- A pre-speech guardrail on every sentence.
- Client-facing UI or dashboards.

## 3. Pilot definition (two weeks)

The pilot proves the platform, not a production product. One client (Client A) live on test numbers.

**Acceptance criteria**
- AC1. Client A's pack compiles into an ElevenLabs agent with no console edits.
- AC2. A test call opens with the approved first message and disclosure.
- AC3. `decide_next_step` steers the call through qualify → question → objection → transfer or close.
- AC4. A product question is answered from Client A's knowledge base; a low-score match gets the handoff line.
- AC5. With the decision service down, the agent says the fallback line and ends the call.
- AC6. Transcript, eval results and every decision land in the ledger.
- AC7. A planted breach is caught by the scanner and pauses that pack version.
- AC8. A demo pack runs on the same core with zero core code changes.
- AC9. Version 1.1 runs as a canary beside 1.0, then rolls back.
- AC10. p50 and p95 turn latency measured on real calls.

## 4. Users

| User | Needs |
|---|---|
| Fruition engineer | Build packs and connectors fast, safely, from code |
| Fruition ops | Onboard clients, release, pause, roll back |
| Client | Persona and lines they approved, outcomes back, their telephony |
| Consumer (callee) | A natural, short, honest call; a human when asked |
| Human agent | Receives a transfer with context |

## 5. Architecture

Three bands:

- **Control** (Fruition): lead sources → compliance gate → scheduler + pacer; pack compiler → ElevenLabs agent per pack.
- **Real-time** (per call): consumer ↔ telephony ↔ ElevenLabs agent (STT, turn-taking, hosted LLM, TTS, Say Literal) ↔ decision tool (Groq, Redis, pgvector) → human agent.
- **Async**: ElevenLabs post-call webhooks → inbox (once per event) → ledger (Postgres) → scanner → auto-pause.

**Call sequence**
1. Scheduler picks a lead that passes the gate, pins a pack version, records `call_ref → lead, tenant, pack_version`.
2. Telephony connector places the call.
3. ElevenLabs calls the **initiation webhook**; we return dynamic variables (lead details, tenant, version).
4. Agent speaks the fixed first message.
5. At decision points the agent calls `decide_next_step`; we return state, intent, instructions and an approved line.
6. Legal lines (disclosure, transfer, close) are Say Literal workflow nodes.
7. Transfer or end. Post-call webhook → ledger → scanner.

## 6. Functional requirements

### FR-1 Contracts
- FR-1.1 Typed Pydantic models: `Pack`, `DecisionRequest`, `DecisionResponse`, `TelephonyConnector`, `DialerConnector`, `CrmConnector`, `KnowledgeSource`.
- FR-1.2 Contracts are frozen before parallel work starts; changes need human approval.

### FR-2 Pack format and loader
- FR-2.1 Sections: `meta`, `persona`, `flow`, `lines`, `knowledge`, `rules`, `connectors`, `pacing`, `analytics`, `tests`.
- FR-2.2 `pack.yaml` + `lines.yaml` (human edits only) + `knowledge/` + `tests/`.
- FR-2.3 Schema validation with clear errors.
- FR-2.4 Semantic versions; a published version is immutable.
- FR-2.5 Per-pack voice settings: voice ID, fast TTS model by default, turn timeout, turn eagerness.
- FR-2.6 Compiler-enforced rules: replies of one or two sentences, prompt size budget, low temperature.

### FR-3 Pack compiler
- FR-3.1 Pack → ElevenLabs agent config via the ElevenLabs CLI / API.
- FR-3.2 Emits: system prompt, first message, voice, pinned LLM model, temperature, webhook tool, workflow with Say Literal nodes, eval criteria, data collection fields.
- FR-3.3 Idempotent; one ElevenLabs agent version per pack version.
- FR-3.4 Golden-file tests: same pack in → same config out.
- FR-3.5 Deploy target: Fruition workspace (pilot) or client workspace (later).

### FR-4 Decision tool
- FR-4.1 `POST /tools/decide_next_step`, authenticated per tenant.
- FR-4.2 Groq picks `state` and `intent` only.
- FR-4.3 Hard 800 ms deadline; on timeout or error return the fallback.
- FR-4.4 Response: `{state, intent, instructions, approved_line, allowed_next_actions}`.
- FR-4.5 Called only at decision points: qualifying answer, objection/question, before transfer or end.
- FR-4.6 Prompt rule: if the tool fails, say the fallback line, then end or transfer.
- FR-4.7 Filler phrase configured per pack while the tool runs.
- FR-4.8 Every decision logged with latency.

### FR-5 Call state
- FR-5.1 Redis keyed by `conversation_id`.
- FR-5.2 Write-through to Postgres.

### FR-6 Knowledge
- FR-6.1 Ingest PDF, DOCX, Markdown → chunks → embeddings → pgvector.
- FR-6.2 One namespace per tenant + pack, row-level security.
- FR-6.3 Retrieval only in Q&A and objection states.
- FR-6.4 Score threshold; below it, return the handoff line.

### FR-7 Scheduler, compliance gate, pacer
- FR-7.1 CSV lead import (E.164, name, timezone, consent, custom fields).
- FR-7.2 Gate in code: calling hours by lead timezone, do-not-call list, consent flag, attempt cap.
- FR-7.3 Pacer: fixed calls-per-minute cap; dialer-driven when a dialer connector exists.
- FR-7.4 Pins a pack version on every call, sticky by lead ID hash.
- FR-7.5 Test-number allowlist enforced outside production.

### FR-8 Telephony connectors
- FR-8.1 One interface: `place_call`, `resolve_context`, `handoff`, `capabilities`.
- FR-8.2 Capabilities: who starts the call, transfer type, context to human, agent availability.
- FR-8.3 ElevenLabs numbers — pilot default.
- FR-8.4 Twilio native — outbound via ElevenLabs API, warm transfer with spoken summary.
- FR-8.5 Amazon Connect — outbound via `StartOutboundVoiceContact`, escalate to queue, `handoff_summary` via `UpdateContactAttributes`, cross-account IAM role.
- FR-8.6 Client SIP trunk — cold transfer via SIP REFER, context in SIP headers.

| | ElevenLabs numbers | Twilio | Amazon Connect | SIP trunk |
|---|---|---|---|---|
| Starts call | Us (EL API) | Us (EL API) | Connect | Us (EL SIP API) |
| Transfer | Cold | Warm | Queue escalation | Cold REFER |
| Context to human | — | Spoken summary | Whisper flow | SIP headers |
| Knows free agents | No | No | Yes | Via dialer |
| Extra latency | — | — | ~3 s at start | Carrier |

### FR-9 Initiation webhook
- FR-9.1 Resolves `call_ref` / Connect `contact_id` → lead, tenant, pack version.
- FR-9.2 Returns dynamic variables before the first turn.

### FR-10 Human handoff
- FR-10.1 Transfer target per pack (number or queue).
- FR-10.2 Summary built from call state, delivered per connector.

### FR-11 Dialer connector (optional)
- FR-11.1 `free_agents`, `create_lead`, `disposition`.
- FR-11.2 Amazon Connect can serve as both telephony and dialer.

### FR-12 Post-call pipeline
- FR-12.1 Webhook with signature verification.
- FR-12.2 Inbox: each event processed exactly once (keyed by `conversation_id`).
- FR-12.3 Ledger: transcript, eval results, data collection, decisions, timings.

### FR-13 Scanner and auto-pause
- FR-13.1 Rules: forbidden phrases, missing disclosure, claims outside approved lines.
- FR-13.2 Runs on 100% of calls.
- FR-13.3 Any breach pauses that pack version and sets canary weight to 0.
- FR-13.4 Mid-call scan (later, if ElevenLabs streams transcripts).

### FR-14 Release manager
- FR-14.1 Release record: tenant, pack, version, EL agent version, weight, state.
- FR-14.2 First launch ramp: simulations → 5 internal calls → 20 calls/day × 3 days → full.
- FR-14.3 Update canary: 5–10% of the client's calls.
- FR-14.4 Promote: ≥ 50 calls, zero breaches, eval pass rate ≥ current, tool p95 in target.
- FR-14.5 Rollback: one command; in-flight calls finish on their version.
- FR-14.6 Simulations must pass before any canary.

### FR-15 Tenancy
- FR-15.1 Tenant config: workspace mode (Fruition or client), connectors, secret references.
- FR-15.2 `tenant_id` on every row; Postgres row-level security.
- FR-15.3 Dedicated deployment available as an option.

## 7. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | Turn latency p50 ≤ 1.2 s, p95 ≤ 2.0 s, measured per step on real calls |
| NFR-2 | Decision tool p95 ≤ 800 ms including network |
| NFR-3 | All real-time components in the callers' region |
| NFR-4 | Tenant data isolated by row-level security and per-tenant namespaces |
| NFR-5 | Secrets only in the secret store; never in the repo or agent transcripts |
| NFR-6 | Every call traceable end to end by one trace ID |
| NFR-7 | Post-call processing idempotent |
| NFR-8 | Cost per call recorded |
| NFR-9 | No outbound call to a non-allowlisted number outside production |

## 8. Data model (initial)

`tenants` · `packs` · `pack_versions` · `releases` · `leads` · `calls` · `call_states` · `decisions` · `events_inbox` · `kb_documents` · `kb_chunks` · `breaches` · `connector_instances`

## 9. Tech stack

| Area | Choice |
|---|---|
| Voice | ElevenLabs Agents (Enterprise), ElevenLabs CLI, staging + production workspaces |
| Telephony | ElevenLabs numbers, Twilio, Amazon Connect (AWS SDK), SIP |
| LLMs | ElevenLabs hosted fast LLM; Groq for decisions; embedding API |
| Backend | Python 3.12+, FastAPI, Pydantic, uv |
| Workers | arq / Celery / Procrastinate (pick one) |
| Data | Postgres + pgvector, Redis, Alembic |
| Infra | Docker, Docker Compose, cloud host in callers' region, secret store, IAM roles |
| Quality | pytest, Testcontainers, ruff, mypy, GitHub Actions |
| Observability | Structured logs, trace IDs, latency and cost metrics |

## 10. Client onboarding

**Client provides:** sign-off contact; persona; voice choice; call objective; qualifying questions; approved fixed lines; knowledge documents; forbidden claims; outcomes and good-call criteria; sample leads CSV; transfer target; telephony details at go-live (Twilio credentials or Amazon Connect instance, region, IAM role, queue, whisper flow).

**Steps:** tenant config → intake → scaffold pack (client signs off lines and rules) → ingest knowledge → pick connectors → compile to staging and pass simulations → build a connector only if the type is new → test calls → first-launch ramp.

Client A: knowledge base and persona in the pilot. Client B: not settled, out of scope.

## 11. Engineering system: Claude Code harness and software factory

Claude Code builds the platform; it is not part of the product's runtime. Humans own contracts, legal lines, rules, migrations and the harness itself.

### 11.1 Repository layout

```
voice-agent/
  CLAUDE.md                 project rules for agents (imports AGENTS.md if used)
  .claude/
    settings.json           permissions, hooks, enabled plugins (committed)
    settings.local.json     personal overrides (gitignored)
    agents/                 subagents
    skills/                 project skills
    hooks/                  hook scripts
  .mcp.json                 project MCP servers
  docs/
    prd/PRD.md
    adr/                    ADR-001 … decisions
    specs/                  one spec per feature
  src/orchestrator/
    contracts/  decision/  compiler/  scheduler/  gate/
    knowledge/  ledger/  scanner/  releases/  connectors/  api/
  tenants/<client>/tenant.yaml
  packs/<client>/<pack>/    pack.yaml · lines.yaml · knowledge/ · tests/
  elevenlabs/               generated agent configs (CLI-managed)
  migrations/
  tests/  contract/ golden/ rules/ unit/ integration/ e2e/
  docker-compose.yml  pyproject.toml  Makefile
  .github/workflows/
```

### 11.2 The context layer
- **CLAUDE.md**: product one-pager, architecture rules ("ElevenLabs writes, Groq steers", "legal lines never generated", "custom code only in connectors"), commands (`make test`, `make dev`), definition of done, protected paths.
- **ADRs** for every settled decision, so agents read why, not just what.
- **Specs** per feature in `docs/specs/`, linked from GitHub Issues.
- Disable unrelated global plugins in project settings to keep context lean.

### 11.3 Guardrails (hooks and permissions)

| Hook | Event | Action |
|---|---|---|
| Protected paths | PreToolUse (Edit/Write) | Block edits to `contracts/`, `packs/*/lines.yaml`, `rules`, `migrations/`, `CLAUDE.md`, `.claude/`, `.github/` without approval |
| Secrets | PreToolUse (Read/Bash) | Block reading `.env` and secret files |
| Live calls | PreToolUse (Bash) | Block outbound-call commands unless the number is allowlisted |
| Git | PreToolUse (Bash) | Block push to `main`, force push, `reset --hard` |
| Fast check | PostToolUse (Edit/Write) | ruff + tests for the touched module |
| Done gate | Stop | Full test suite + mypy must pass |

### 11.4 Reach (MCP and CLIs)
- GitHub via `gh`, Postgres (read-only, local), Serena for symbol navigation, ElevenLabs CLI against the **staging** workspace only, Context7 or docs fetch for library docs.

### 11.5 Skills (project)
- `new-pack` — scaffold a client pack from the intake checklist.
- `new-connector` — scaffold a connector against the interface + contract tests.
- `compile-agent` — compile a pack and diff against the deployed config.
- `run-el-tests` — run ElevenLabs simulations for a pack and summarise failures.
- `onboard-client` — tenant config + pack + ingest + staging compile.
- `latency-report` — pull per-turn timings and report p50/p95.

### 11.6 Subagents
- `compliance-reviewer` (read-only) — checks prompts, lines, rules and scanner coverage.
- `connector-builder` — implements one connector in a worktree.
- `test-writer` — writes tests from the spec before implementation.
- `reviewer` (read-only) — reviews diffs against the spec and CLAUDE.md, separate from the author.

### 11.7 Verification
- Contract tests for every connector implementation.
- Golden tests for the compiler.
- Rule tests for the compliance gate and scanner.
- Fake ElevenLabs webhook fixtures for the decision tool and post-call pipeline.
- Testcontainers for Postgres + Redis per test session.
- ElevenLabs simulations as the release gate.
- Real-call latency runs as the final gate.

### 11.8 The Claude loop
Every task runs the same loop: **read spec → plan → (human approves plan) → write tests → implement → hooks check each edit → Stop gate runs the suite → reviewer subagent → human merges.** An agent never grades its own work: the tests and a separate reviewer do.

### 11.9 Graph engineering
- **Code graph**: Serena gives symbol-level navigation (find references, implementations) so agents edit precisely and keep context small.
- **Task graph**: work is a dependency graph, not a list.

```
spec → plan → contracts (human gate)
              ├─ decision tool ─┐
              ├─ compiler ──────┤
              ├─ knowledge ─────┼→ integrate → EL simulations → review → human merge
              ├─ scheduler/gate ┤
              └─ post-call ─────┘
```
Nodes run in parallel only after their inputs (contracts) are frozen.

### 11.10 Software factory maturity

| Level | Mode | Enter when |
|---|---|---|
| L0 Pair | One session, plan approved by a human, gates check the result | Day 1 (contracts, harness, first slice) |
| L1 Milestone factory | Human approves contracts; a workflow fans out agents in git worktrees; each branch must pass gates; human merges PRs | Contracts frozen and gates have caught real failures |
| L2 Headless | GitHub issue → `claude -p` in CI → PR | Gates have run without surprises for weeks |

Pitfalls to guard against: self-grading, agents editing legal lines or rules, parallelising before contracts, context bloat, unbounded cost.

## 12. Milestones

| Milestone | Content |
|---|---|
| M0 Harness (day 1–2) | Repo, CLAUDE.md, hooks, settings, docker-compose, CI, contracts frozen, latency spike |
| M1 Pilot (day 3–10) | All FRs in pilot form, Client A + demo pack, canary + rollback, latency measured |
| M2 Connectors | Twilio, Amazon Connect, SIP; dialer connector |
| M3 Production | Client workspace mode, second zone, RLS hardening, mid-call scan, dashboards |

**Two-week split**

| Day | Person A (real-time) | Person B (control & async) |
|---|---|---|
| 1 | Latency spike on a real call | Repo, harness, Docker, access requests |
| 2 | Contracts (both) | Contracts (both) |
| 3 | Decision tool, Redis, fallback | Tenant + pack loader, Client A + demo skeletons |
| 4 | Pack compiler | Knowledge ingest + retrieval |
| 5 | First Client A agent in staging | Release records + version pins |
| 6 | Simulations as a gate | Scheduler, gate, pacing, CSV |
| 7 | Transfer, close, fallback | Post-call webhook, inbox, ledger |
| 8 | Prompt and flow tuning | Scanner, auto-pause, rollback |
| 9 | Latency p50/p95 on real calls | Canary run + rollback |
| 10 | Demo + buffer | Demo + buffer |

## 13. Risks

| Risk | Mitigation |
|---|---|
| Real-call latency over target | Day-1 spike; decision tool only at decision points; region co-location |
| Tool timeout not configurable in ElevenLabs | Our own 800 ms deadline + prompt fallback rule |
| No pre-speech guardrail | Fixed lines for legal words, narrow prompt, low temperature, 100% post-call scan, auto-pause |
| Amazon Connect ~3 s start + limited availability | Measure; request access early; keep as connector, not core |
| Access lead times (keys, numbers, workspaces) | Request everything on day 1 |
| Harness setup eats the sprint | Minimal harness on day 1; add skills and subagents as needed |

## 14. Open questions

**Decisions**
- Callers' region.
- Twilio or Amazon Connect, per client.
- Our pgvector knowledge base or ElevenLabs' built-in one.
- Background worker library.

**ElevenLabs**
- Webhook tool timeout configurable per tool?
- Transcript streaming during a call?
- Billing after transfer?
- Enterprise concurrency and burst terms?
- Partner console for many workspaces?
- Amazon Connect access; two agent versions on one Connect flow?

**Client A**
- Who signs off lines and go-live?
- Callers' timezone and calling hours?
- Who answers the transfer number during tests?

## 15. Decisions log (become ADRs)

1. ElevenLabs only, at scale; Enterprise plan.
2. ElevenLabs writes replies; Groq steers via `decide_next_step` at decision points.
3. Legal lines are fixed: first message + Say Literal workflow nodes.
4. Tool failure → fallback line, then end or transfer.
5. No pre-speech guardrail; prevent + detect + auto-pause.
6. Redis call state with write-through to Postgres.
7. pgvector per tenant + pack with RLS and a score threshold.
8. Multi-tenant by default; dedicated deployment optional.
9. One ElevenLabs agent per client pack; Fruition or client workspace.
10. Telephony-agnostic via connectors; custom code only in connectors.
11. Outbound only.
12. Python / FastAPI.
13. Scheduler pins pack version per call; 5–10% canary.
14. Latency target p50 ≤ 1.2 s, p95 ≤ 2.0 s.
15. Claude Code is the factory, not the runtime; humans own contracts, lines, rules, migrations and the harness.
