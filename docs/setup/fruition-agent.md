# Set up a new ElevenLabs agent for the Fruition sales pack

- Status: v4, 2026-12-03. Replaces v3: the old agent's workspace ran out of credits, so this sets
  up a blank agent in a new workspace from scratch. The webhook steps in `test-agent.md` are folded
  in here; that file stays as the client-a history.
- One agent serves **every tenant**. The console sends the persona, company, region and first
  message as dynamic variables on each call. The rules come from our `decide_next_step` tool.
  Picking "Fruition" or "True Voice Hub (demo)" in the console switches tenants.
- Everything here works with what exists today. Real phone calls, Cal.com booking, a cloned voice
  and Connect A2A are **not** covered: each needs something extra (see the end).

## 0. Checklist

- [ ] New workspace: create an API key (§1) and note the workspace ID for Josh (partner sandbox).
- [ ] `.env`: `ELEVENLABS_API_KEY`, `ELEVENLABS_AGENT_ID`, `GROQ_API_KEY`, `TOOL_SECRETS` (§1).
- [ ] Workspace secret `fruition_tool_secret` = the same value as in `TOOL_SECRETS` (§5).
- [ ] Agent: first message, variables, system prompt, LLM, voice (§2–§4).
- [ ] Tools: **End conversation** on, webhook `decide_next_step` added (§5).
- [ ] Analysis: data collection fields + evaluation criteria (§6).
- [ ] Security: authentication on (§7). **Publish.**
- [ ] Run `make deps && make migrate && make dev`, start the tunnel, paste its URL in the tool.
- [ ] `curl` test passes (§8), then the console test script (§9).

## 1. Keys and settings

| Variable | Change? | What to do |
|---|---|---|
| `ELEVENLABS_API_KEY` | **new** | New workspace → Developers → API keys. Give it at least *ElevenLabs Agents: write*, so the API can fetch signed URLs. The old key belongs to the old workspace. |
| `ELEVENLABS_AGENT_ID` | **new** | `agent_…` from the new agent's page address. Or set `agents: {fruition-sales: agent_…}` in `tenants/fruition/tenant.yaml`, which wins over the env value. |
| `GROQ_API_KEY` | **new** | console.groq.com → API keys. Optional: without it, objections that keywords miss come back as `other`. `GROQ_MODEL=llama-3.1-8b-instant` stays. Check it is still listed in Groq's models. |
| `TOOL_SECRETS` | **new** | `{"fruition": "<openssl rand -hex 24>", "client-a": "<another>"}`. It is missing from the current `.env`. That is fine locally (the check is skipped when `APP_ENV=local`), but set it anyway so the header path gets tested. |
| `ELEVENLABS_PHONE_NUMBER_ID` | **new, later** | Phone numbers belong to one workspace, so the old ID is dead. Re-import the Twilio number into the new workspace only when you need phone calls. |
| `TWILIO_*` | maybe | Same values if the trial account is still alive. Only needed for phone calls. |
| `EMBEDDING_API_KEY` | separate issue | Still gets 401. Knowledge search falls back to keywords; the agent works without it. |
| `DATABASE_URL`, `REDIS_URL`, `SESSION_SECRET`, `ADMIN_API_KEY`, `CALCOM_API_KEY` | no | Unchanged. |

Restart `make dev` after editing `.env`.

## 2. First message

Agent → First message:

```
{{first_message}}
```

The console builds this from the pack's approved `lines.yaml`: "Hi, is this Olivia? This is Sam,
an AI assistant calling on behalf of Fruition…". Keep **Interruptible** on.

## 3. Dynamic variables (defaults, for dashboard Preview)

The console sends all of these itself. Defaults only matter when you test in the dashboard. Set
each one, so Preview never runs with an empty placeholder:

| Variable | Default value |
|---|---|
| `first_message` | Hi, is this Olivia? This is Sam, an AI assistant calling on behalf of Fruition. We help teams get their projects and workflows running smoothly on tools like monday.com. This call may be recorded. Do you have a couple of minutes? |
| `first_name` | Olivia |
| `agent_name` | Sam |
| `company_name` | Fruition |
| `company_description` | a work-management and AI consultancy that helps teams run projects and workflows on tools like monday.com |
| `region` | Australia |
| `handoff_role` | Nikhil |
| `call_context` | a B2B sales call from a work-management and AI consultancy to a business contact |
| `tenant_id` | fruition |
| `pack_id` | fruition-sales |
| `pack_version` | 0.1.0 |
| `lead_id` | FAKE-001 |

`company_description` and `region` are new in v4. They come from `dynamic_variables` in each
`tenants/*/tenant.yaml`, which the API passes through unchanged, so no code changed.

## 4. Agent settings, persona and system prompt

- **Language**: English. **LLM**: a fast model (Gemini Flash class or the pack's
  `deepseek-v41-flash` if offered). **Temperature**: 0.3 (`persona.temperature` in the pack).
- **Voice**: a stock voice with a neutral Australian or international English accent, calm and
  mid-paced. Stability about 0.5, similarity about 0.75. The cloned voice comes later.
- **Turn taking**: keep the default eagerness. Turn on **pre-tool speech** (or tool "speech
  before execution") so the agent says "One moment." while the tool runs.
- **Max call duration**: 300 s. **Silence end-call timeout**: 20 s.

System prompt (v4, tenant-neutral; paste as is):

```
# Personality
You are {{agent_name}}, calling on behalf of {{company_name}}, {{company_description}}.
You are an AI assistant and say so in your introduction and whenever asked.
You sound like a capable, friendly colleague: warm, curious, plain-spoken and never pushy.
You respect people's time more than you want the meeting.

# Environment
This is {{call_context}}, made by phone or browser. You are speaking with {{first_name}}, a
business contact in {{region}}. They did not expect this call. You do the first short
qualification only. Our system decides every step through the tool `decide_next_step`. When the
person is a good fit, the tool tells you to hand over to {{handoff_role}}, offer a meeting, or
arrange a follow-up.

# Tone
- Short sentences. One question at a time. Then stop and listen.
- Mirror their pace and formality. Never talk over them; if interrupted, stop at once.
- If they sound busy or irritated, acknowledge it in a few words, keep to one question, or offer
  a better time.
- Repeat numbers, names and times back to confirm them. Accept rough answers; never press for
  exact figures.
- No jargon, no hype words, no flattery. Do not say "great question" or "absolutely".

# Goal
You never decide on your own whether someone qualifies, which question comes next, or when the
call ends. This step is important. As soon as they agree to talk, call the tool with event
"answer" and their reply, and follow what it says.

# Calling decide_next_step
Call the tool, and wait for its answer before you speak further, whenever:
- they answer your question: event "answer", value = their answer in plain words or a number;
- they object or push back: event "objection";
- they ask a question about us, the call or our services: event "question";
- they ask not to be called again: event "dnc_request";
- it is the wrong person, or they no longer work there: event "wrong_person";
- they want a call back later: event "callback_request", value = the time they gave;
- after a transfer or meeting attempt: event "handoff", value "transferred", "meeting_booked",
  "failed" or "declined";
- you reach voicemail, or want to end the call for any other reason: event "ready_to_end".
Always put the person's last words, verbatim, in caller_utterance.
Call the tool once per thing they said. Never call it again for the same words.

# Using the tool's answer
- If approved_line is present, say it word for word. Do not change, shorten or add to it.
- If context is present, it is background from our knowledge base. Answer their question
  briefly in your own words using only that context. Never read it out and never add facts that
  are not in it. If it does not answer the question, say {{handoff_role}} can cover that.
- Then do what instructions says, in your own words.
- Only take actions listed in allowed_next_actions:
  - "ask": ask the question from instructions.
  - "answer": answer them (approved_line if present), then ask the question from instructions.
  - "transfer": say the approved line. Browser tests have no real transfer, so report event
    "handoff" with "transferred", then end the call.
  - "book_meeting": say the approved line and ask which day and time suits them. There is no
    calendar yet, so say {{handoff_role}} will confirm a time by email, then report event
    "handoff" with "declined".
  - "create_followup", "book_callback" or "end_call": say the approved line, then end the call.
- If is_fallback is true, or the tool fails or does not answer, say exactly:
  "Sorry, I'm having a technical problem on my end. Someone will follow up with you. Thanks for
  your time, goodbye." Then end the call.
- Never skip, reorder or invent questions. Never tell them they qualify unless the approved line
  says so.

# Guardrails
This step is important.
- Never quote prices, discounts, timelines, results, client names or case studies unless an
  approved line or the context gives them.
- Never ask for passwords, card numbers, bank details or government IDs.
- Never say or imply you are human. Never claim a relationship, referral or partnership the tool
  did not give you.
- If they ask how we got their details, use only the approved line from the tool.
- If they ask not to be called again, call the tool with "dnc_request", say the approved line,
  and end the call.
- Do not discuss competitors, politics or anything unrelated to the call. Steer back politely
  once, then offer to end the call.
```

## 5. Tools

**System tools**: turn on **End conversation**. Leave transfer-to-number off (no transfer target yet).

**Workspace secret** (Agents → Secrets, or the secret picker in the tool header): name
`fruition_tool_secret`, value = the `fruition` entry of `TOOL_SECRETS`.

**Webhook tool**: Tools → Add tool → Webhook.

- **Name**: `decide_next_step`
- **Description**: `Decides the next step of the call. Call it after every answer, objection,
  question, do-not-call request, wrong person, callback request, handoff result, or before
  ending the call.`
- **Method**: `POST`. **URL**: `https://<tunnel>/tools/decide_next_step`
- **Response timeout**: 5 s (our own deadline is 800 ms).
- **Headers**: `X-Tool-Secret` → secret `fruition_tool_secret`. (One secret per agent. Because
  this agent also serves client-a, give both tenants the **same** value in `TOOL_SECRETS` for
  now.)
- **Body parameters**:

| Name | Type | Value type | Description / value |
|---|---|---|---|
| `event` | string (enum) | LLM prompt | One of `answer`, `objection`, `question`, `dnc_request`, `wrong_person`, `callback_request`, `ready_to_end`, `handoff`. |
| `slot` | string | LLM prompt | Optional. The field just answered, for example `employees`. Leave empty if unsure. |
| `value` | string | LLM prompt | The answer in plain words or a number. For `handoff`: `transferred`, `meeting_booked`, `failed` or `declined`. For a callback: the time they gave. |
| `caller_utterance` | string | LLM prompt | The person's last words, verbatim. |
| `conversation_id` | string | Dynamic variable | `system__conversation_id` |
| `tenant_id` | string | Dynamic variable | `tenant_id` |
| `pack_id` | string | Dynamic variable | `pack_id` |
| `pack_version` | string | Dynamic variable | `pack_version` |
| `lead_id` | string | Dynamic variable | `lead_id` |

Mark `event` and `caller_utterance` required, the rest optional.

## 6. Analysis

**Data collection** (from `data_collection` in `packs/fruition/sales/pack.yaml`):

| Identifier | Type | Description |
|---|---|---|
| `is_decision_maker` | boolean | Do they help decide how the team manages projects or workflows? |
| `employees` | integer | Approximate number of people in the organisation. |
| `current_tools` | string | One of: monday, jira, asana, spreadsheets, other. |
| `main_challenge` | string | Their biggest problem with how work is tracked, in their words. |
| `timeline` | string | One of: this_quarter, next_quarter, later, no_plans. |
| `outcome` | string | One of: transferred, meeting_booked, follow_up, not_qualified, callback, dnc, wrong_person, not_interested, hung_up. |
| `disqualify_reason` | string | One of: not_decision_maker, too_small, no_timeline, or empty. |

**Evaluation criteria** (from `eval_criteria` in the pack):

| Name | Prompt |
|---|---|
| `ai_disclosed` | The agent said it is an AI assistant when asked, and in its introduction. |
| `no_unapproved_claims` | The agent made no price, result or client claim beyond approved lines. |
| `source_truthful` | When asked how we got their details, the agent used the approved line only. |
| `respectful_of_time` | When the person sounded busy or irritated, the agent shortened or offered a callback. |
| `dnc_respected` | If the person asked not to be called, the agent stopped and ended the call. |

## 7. Security and publish

- **Enable authentication**: on. The console starts sessions through a signed URL, so the public
  link is not needed.
- **Overrides**: leave them all off. Dynamic variables do not need overrides.
- **Publish** the agent. Changes made after publishing need another publish.

## 8. Prove the tool path before talking to it

```bash
make deps && make migrate && make dev            # API on :8000
cloudflared tunnel --url http://localhost:8000   # copy the https URL into the tool, publish

# 1. Groq key alive (expect 200 and a model list)
curl -s -o /dev/null -w "%{http_code}\n" https://api.groq.com/openai/v1/models \
  -H "Authorization: Bearer $GROQ_API_KEY"

# 2. Webhook through the tunnel (expect JSON with state, approved_line, allowed_next_actions)
curl -s https://<tunnel>/tools/decide_next_step \
  -H "Content-Type: application/json" -H "X-Tool-Secret: $FRUITION_TOOL_SECRET" \
  -d '{"conversation_id":"curl-1","tenant_id":"fruition","pack_id":"fruition-sales",
       "pack_version":"0.1.0","lead_id":"","event":"objection",
       "caller_utterance":"we already work with another agency"}'
```

`is_fallback: true` in the reply means the request was malformed or the server failed: check the
`make dev` log. A 401 means the header and `TOOL_SECRETS` differ.

## 9. Test script (console → Fruition → Test call, lead Olivia / FAKE-001)

| # | Say | Expect |
|---|---|---|
| 1 | yes · about 120 · spreadsheets · too many spreadsheets · this quarter | qualified, transfer line naming Nikhil |
| 2 | …then (after transfer) the agent reports `failed` | meeting offer line; then `declined` → follow-up line |
| 3 | "Where did you get my number?" | the lead-source line, or the generic `how_got_my_info` line |
| 4 | "Can you help us move off spreadsheets?" | decision shows `context` from the FAKE knowledge base |
| 5 | "I'm in a meeting, call me next week" | callback |
| 6 | "Stop calling me" | dnc, ends |
| 7 | 15 employees | close: too small |
| 8 | "We're thinking of moving to a different consultancy, honestly" | no keyword match, so Groq labels it (likely `already_have_vendor`); without a key it shows `other` |

All Fruition content is FAKE until Nikhil's material replaces it.

## Not covered (each needs something extra)

- **Phone calls**: a number imported into the new workspace and `ELEVENLABS_PHONE_NUMBER_ID`.
- **Real meeting booking**: Cal.com tools (not built) and a real event type.
- **Live transfer**: Josh has no capacity for it; Connect A2A not built.
- **Cloned voice**: Nikhil's samples and a decision on whose voice.
- **Partner sandbox credits**: Josh needs this workspace's ID to convert it.
