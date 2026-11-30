# Contracts v1 — approved for testing, NOT FROZEN

Approved for testing on 2026-11-25. Still under team review; expect changes. They get frozen only
after the team signs off.

Typed Pydantic contracts every other module builds on (PRD FR-1). Spec and reasoning:
`docs/specs/contracts-v1.md`.

| Module | Contents |
|---|---|
| `decision.py` | `DecisionRequest`, `DecisionResponse`, `DecisionEvent`, `NextAction` |
| `call.py` | `CallState`, `CallOutcome`, `Outcome` |
| `leads.py` | `LeadRecord`, `LeadStatus`, `LeadCheck`, `ImportReport`, `CrmConnector` |
| `post_call.py` | `PostCallEvent`, `TranscriptTurn` |
| `pack.py` | `Pack` (pack.yaml + lines.yaml), `RuleSet` (rules.yaml) |
| `knowledge.py` | `KnowledgeDocument`, `KnowledgeHit`, `KnowledgeSource`, `KnowledgeStore` |
| `telephony_draft.py` | **Draft, not frozen**: `TelephonyConnector`, `DialerConnector` |

Rules:
- Every change needs human approval, a bump of `CONTRACTS_VERSION`, and a note in the spec.
- This path is protected by a Claude Code hook: edits prompt for approval.
- Models we own forbid unknown fields; models filled by ElevenLabs ignore them.
