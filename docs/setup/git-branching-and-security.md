# Git Branch Isolation, Security & Client Deployment Guide

This guide defines how **`voice-orchestrator`** manages shared development, protected branches, and per-client active deployments using Git, GitHub Rulesets, CI, and local agent hooks.

---

## 1. Architectural Mapping in This Repo

The platform consists of three isolation layers:

| Layer | Repo Path | Responsibility |
|---|---|---|
| **Shared Core** | `src/voice_orchestrator/`, `migrations/`, `web/` | Shared business logic, FastAPI endpoints, decision engine, RLS DB layer, workers, and console UI |
| **Tenants** | `tenants/<tenant_id>/tenant.yaml` | Client-specific config, CRM field mapping, agent IDs, dynamic variables, and data isolation (`tenant_id` + Postgres RLS) |
| **Packs** | `packs/<client>/<pack>/` | Modular, versioned industry capabilities (`pack.yaml`, `lines.yaml`, `rules.yaml`, `knowledge/`) |

### Registered Clients & Abbreviations

| Client Name | `tenant_id` | Official `{{client_abbr}}` | Deployment Branch (when active) |
|---|---|---|---|
| True Voice Hub | `client-a` | `tvh` | `deploy-tvh` (not created until first active deployment) |

> **Rule**: Do not create `deploy-{{client_abbr}}` merely because a tenant folder is added. Create a `deploy-*` branch only when that client requires an independently controlled active deployment or release cadence.

---

## 2. Branch Hierarchy & Naming Rules

```text
main                       ← Stable, production-ready shared core (PR-only)
 ├── develop               ← Integration of upcoming development changes (PR-only)
 │    ├── feature/*        ← Isolated feature development
 │    └── fix/*            ← Bug fixes targeting develop (or hotfix/* for urgent main/deploy patches)
 ├── deploy-tvh            ← Controlled active deployment for True Voice Hub (when active)
 └── deploy-{{client_abbr}}
```

### Mandatory Naming Rules for Deployment Branches
Every client-specific deployment branch **must** follow `deploy-{{client_abbr}}` (e.g., `deploy-tvh`, `deploy-acme`):
1. Lowercase letters only; hyphens only as separators (no spaces, underscores, or full names unless the abbreviation is the full name).
2. One unique official abbreviation per client (register in the table above before creating a branch).
3. Never create a `deploy-*` branch without identifying the corresponding `tenants/<tenant_id>/` entry.
4. Check `git branch -a` for existing branches and abbreviation collisions first.
5. Never silently rename or force-push an existing `deploy-*` branch.

---

## 3. Non-Negotiable Isolation & Sync Rules (With Explanations)

| Rule | Why It Exists |
|---|---|
| **Git isolation ≠ Tenant/DB isolation** | A Git branch controls *which code version* runs for a deployment; Postgres RLS (`tenant_tx` + `app.tenant_id`), auth (`Principal`), and `tenants/` config control *which client's data and config* are accessible at runtime. |
| **Never duplicate the core per client** | Forking `src/voice_orchestrator/` per client causes permanent drift and makes security/bug fixes expensive to backport. Client differences belong in `tenants/` or `packs/`. |
| **No direct pushes to `main`, `develop`, or `deploy-*`** | Forces every change through CI (`ruff`, `mypy --strict`, `pytest` including Testcontainers integration tests) and keeps a reviewable PR audit trail. |
| **Never auto-merge `develop` into `deploy-*`** | Clients can run different verified release versions. Each `deploy-*` branch advances only intentionally after compatibility and tenant/pack checks pass. |
| **Immutable secrets never in Git** | `.env`, `.env.*`, `*.pem`, `*.key`, and `secrets/` are gitignored and blocked by `.claude/hooks/secrets_guard.py`. Client secrets live in environment/secret stores per deployment target. |
| **Protected paths require human review** | `contracts/`, `packs/**/lines.yaml`, `packs/**/rules.yaml`, `migrations/`, `.github/`, `.claude/`, and `CLAUDE.md` carry legal, schema, or governance weight and trigger `protect_paths.py`. |

### Change Impact Assessment Checklist
Before starting work, classify every change:
1. **Shared core change** (`src/voice_orchestrator/`, `migrations/`, `web/`) → impacts all deployments; develops in `feature/*` → PR to `develop` → PR to `main` → selective promotion to active `deploy-*`.
2. **Tenant config change** (`tenants/<id>/tenant.yaml`) → must not alter other tenants.
3. **Pack change** (`packs/<client>/<pack>/`) → versioned independently; adheres to `lines.yaml` / `rules.yaml` protections.
4. **Client deployment promotion** → merge commit or controlled cherry-pick from `main` into `deploy-{{client_abbr}}` via PR after verifying CI + tenant config + enabled packs.

---

## 4. Defense-in-Depth Enforcement

1. **Local / AI Guardrails (`.claude/hooks/git_guard.py`)**:
   - Blocks `git push` directly to `main`, `master`, `develop`, or `deploy-*` (both explicit targets and bare `git push` while checked out on those branches).
   - Blocks `--force`, `-f`, `+<ref>`, `git reset --hard`, `git clean -f`, discarding all changes (`git checkout .` / `git restore .`), and deleting protected branches (`git branch -D` or `git push --delete`).
2. **CI Checks (`.github/workflows/ci.yml`)**:
   - Runs `make lint`, `make typecheck`, and `make test` (unit + integration with Testcontainers) on every PR and every push to `main`, `develop`, and `deploy-*`.
3. **GitHub Branch Rulesets (Server-Side Enforcement)**:
   - Even if local hooks are bypassed, GitHub rejects unapproved pushes, force pushes, deletions, and failing CI.

---

## 5. First-Time Setup Guide (`Fruition-Service` GitHub + Rulesets)

Your local Git and SSH (`~/.ssh/config` + `~/.gitconfig-fruition`) are already configured so any remote under `Fruition-Service/` uses SSH host `github-fruition` (`~/.ssh/id_ed25519_fruition`, GitHub user `priyanshu916`) and commits with `priyanshu@fruitionservices.io`.

### Step 1: Create the Empty Private Repo on GitHub
1. Sign into GitHub as **`priyanshu916`** and open the **`Fruition-Service`** organization.
2. Create a new **Private** repository named `voice-orchestrator` (**do not** initialize with README, `.gitignore`, or license—the local repo already has the baseline commit).

### Step 2: Bootstrap Remote Branches (One-Time Initial Push)
Run these commands **before** turning on the PR-only Ruleset so `main` and `develop` exist on GitHub first:

```bash
# Verify SSH identity is priyanshu916
ssh -T git@github-fruition

# Push initial baseline branches
git push -u origin main
git push -u origin develop

# Push your current working branch and open a PR into develop
git push -u origin feature/git-governance
```

### Step 3: Configure GitHub Rulesets (Securing the Branches)
In GitHub → `Fruition-Service/voice-orchestrator` → **Settings** → **Rules** → **Rulesets** → **New branch ruleset**:

- **Ruleset Name**: `Protect Core & Client Deployments`
- **Enforcement status**: `Active`
- **Target branches** (add all three patterns):
  - `Include default branch` (covers `main`)
  - `Include by pattern`: `develop`
  - `Include by pattern`: `deploy-*`
- **Rules to enable**:
  - [x] **Restrict deletions** (prevents deleting `main`, `develop`, or any `deploy-*`)
  - [x] **Block force pushes** (preserves immutable audit trail and SHA traceability)
  - [x] **Require a pull request before merging**:
    - Required approvals: **`0`** (CI-gated solo/small-team workflow; bump to `1` when team reviewers are added)
    - [x] Dismiss stale pull request approvals when new commits are pushed *(recommended once approvals ≥ 1)*
  - [x] **Require status checks to pass**:
    - [x] Require branches to be up to date before merging
    - Add required check: **`check`** (the job name in `.github/workflows/ci.yml`)
  - [x] **Restrict creations** *(optional)* — allow only org admins/maintainers to create new `deploy-*` branches so client abbreviations stay controlled.

> **Optional later**: Add a `.github/CODEOWNERS` file and enable *"Require review from Code Owners"* once multiple engineers work in the repo so changes to `contracts/`, `packs/**/lines.yaml`, `migrations/`, and `.github/` require explicit sign-off.
