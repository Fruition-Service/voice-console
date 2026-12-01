# Linear + GitHub Team Workflow

This guide connects **Linear** to **`Fruition-Service/voice-console`** so teammates can claim isolated features (`FR-1`..`FR-15`), track progress across milestones, and stay aligned with our 3-horizon Git isolation rules ([Git Branching & Security](git-branching-and-security.md)).

---

## 1. Connect Linear to GitHub (One-Time Setup)

1. Create a **Linear** workspace (Free tier supports unlimited members) and a team (e.g. **Voice Orchestrator**, key **`VO`**).
2. In Linear **Settings → Integrations → GitHub**:
   - Connect the **`Fruition-Service`** organization and select **`voice-console`**.
   - Enable **Branch & PR automation**:
     - **On PR opened** (`feature/*` → `develop`) → move Linear issue to **In Review**.
     - **On PR merged to `develop`** → move Linear issue to **Ready for Release** (or **Done** for dev tasks).
     - **On PR merged to `main`** → move to **Released / Done**.
3. Use Linear's generated branch name or prefix with the issue ID:
   - Example: `feature/vo-12-post-call-ledger` branched off `develop`.

---

## 2. Recommended Linear Projects & Starter Issues

Map Linear **Projects** directly to the remaining Epics in [`docs/prd/PRD.md`](../prd/PRD.md):

| Linear Project | PRD IDs | Starter Issues to Create | Status |
|---|---|---|---|
| **M0 — Contracts & Baseline** | `FR-1` | Freeze `contracts/` v1.0.0 (`DecisionRequest`, `CallState`, `PostCallEvent`, `Pack`, `RuleSet`, `Knowledge*`) | Pending sign-off |
| **M0 — Cloud & Org Setup** | `NFR-3`, `NFR-5` | Make `Fruition-Service/voice-console` Private + Admin access; provision `ap-southeast-2` EC2 via `provision-ec2.sh` & merge `feature/aws-deploy` | Pending Wednesday |
| **M1 — Post-Call Ledger & UI** | `FR-12`, `NFR-7`, `NFR-8` | 1. `events_inbox` + `calls` ledger migration<br>2. `POST /webhooks/elevenlabs/post-call` (HMAC + idempotent inbox)<br>3. `arq` `process_post_call_job` + `calls:{tenant}` live stream<br>4. Console `Calls` + `Overview` pages (`UI-3`) | Ready to start |
| **M1 — Pack Compiler** | `FR-3` | 1. Compile `pack.yaml` + `lines.yaml` + `rules.yaml` → `elevenlabs/` JSON + Say Literal nodes<br>2. Golden snapshot tests (`tests/golden/`)<br>3. Staging workspace sync CLI (`deploy-pack`) | Ready to start |
| **M1 — Knowledge Base** | `FR-6` | 1. `kb_documents` + `kb_chunks` (`vector(1024)`) RLS migration<br>2. Voyage `voyage-4-lite` ingest pipeline (`PackFolderSource`)<br>3. `PgVectorKnowledgeStore` (`approved_answer` + threshold search) wired to `DecisionService` | Ready after `FR-1` |
| **M1 — Compliance Scanner** | `FR-13` | 1. `breaches` migration + deterministic/LLM claim rules (`tests/rules/`)<br>2. `arq` `scan_call_job` + auto-pause hook | Depends on `FR-12` |
| **M1 — Releases & Scheduler** | `FR-7`, `FR-14` | 1. `releases` migration + sticky version pinning + canary/rollback<br>2. Calling-hours gate (`lead.timezone`), `ALLOWED_TEST_NUMBERS` guard, `arq` pacer | Depends on `FR-12` |
| **M2 — CRM & Telephony** | `FR-8`..`FR-11` | 1. `CrmConnector` (`push_outcome` / CSV export / Google Sheets) + `tests/contract/`<br>2. Freeze `telephony_draft.py` + `initiate` webhook + Twilio / Connect / SIP adapters | Deferred (ADR-020) |

---

## 3. Teammate Workflow Rules (Strict Isolation)

1. **One Linear issue = one `feature/<issue-id>-<slug>` branch** off `develop`.
2. **Never push directly** to `main`, `develop`, or `deploy-*` (enforced by GitHub Rulesets + `.claude/hooks/git_guard.py`).
3. **Protected paths require human review** (`src/voice_orchestrator/contracts/`, `packs/**/lines.yaml`, `packs/**/rules.yaml`, `migrations/`, `CLAUDE.md`, `.claude/`, `.github/`).
4. **Before opening a PR to `develop`**:
   - Write/update the feature spec in `docs/specs/` if introducing new behavior.
   - Run `make check` (`ruff` + strict `mypy` + `pytest` unit & integration) and `cd web && npm run lint && npm run build`.
   - Include a **Change Impact Assessment** (`core`, `tenants/`, `packs/`, or `deploy-*`) in the PR description.
5. **Never store secrets in Git or Linear**: API keys stay in `.env` locally and host/secret stores in deployed environments.
