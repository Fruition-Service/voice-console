# Access checklist

Request these on day 1; lead times are the main schedule risk (PRD §13). Nothing here is needed to
run the scaffold locally. Keys go in the secret store (or your local `.env`), never in the repo.

| # | What | Why | Env var / where | Owner | Status |
|---|---|---|---|---|---|
| 1 | ElevenLabs **staging** workspace + API key | Compile agents, run simulations | `ELEVENLABS_API_KEY` | | ☐ |
| 2 | ElevenLabs **production** workspace | Live calls after the ramp | secret store only | | ☐ |
| 3 | ElevenLabs Enterprise terms (concurrency, burst, tool timeout, transcript streaming) | Answers in open-questions.md | — | | ☐ |
| 4 | ElevenLabs CLI installed and logged in to **staging only** | Pack compiler deploys via CLI/API | `npm i -g @elevenlabs/cli` (check current docs) | | ☐ |
| 5 | ElevenLabs phone number(s) for tests | Pilot telephony (FR-8.3) | ElevenLabs console | | ☐ |
| 6 | Allowlisted test numbers (team phones) | No call to other numbers outside prod (NFR-9) | `ALLOWED_TEST_NUMBERS` | | ☐ |
| 7 | Groq API key | `decide_next_step` state/intent picker | `GROQ_API_KEY` | | ☐ |
| 8 | Embedding provider key | Knowledge ingest | `EMBEDDING_API_KEY` | | ☐ |
| 9 | Cloud account in the callers' region | Real-time components co-located (NFR-3) | — | | ☐ |
| 10 | Secret store | NFR-5 | — | | ☐ |
| 11 | GitHub repo (personal or Fruition org) | CI in `.github/workflows/ci.yml` runs once pushed | `git remote add origin …` | | ☐ |
| 12 | Client A: persona, approved lines, knowledge docs, sample leads CSV, transfer number | Client A pack (PRD §10) | `packs/client-a/` | | ☐ |
| 13 | Twilio account (if Client A uses it) | Twilio connector (FR-8.4) | secret store | | ☐ |
| 14 | Amazon Connect instance + cross-account IAM role (deferred) | Connect connector (FR-8.5) | secret store | | ☐ |
