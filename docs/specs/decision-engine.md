# Spec: decide_next_step and the call-time rules engine

- Status: Built 2026-11-25 for testing (browser calls, ADR-020). Behaviour below is open to team
  review, like the contracts it uses (contracts-v1 §1–2, not frozen).
- Decisions: ADR-002 (EL writes, Groq steers), ADR-004 (fallback), ADR-006 (Redis state),
  ADR-017 (Client A rules)
- Code: `src/voice_orchestrator/decision/` (engine, parse, classify, store, persist, service),
  `api/tools.py`, `api/calls.py`. Migration `0004_calls_decisions`.

## Request path (≤ 800 ms, ADR-004)

```
ElevenLabs ──POST /tools/decide_next_step──▶ check X-Tool-Secret (per tenant)
   load tenant + pack (cached by file mtime) → CallState from Redis (or new at flow[0])
   → label objection (keywords, else Groq ≤ 450 ms) → engine.decide() → save CallState
   ◀── DecisionResponse
after the response: XADD to the console stream, write-through calls/decisions to Postgres,
lead effects (done / DNC)
```

Any error or the deadline → the pack's fallback line, `allowed_next_actions=[end_call]`,
`is_fallback=true`, and the call is marked `fallback_ended`. A malformed body also gets the
fallback (200), so the agent ends politely. Only a wrong tool secret returns 401.

## Engine rules

| Event | Behaviour |
|---|---|
| `answer` | Only the current step's slot is accepted (server state is the truth). A different `slot` → re-ask, `intent=out_of_order`. Unparseable value → re-ask, `intent=unclear`. |
| answer passes rule | Next step; its `ask` (with `{{program_payment_usd}}` etc. filled) goes in `instructions`. Last step → `qualified`, transfer line, `[transfer]`. |
| answer fails rule | Educate up to `educate_attempts` (stay on the step, `intent=educate`; `approved_line` from `lines.objections[<step id>]` if the pack has one). Then `not_qualified` with the reason code's close line, `[end_call]`. |
| `objection` / `question` | Category recorded. Approved line from `lines.objections` if present, else "answer briefly, no promises". Stay on the step, `[answer, ask]`. |
| category `call_me_later` / `callback_request` | `callback`, close line `callback`, `[book_callback, end_call]`; a callback time in `value` is kept. |
| `not_interested` | Approved line once if the pack has one; otherwise (or the second time) `not_interested` and end. |
| `dnc_request`, or "stop calling" words in **any** event | `dnc`, DNC line, `[end_call]`; the lead's phone goes on the tenant DNC list and the lead gets `dnc_requested`. Overrides an ended call. |
| `wrong_person` | `wrong_person` line, end. |
| `ready_to_end` | `not_interested`, end. |
| anything after an outcome | Repeat the ending; nothing changes (`intent=already_ended`). |

Parsing is forgiving: "about twenty-four thousand", "$24k", "24,000" → 24000; "yeah, that's
me" → yes; "self employed" → `self_employed`; other employment answers → `other`.

## Objection labels

Keywords first (whole-word match, `decision/classify.py`), so common objections never wait on a
model. Groq (`GROQ_MODEL`, JSON mode, temperature 0) only when no keyword matches and a key is
set; failure or timeout → `other`. Groq never writes what the caller hears (ADR-002).

## Storage

- Redis `call:{tenant}:{conversation}` (CallState, 24 h) and `decisions:{tenant}:{conversation}`
  (stream, 24 h, ≤ 500 entries). The tenant in the key keeps console reads tenant-scoped.
- Postgres `calls` (one row per conversation, upserted) and `decisions` (request, response,
  latency, fallback flag), both with tenant RLS. These feed UI-3 (Calls, Overview).

## Gaps to settle (team review)

1. **Educate wording per rule** has no place in the pack schema; the engine uses a generic
   "explain once why it matters" plus `lines.objections[<step id>]` when present. A
   `Rule.educate_line` (contract change) would make it exact.
2. **Answer corrections** ("actually it's 9,000") for an earlier step are not accepted; the
   caller can only change the current step.
3. **Not decision maker** ends at once (`educate_attempts: 0`); the spec's "is the decision maker
   available?" branch relies on the agent sending `callback_request`.
4. **Pack version mismatch** between the agent and the server is logged, not rejected.
5. **Transfer** in browser tests ends the conversation; a real transfer needs telephony (ADR-020).
