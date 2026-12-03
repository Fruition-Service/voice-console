# Architecture decision records

Settled decisions. Agents read these for the *why*. Add a new ADR rather than editing an accepted one.

| # | Decision | Status |
|---|---|---|
| [001](001-elevenlabs-only.md) | ElevenLabs only, at scale | Accepted |
| [002](002-elevenlabs-writes-groq-steers.md) | ElevenLabs writes, Groq steers | Accepted |
| [003](003-fixed-legal-lines.md) | Words with legal weight are never generated | Accepted |
| [004](004-tool-failure-fallback.md) | Tool failure: say the fallback line, then end or transfer | Accepted |
| [005](005-no-pre-speech-guardrail.md) | No pre-speech guardrail: prevent, detect, auto-pause | Accepted |
| [006](006-redis-call-state.md) | Redis call state with write-through to Postgres | Accepted |
| [007](007-pgvector-knowledge.md) | pgvector knowledge base per tenant + pack | Accepted |
| [008](008-multi-tenant.md) | Multi-tenant by default; dedicated deployment optional | Accepted |
| [009](009-one-agent-per-pack.md) | One ElevenLabs agent per client pack | Accepted |
| [010](010-telephony-agnostic.md) | Telephony-agnostic via connectors | Accepted |
| [011](011-outbound-only.md) | Outbound only | Accepted |
| [012](012-python-fastapi.md) | Python and FastAPI | Accepted |
| [013](013-version-pinning-canary.md) | Scheduler pins a pack version per call; 5-10% canary | Accepted |
| [014](014-latency-target.md) | Turn latency target: p50 <= 1.2 s, p95 <= 2.0 s | Accepted |
| [015](015-claude-code-factory.md) | Claude Code is the factory, not the runtime | Accepted |
| [016](016-arq-workers.md) | arq for background workers | Accepted |
| [017](017-client-a-qualifier-scope.md) | Client A: AI replaces the stage-1 qualifier only | Superseded by 023 |
| [018](018-lead-crm-connectors.md) | Leads in and outcomes out through pluggable lead/CRM connectors | Accepted |
| [019](019-voyage-embeddings.md) | Voyage AI embeddings: voyage-4-lite, 1024 dimensions | Superseded by 024 |
| [020](020-browser-first-no-telephony.md) | Build and test without telephony first | Accepted |
| [021](021-lead-prequalification.md) | Lead pre-qualification on every import and sync | Accepted |
| [022](022-knowledge-via-webhook.md) | Knowledge served by our webhook, not the ElevenLabs KB | Accepted |
| [023](023-fruition-sales-first-tvh-demo.md) | Fruition's own B2B sales first; True Voice Hub is the demo tenant | Accepted |
| [024](024-openai-embeddings.md) | OpenAI text-embedding-3-small; retrieval inside decide_next_step | Accepted |
| [025](025-connect-a2a-calcom-booking.md) | Amazon Connect (A2A) telephony; Cal.com booking through our tools | Accepted |
| [026](026-market-profiles-as-data.md) | Market compliance profiles as data | Accepted |

Template: copy any ADR, bump the number, keep Context / Decision / Consequences.
