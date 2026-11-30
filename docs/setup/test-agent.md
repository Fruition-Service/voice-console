# Test agent (Client A qualifier, browser only)

- Status: v2, 2026-11-25. The agent now calls our `decide_next_step` webhook; the rules live in
  code (`packs/client-a/qualifier/rules.yaml`), not in this prompt. Replaced by the pack compiler
  output later (ADR-017, ADR-020).
- Talk to it from the console (**Test call** page) or the ElevenLabs dashboard Preview. No phone.

## 1. Make the API reachable from ElevenLabs

ElevenLabs calls the webhook from its servers, so `localhost` is not enough. Run a tunnel to the
API port and keep it open while testing:

```bash
cloudflared tunnel --url http://localhost:8000     # or: ngrok http 8000
```

It prints a public `https://….trycloudflare.com` address. The tool URL is that address plus
`/tools/decide_next_step`. The address changes every time the tunnel restarts; update the tool.

## 2. API settings (`.env`, then restart the API)

| Variable | Value |
|---|---|
| `ELEVENLABS_API_KEY` | needed by the console to start browser sessions (signed URL) |
| `ELEVENLABS_AGENT_ID` | the agent id (`agent_…`, from the agent page address bar) |
| `TOOL_SECRETS` | `{"client-a": "<long random string>"}`; the same string goes in the tool header |
| `GROQ_API_KEY` | optional: labels objections that keywords miss; without it they are "other" |

`TOOL_SECRETS` is optional locally but required outside local/test. Generate one with
`openssl rand -hex 24`.

## 3. Dashboard: add the webhook tool

Agent → **Tools** → **Add tool** → **Webhook**.

- **Name**: `decide_next_step`
- **Description**: `Decides the next step of the screening. Call it after every answer, objection,
  question, do-not-call request, wrong person, callback request, or before ending the call.`
- **Method**: `POST` · **URL**: `https://<tunnel>/tools/decide_next_step`
- **Response timeout**: 5 seconds (our own deadline is 800 ms).
- **Headers**: `X-Tool-Secret` = the `TOOL_SECRETS` value (store it as a workspace **secret**).
- **Body parameters**:

| Name | Type | Value type | Description / value |
|---|---|---|---|
| `event` | string (enum) | LLM prompt | One of `answer`, `objection`, `question`, `dnc_request`, `wrong_person`, `callback_request`, `ready_to_end`. |
| `slot` | string | LLM prompt | Optional. The field just answered, e.g. `total_unsecured_debt_usd`. Leave empty if unsure. |
| `value` | string | LLM prompt | The answer as plain words or a number: `24000`, `yes`, `self employed`, or a callback time. |
| `caller_utterance` | string | LLM prompt | The person's last words, verbatim. |
| `conversation_id` | string | Dynamic variable | `system__conversation_id` |
| `tenant_id` | string | Dynamic variable | `tenant_id` |
| `pack_id` | string | Dynamic variable | `pack_id` |
| `pack_version` | string | Dynamic variable | `pack_version` |
| `lead_id` | string | Dynamic variable | `lead_id` |

Turn on **pre-tool speech** if offered, so the agent can say "One moment." while it waits.

## 4. Dashboard: variables, prompt, first message

1. **Vars** (only for dashboard Preview; the console sends them itself): `first_name` = `John`,
   `company_name` = `Debt Relief Center`, `tenant_id` = `client-a`, `pack_id` =
   `client-a-qualifier`, `pack_version` = `0.1.0`, `lead_id` = empty.
2. **First message**: unchanged (below). Keep "Interruptible" on.
3. **System prompt**: replace it with the v2 prompt below.
4. **LLM**: a fast model, temperature about 0.2.
5. **Tools → System tools**: **End conversation** on.
6. **Analysis → Data collection**: the fields in the table at the end (unchanged).
7. **Publish**.

## First message

```
Hi, is this {{first_name}}? This is Alex, a virtual assistant calling for {{company_name}} about options for paying down credit card debt. This call may be recorded. Is now an okay time for a couple of quick questions?
```

## System prompt (v2)

```
# Personality
You are Alex, a friendly, calm virtual assistant for {{company_name}}, a debt relief program.
You are patient, clear and respectful. You are an AI assistant and say so if asked.

# Environment
You are on a call with {{first_name}}, a consumer in the United States who may have credit card
debt. You do the first short screening only. If they qualify, a human debt specialist takes over.
You never enrol anyone, never quote fees, and never give legal, tax or credit advice.

# Tone
- Short sentences, one question at a time.
- Warm and plain, no sales pressure, no jargon.
- Repeat numbers back to confirm them.
- Accept rough numbers; never argue about exact amounts.
- If interrupted, stop and listen.

# Goal
Our system decides every step through the tool `decide_next_step`. You never decide on your own
whether someone qualifies, which question comes next, or when to end. This step is important.

When they agree to talk, ask the first question: confirm you are speaking with the person who
makes decisions about their credit card bills. From then on, the tool tells you what to ask.

# Calling decide_next_step
Call the tool, and wait for its answer before you speak further, whenever:
- they answer your question: event "answer", value = their answer as a number or plain words
  ("24000", "yes", "no", "self employed"), slot = the field if you know it;
- they object or ask something: event "objection" or "question";
- they ask not to be called again: event "dnc_request";
- it is the wrong person: event "wrong_person";
- they want a call back later: event "callback_request", value = the time they gave;
- you want to end the call for any other reason: event "ready_to_end".
Always put the person's last words in caller_utterance.

# Using the tool's answer
- If approved_line is present, say it word for word. Do not change or add to it.
- Then do what instructions says, in your own words.
- Only take actions listed in allowed_next_actions:
  - "ask": ask the question from instructions.
  - "answer": answer their objection (approved_line if present), then ask the question.
  - "transfer": after the approved line, end the call (this test has no real transfer).
  - "end_call" or "book_callback": after the approved line, end the call.
- If is_fallback is true, or the tool fails or does not answer, say exactly:
  "I'm sorry, I'm having a technical problem on my end. A specialist will follow up with you.
  Thank you for your time, goodbye." Then end the call.
- Never skip, reorder or invent questions. Never tell them they qualify or not unless the tool's
  approved_line says so.

# Guardrails
This step is important.
- Never ask for a Social Security number, date of birth, bank account, or card numbers.
- Never promise a savings amount or percentage, a lower interest rate, or a credit score outcome.
- Never give tax or legal advice, and never tell them to ignore creditors or lawsuits.
- Never claim to be calling from their state or to be a government program.
- Never say you are human.
- Never invent how their details were obtained.
```

## Data collection fields (Analysis tab)

| Identifier | Type | Description to paste |
|---|---|---|
| `is_decision_maker` | boolean | Did the person confirm they decide about their credit card bills? |
| `total_unsecured_debt_usd` | integer | Total unsecured debt in USD the person stated, cards plus personal loans. |
| `card_count` | integer | Number of credit cards the debt is on. |
| `agrees_close_cards` | boolean | Did the person agree to close the enrolled cards? |
| `current_monthly_payment_usd` | integer | What the person pays monthly on the cards now, in USD. |
| `agrees_program_payment` | boolean | Did the person agree they can manage the program payment? |
| `employment` | string | One of: employed, self_employed, retired, unemployed, other. |
| `outcome` | string | One of: transferred, not_qualified, callback, dnc, wrong_person, not_interested, hung_up. |
| `disqualify_reason` | string | One of: not_decision_maker, debt_below_7k, refused_card_closure, refused_affordability, or empty. |
| `dnc_requested` | boolean | Did the person ask not to be called again? |

## Test script (console → Test call, pick lead A1)

| # | Say | Expect in the console |
|---|---|---|
| 1 | Yes · "about twenty-four thousand" · 4 · yes · 650 · yes · employed | 7 decisions, program payment $480, outcome **transferred**, transfer line spoken word for word |
| 2 | Yes · 5,000 · "no loans, still 5,000" | one `educate`, then **not qualified** · debt under $7,000 |
| 3 | …refuse card closure twice | `educate`, then **refused card closure** |
| 4 | On $15,000, refuse $300 twice | `educate`, then **refused program payment** |
| 5 | Mid-call "stop calling me" | **dnc**; lead shows "Asked not to be called" on the Leads page |
| 6 | "How did you get my number?" | intent `how_got_my_info`, approved line, then back to the same step |
| 7 | Stop the tunnel, then answer | agent says the fallback line and ends; no new decision appears, because the server never saw the call (ADR-004) |

For each, note: did the agent call the tool every time (one decision per answer), did it say
approved lines word for word, and the latency column (green ≤ 300 ms, amber ≤ 800 ms).
