# AWS EC2 + GitHub Actions (OIDC + SSM) Deployment Guide

This guide deploys the full **`voice-orchestrator`** stack (`postgres` + `redis` + `api` + `worker` + `web` + `caddy` HTTPS) onto an AWS EC2 instance in `ap-southeast-2` and wires automated deployments from GitHub Actions using **OIDC + AWS SSM** (no static SSH keys or long-lived AWS keys in GitHub Secrets).

---

## 1. Architecture on the EC2 Host

- **Caddy (`caddy:2-alpine`)**: Listens on `:80` and `:443`, terminates TLS for `APP_DOMAIN`:
  - `/tools/*`, `/health`, `/ready` → `api:8000` (direct low-latency path for ElevenLabs webhook tools).
  - `/*` (including `/api/*` Next.js rewrites) → `web:3000`.
- **FastAPI + `arq` Worker**: Built from [`Dockerfile`](../../Dockerfile), connected internally to `postgres` (`pgvector/pgvector:pg16`) and `redis` (`redis:7-alpine`).
- **Next.js Console (`web/`)**: Built from [`web/Dockerfile`](../../web/Dockerfile) with `API_URL=http://api:8000`.
- **Security**: Only ports `80` and `443` are open in the EC2 Security Group. Administration uses **AWS SSM Session Manager** (no port `22`), and Postgres/Redis are never exposed outside the Docker network.

---

## 2. Branch-to-Environment Mapping (3-Horizon SDLC)

Controlled by [`.github/workflows/deploy.yml`](../../.github/workflows/deploy.yml):

| Git Event / Branch | GitHub Environment | Target EC2 Tag |
|---|---|---|
| `push` → `develop` | `staging` | `App=voice-orchestrator`, `Environment=staging` |
| `push` → `deploy-<client_abbr>` | `deploy-<client_abbr>` | `App=voice-orchestrator`, `Environment=deploy-<client_abbr>` |
| `workflow_dispatch` | `<input environment>` | `App=voice-orchestrator`, `Environment=<input>` |

---

## 3. Provisioning Steps (Open Horizons AWS Account)

### Step 1: Authenticate to AWS
Verify your local CLI points to Josh's **Open Horizons** AWS account (click **AWS Console** in Open Horizons if needed, or run `aws login`):

```bash
aws login
aws sts get-caller-identity --output json
```

Make sure the role you assume can manage EC2, VPC Security Groups, and IAM roles/OIDC providers.

### Step 2: Run the Provisioner
```bash
chmod +x infra/aws/provision-ec2.sh
./infra/aws/provision-ec2.sh --env staging --region ap-southeast-2 --instance-type t3.medium
```

The script creates/reuses:
- GitHub OIDC provider (`token.actions.githubusercontent.com`)
- GitHub deploy IAM role (`voice-orchestrator-github-deploy`) scoped to `Fruition-Service/voice-console`
- EC2 SSM IAM role (`voice-orchestrator-ec2-ssm`)
- Security Group (`80/tcp`, `443/tcp` only)
- Ubuntu 24.04 EC2 instance + Elastic IP + 2 GB swap + Docker Compose + deploy SSH keypair

### Step 3: Cloudflare DNS Setup
In Cloudflare DNS for your custom domain:
1. Create an **`A`** record (e.g. `staging.yourdomain.com`) pointing to the **Public Elastic IP** printed by the script.
2. Start with **DNS only (gray cloud)** so Caddy completes its initial Let's Encrypt HTTP-01 certificate cleanly. Once `https://<your-domain>/ready` responds over HTTPS, you can optionally switch Cloudflare to **Proxied (orange cloud)** with SSL/TLS mode set to **Full (strict)**.

### Step 4: GitHub Environment & Deploy Key
1. In GitHub → `Fruition-Service/voice-console` → **Settings → Environments**, create environment **`staging`** (and later `deploy-tvh`, etc.) with environment variables:
   - `AWS_DEPLOY_ROLE_ARN` = the ARN printed by `provision-ec2.sh`
   - `AWS_REGION` = `ap-southeast-2`
2. Open an SSM shell on the EC2 host (`aws ssm start-session --target <INSTANCE_ID>`), print the read-only deploy key:
   ```bash
   sudo cat /root/.ssh/id_ed25519_deploy.pub
   ```
   and add it under GitHub → **Settings → Deploy keys** (`Allow write access` **unchecked**).

### Step 5: Create `/opt/voice-orchestrator/.env` on the EC2 Host
On the EC2 host via SSM:
```bash
sudo mkdir -p /opt/voice-orchestrator
# After the first workflow run clones the repo (or paste from .env.example):
sudo tee /opt/voice-orchestrator/.env >/dev/null <<'EOF'
APP_ENV=staging
APP_DOMAIN=staging.yourdomain.com
POSTGRES_PASSWORD=replace-with-strong-random-password
COOKIE_SECURE=true
SESSION_SECRET=replace-with-openssl-rand-hex-32
ADMIN_API_KEY=replace-with-openssl-rand-hex-24
TOOL_SECRETS={"client-a":"replace-with-openssl-rand-hex-24"}
ELEVENLABS_API_KEY=
ELEVENLABS_AGENT_ID=
GROQ_API_KEY=
ALLOWED_TEST_NUMBERS=[]
EOF
sudo chmod 600 /opt/voice-orchestrator/.env
```

### Step 6: Trigger Deployment
Merge `feature/aws-deploy` → `develop` (or run **Actions → deploy → Run workflow**) and verify:
- `https://<APP_DOMAIN>/ready` returns `{"status":"ok","checks":{"postgres":"ok","redis":"ok"}}`.
- `https://<APP_DOMAIN>/` loads the Next.js console.
- ElevenLabs webhook URL points to `https://<APP_DOMAIN>/tools/decide_next_step`.
