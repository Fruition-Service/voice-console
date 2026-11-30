# Spec: Client A (True Voice Hub) qualifier pack

- Status: Draft, 2026-11-24
- Decisions: ADR-017 (scope), ADR-018 (lead connectors), ADR-002/003/004
- Source material: `docs/truevoicehub/` (Script TM, Rebuttals TM). Not copied verbatim; see "Content rules".
- Requirement IDs: FR-2, FR-3, FR-4, FR-9, FR-10, FR-12

## Goal

An ElevenLabs agent that replaces the human stage-1 qualifier: it asks five questions, handles
objections with approved answers, transfers qualified callers to a human closer with a summary,
and ends politely otherwise. Every call lands in the ledger with the answers and a reason code.

## Out of scope

Stage 2 (credit pull, SSN, DOB, bank details, e-sign) and stage 3 (QC) stay human. VICIdial,
Google Sheets and monday.com connectors come later (ADR-018). Final compliance wording.

## Pack layout

```
packs/client-a/qualifier/
  pack.yaml        meta, persona, flow, voice, knowledge, connectors, pacing, analytics
  lines.yaml       opening, disclosure, transfer, close, fallback, handoff, DNC (placeholders)
  rules.yaml       thresholds below (human-owned)
  knowledge/       approved objection answers (cleaned from Rebuttals TM)
  tests/           ElevenLabs simulation scenarios
tenants/client-a/tenant.yaml
```

## Flow and decision points

```
open (first_message + disclosure, Say Literal)
  → decision_maker
      no  → ask who is; DM available? → continue with DM
                          not available → book callback → close(callback)
  → total_debt (credit cards first)
      < $7,000 → ask about personal / unsecured loans → still < $7,000 → close(debt_below_7k)
  → card_count + card_closure
      refuses → educate once → still refuses → close(refused_card_closure)
  → affordability (current monthly payment)
      < 2% of debt → educate once → agrees to program payment? no → close(refused_affordability)
  → employment (all answers qualify; recorded)
  → transfer (Say Literal transfer line) → human closer
```

The agent calls `decide_next_step` after each qualifying answer, on any objection or question,
and before transfer or end. The tool returns the next `state`, an `intent`, short
`instructions`, an optional `approved_line`, and `allowed_next_actions`.

At any point: do-not-call request → DNC line → end, and mark the lead DNC (no further pitch).
Wrong person → apologise → end. Tool failure → fallback line → end (ADR-004).

## Rules (code, `rules.yaml`)

| Rule | Value | Disqualify reason code |
|---|---|---|
| Decision maker required | yes | `not_decision_maker` |
| Minimum unsecured debt (cards + personal loans) | 7,000 USD | `debt_below_7k` |
| Must agree to close enrolled cards | yes | `refused_card_closure` |
| Minimum affordability | 2% of total debt monthly | `refused_affordability` |
| Program payment | max(250, 2% of total debt) USD | — |
| Employment | any answer qualifies; recorded | — |
| Max "educate" attempts per objection | 1 | — |

Groq's only job: classify the caller's utterance into an intent/objection category (below) when
the agent asks. Thresholds are never judged by an LLM.

## Objection categories (from Rebuttals TM)

`who_are_you` · `why_calling` · `how_got_my_info` · `is_this_a_scam` · `cost_fees` ·
`how_it_works` · `credit_score` · `card_closure` · `cant_afford` · `already_enrolled` ·
`talk_to_bank_instead` · `is_this_a_loan` · `not_interested` · `call_me_later` ·
`send_in_writing` · `do_not_call` · `wrong_person` · `dont_want_transfer` · `other`

Each maps to one approved answer in `knowledge/` or `lines.yaml`.

## Content rules

The source scripts contain claims that must not be spoken (ADR-017; see the analysis of
2026-11-24). These go into the scanner's **forbidden claims** list from day one, even in test:

- Inventing how the lead was obtained ("you filled a form at Walmart / social media").
- Claiming to call from the caller's state, or claiming licences or "20+ years" without proof.
- Continuing to pitch after a do-not-call request.
- Specific savings promises (e.g. "40–60% reduction", "0% interest") until the client confirms
  one substantiated figure.
- Tax advice, advice to avoid creditors' calls, legal reassurance about lawsuits.
- Asking for SSN, date of birth, bank or card numbers.

## Data collection (ElevenLabs data collection + our call state)

| Field | Type |
|---|---|
| `is_decision_maker` | bool; `callback_at` if not available |
| `total_unsecured_debt_usd` | int (rough number accepted) |
| `has_personal_loans` | bool |
| `card_count` | int |
| `agrees_close_cards` | bool |
| `current_monthly_payment_usd` | int |
| `agrees_program_payment` | bool |
| `employment` | `employed` / `self_employed` / `retired` / `unemployed` / `other` |
| `objections` | list of categories |
| `dnc_requested` | bool |

## Ledger row (one per call)

Call: call ID, ElevenLabs conversation ID, lead ID, tenant, pack version, start, end, duration, cost.
Answers: the fields above. Result: `qualified`, `disqualify_reason`, `program_payment_usd`,
`outcome` (`transferred` / `not_qualified` / `callback` / `dnc` / `no_answer` / `voicemail` /
`hung_up` / `fallback_ended`). Handoff: `transferred`, `transfer_target`, `closer_summary`.
Evidence: transcript, recording link, eval results, decisions with latency, scanner result.

**Closer summary** example: "John Smith, NJ. Decision maker. ~$24,000 across 4 cards, pays ~$650/mo,
agrees to close cards, program payment $480/mo agreed. Employed. Raised: credit score."

## Demo setup

- Telephony: none yet (ADR-020). Test in the ElevenLabs dashboard Preview; manual agent in
  `docs/setup/test-agent.md`. Transfer is recorded as an outcome and the conversation ends.
- Later: Amazon Connect or a SIP number; calls only to numbers in `ALLOWED_TEST_NUMBERS`.
- Leads: CSV import (see `lead-connectors.md`); outcomes exported to CSV.

## Acceptance tests

1. Rules: each disqualify path returns the right reason code; program payment for 7,000 → 250,
   15,000 → 300, 24,000 → 480, 100,000 → 2,000.
2. `decide_next_step` never advances past a failed rule; returns the fallback within 800 ms on error.
3. A DNC request at any state ends the call and marks the lead DNC.
4. Compiler: the pack compiles to an agent with the first message, Say Literal transfer/close,
   the webhook tool, data collection fields and low temperature (golden test).
5. Scanner flags each forbidden-claim example above in a planted transcript.
6. A browser test conversation: qualified path ends with `outcome=transferred` and a closer
   summary in the ledger. (Real transfer to a phone once telephony exists, ADR-020.)

## Open (ask the client)

- Exact program payment: 2% exact, or the 5k-step table in Script TM (gap between 12k and 15k)?
- One seller identity the agent uses (the scripts use five names).
- Calling hours and which US states are in scope.
- Callback handling: who calls back, and is it the AI?
