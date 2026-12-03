# Spec: Contracts v1 (plan for approval)

- Status: Approved for testing 2026-11-25. **Superseded in part by contracts 2.0.0** (docs/specs/tenancy-v2.md, 2026-12-02): knowledge and booking are frozen at 2.0.0.
  **Not frozen**: under team review, expect iteration.
- Requirement IDs: FR-1.1, FR-1.2, FR-4, FR-5, FR-9, FR-12
- Decisions used: ADR-002/004/005 (decision tool), ADR-017 (Client A), ADR-018 (connectors),
  ADR-020 (no telephony yet)

These are Pydantic models in `src/voice_orchestrator/contracts/` (protected). They are **not frozen**
yet: the team is reviewing them. Changes need human approval and a version bump; they are frozen
only after team sign-off.

## Freeze scope

| Contract | v1 status (freeze after team review) | Why |
|---|---|---|
| `DecisionRequest`, `DecisionResponse` | **Freeze** | Every call path uses them |
| `CallState` | **Freeze** | Redis + Postgres call state |
| `LeadRecord`, `CallOutcome`, `CrmConnector` | **Freeze** | CSV connector is next |
| `PostCallEvent` (our parsed view of the EL webhook) | **Freeze** | Ledger is built on it |
| `Pack` (pack.yaml schema) | **Freeze** | Compiler and rules engine read it |
| `RuleSet` (rules.yaml schema) | **Freeze** | Rules engine |
| `LeadStatus`, `LeadCheck`, `ImportReport` | **Freeze** | Lead pre-qualification (ADR-021) |
| `KnowledgeSource` + document/chunk/hit models | **Freeze** | Knowledge via webhook (ADR-022) |
| `TelephonyConnector`, `DialerConnector` | **Draft only** | No telephony yet (ADR-020) |

## 1. Decision tool

ElevenLabs calls `POST /tools/decide_next_step` as a webhook tool. Auth: a per-tenant secret in
a request header, set as a secret on the ElevenLabs tool.

Who fills what:
- **ElevenLabs' LLM** fills `event`, `slot`, `value`, `caller_utterance` as tool parameters
  (it already heard the caller; no extra model call).
- **ElevenLabs dynamic variables** fill `conversation_id` (`system__conversation_id`),
  `tenant_id`, `pack_id`, `pack_version`, `lead_id` (from the initiation webhook, or Vars in
  browser tests).
- **Our code** decides. Rules judge slot values. Groq is called only when `event` is
  `objection` or `question`, to label the category.

```python
class DecisionEvent(StrEnum):
    ANSWER = "answer"              # caller answered the current question
    OBJECTION = "objection"        # pushback / concern
    QUESTION = "question"          # caller asked something
    DNC_REQUEST = "dnc_request"    # stop calling me
    WRONG_PERSON = "wrong_person"
    CALLBACK_REQUEST = "callback_request"
    READY_TO_END = "ready_to_end"  # agent wants to end for another reason

class DecisionRequest(BaseModel):
    conversation_id: str
    tenant_id: str
    pack_id: str
    pack_version: str
    lead_id: str | None            # None in browser tests without a lead
    event: DecisionEvent
    slot: str | None               # e.g. "total_unsecured_debt_usd" (event=answer)
    value: str | None              # raw as heard, e.g. "about 24 thousand"; parsed in code
    caller_utterance: str          # last caller turn, max 500 chars

class NextAction(StrEnum):
    ASK = "ask"                    # ask the question in `instructions`
    ANSWER = "answer"              # answer the objection/question, then continue
    TRANSFER = "transfer"
    BOOK_CALLBACK = "book_callback"
    END_CALL = "end_call"

class DecisionResponse(BaseModel):
    decision_id: str               # ledger key
    state: str                     # a state id from the pack flow
    intent: str                    # objection category or "answer"/"dnc"/...
    instructions: str              # <= 300 chars, what to do next
    approved_line: str | None      # speak verbatim if present
    allowed_next_actions: list[NextAction]
    is_fallback: bool = False      # true when the deadline/error path answered
```

Rules:
- **Server state is the truth.** The request carries no `current_state`; we read it from
  `CallState`. The agent cannot skip a step by claiming it.
- 800 ms deadline. On timeout or error: `is_fallback=True`, the pack's fallback line,
  `allowed_next_actions=[end_call]` (ADR-004).
- Every request and response is logged with its latency.

## 2. Call state (Redis, write-through to Postgres)

```python
class CallState(BaseModel):
    conversation_id: str
    tenant_id: str
    lead_id: str | None
    pack_id: str
    pack_version: str
    state: str                       # current flow state
    slots: dict[str, int | bool | str]   # parsed answers
    objections: list[str]            # categories in order
    educate_attempts: dict[str, int] # per rule, capped by RuleSet
    qualified: bool | None
    disqualify_reason: str | None
    outcome: str | None
    started_at: datetime
    updated_at: datetime
```

## 3. Leads and outcomes (ADR-018)

```python
class LeadRecord(BaseModel):
    tenant_id: str
    external_id: str                 # client's row/item ID; unique per tenant
    phone_e164: str                  # validated E.164
    first_name: str
    last_name: str
    state: str | None                # US state code
    timezone: str | None             # IANA; derived if missing
    consent: bool
    attributes: dict[str, str]       # client-specific columns

class Outcome(StrEnum):
    TRANSFERRED = "transferred"; NOT_QUALIFIED = "not_qualified"; CALLBACK = "callback"
    DNC = "dnc"; WRONG_PERSON = "wrong_person"; NOT_INTERESTED = "not_interested"
    HUNG_UP = "hung_up"; FALLBACK_ENDED = "fallback_ended"
    NO_ANSWER = "no_answer"; VOICEMAIL = "voicemail"   # telephony only

class CallOutcome(BaseModel):
    tenant_id: str
    external_id: str | None
    conversation_id: str
    outcome: Outcome
    qualified: bool | None
    disqualify_reason: str | None
    fields: dict[str, int | bool | str | None]   # the answers + program_payment_usd
    closer_summary: str | None
    callback_at: datetime | None
    ended_at: datetime

class ConnectorCapabilities(BaseModel):
    pull: bool; webhook_in: bool; push_out: bool

class CrmConnector(Protocol):
    def capabilities(self) -> ConnectorCapabilities: ...
    def pull_leads(self, since: datetime | None) -> AsyncIterator[LeadRecord]: ...
    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> list[LeadRecord]: ...
    async def push_outcome(self, outcome: CallOutcome) -> None: ...   # idempotent per conversation_id
```

## 4. Post-call event (our view of the ElevenLabs post-call webhook)

The raw payload is stored as-is (JSONB) for evidence. We parse only what the ledger needs, so an
ElevenLabs payload change breaks one parser, not the ledger.

```python
class TranscriptTurn(BaseModel):
    role: Literal["agent", "user"]; text: str; time_in_call_secs: float

class PostCallEvent(BaseModel):
    conversation_id: str
    agent_id: str
    status: str
    started_at: datetime
    duration_secs: int
    cost: float | None
    transcript: list[TranscriptTurn]
    data_collection: dict[str, int | bool | str | None]
    evaluation: dict[str, str]          # criterion -> success/failure/unknown
    dynamic_variables: dict[str, str]   # tenant_id, lead_id, pack_version...
    raw: dict[str, Any]
```

## 5. Pack (`pack.yaml`) and rules (`rules.yaml`)

```python
class PackMeta(BaseModel):
    id: str; tenant_id: str; version: str; industry: str; language: str = "en"

class Persona(BaseModel):
    agent_name: str; voice_id: str; llm_model: str; temperature: float = 0.2
    prompt_sections: dict[str, str]     # personality, environment, tone, guardrails

class FlowState(BaseModel):
    id: str                             # e.g. "total_debt"
    ask: str                            # instruction for the agent
    slot: str | None                    # slot filled here
    slot_type: Literal["int_usd", "int", "bool", "enum", "text"] | None
    enum_values: list[str] = []
    next: str | None                    # next state id; None = transfer

class Lines(BaseModel):                 # all spoken verbatim (Say Literal)
    first_message: str; disclosure: str | None; transfer: str; fallback: str
    dnc: str; wrong_person: str; filler: str
    close: dict[str, str]               # reason code -> closing line
    objections: dict[str, str]          # category -> approved answer

class DataField(BaseModel):
    id: str; type: Literal["boolean", "integer", "string"]; description: str

class Pack(BaseModel):
    meta: PackMeta; persona: Persona
    flow: list[FlowState]; lines: Lines
    knowledge: KnowledgeConfig | None   # namespace, threshold (later)
    connectors: dict[str, str]          # crm: csv, telephony: none
    data_collection: list[DataField]
    eval_criteria: dict[str, str]
```

```python
class Rule(BaseModel):
    id: str
    slot: str
    op: Literal["gte", "lte", "eq", "is_true", "in"]
    value: int | bool | str | list[str] | None
    reason_code: str                    # e.g. "debt_below_7k"
    educate_attempts: int = 0           # explain once before failing

class Computed(BaseModel):             # typed formulas, no free-form expressions
    id: str                             # "program_payment_usd"
    kind: Literal["percent_with_floor"]
    of_slot: str; percent: float; floor: int

class RuleSet(BaseModel):
    rules: list[Rule]               # judged during the call
    lead_rules: list[Rule] = []     # judged at import (ADR-021); missing field = pass
    computed: list[Computed]
```

Client A `rules.yaml` would then be: `is_decision_maker is_true`, `total_unsecured_debt_usd gte
7000`, `agrees_close_cards is_true (educate 1)`, `agrees_program_payment is_true (educate 1)`, and
`program_payment_usd = percent_with_floor(total_unsecured_debt_usd, 2, 250)`.

## 6. Lead screening (ADR-021)

```python
class LeadStatus(StrEnum):
    READY = "ready"; REJECTED = "rejected"; CALLED = "called"; DONE = "done"

class LeadCheck(BaseModel):          # result of screening one lead
    external_id: str | None
    row_number: int | None           # source row, for the report
    status: LeadStatus               # ready or rejected
    reason_codes: list[str]          # invalid_phone, no_consent, on_dnc, duplicate,
                                     # missing_field:<name>, or a lead_rule reason_code

class ImportReport(BaseModel):
    import_id: str
    tenant_id: str
    source: str                      # "upload:leads.xlsx", "google_sheets", ...
    total: int; ready: int; rejected: int
    rejected_by_reason: dict[str, int]
    checks: list[LeadCheck]          # rejected rows only, to keep it small
    created_at: datetime
```

## 7. Knowledge (ADR-022)

```python
class KnowledgeKind(StrEnum):
    APPROVED_ANSWER = "approved_answer"   # looked up by category, spoken verbatim
    REFERENCE = "reference"               # vector search, used as context

class KnowledgeDocument(BaseModel):
    tenant_id: str; pack_id: str
    source: Literal["pack_folder", "upload", "url"]
    uri: str                              # path, filename or URL
    kind: KnowledgeKind
    category: str | None                  # for approved answers
    title: str; text: str
    content_hash: str

class KnowledgeHit(BaseModel):
    chunk_id: str; document_uri: str; text: str; score: float

class KnowledgeSource(Protocol):          # one per source type
    source: str
    def fetch(self, tenant_id: str, pack_id: str) -> AsyncIterator[KnowledgeDocument]: ...

class KnowledgeStore(Protocol):           # our pgvector store
    async def ingest(self, docs: Sequence[KnowledgeDocument]) -> int: ...   # idempotent by hash
    async def approved_answer(self, tenant_id: str, pack_id: str, category: str) -> str | None: ...
    async def search(self, tenant_id: str, pack_id: str, query: str, k: int = 3,
                     min_score: float = 0.5) -> list[KnowledgeHit]: ...
```

## 8. Draft only (not frozen)

`TelephonyConnector` (place_call, resolve_context, handoff, capabilities) and `DialerConnector`
(free_agents, create_lead, disposition). Shapes from PRD FR-8/FR-11; frozen when telephony work
starts.

## Tests that come with the freeze

- Round-trip: each model validates its fixture and rejects bad input (bad E.164, unknown event,
  `instructions` > 300 chars, unknown rule op).
- `packs/client-a/qualifier/pack.yaml` + `rules.yaml` validate against `Pack` / `RuleSet`.
- A fake ElevenLabs post-call payload parses into `PostCallEvent`.
- `CrmConnector` contract suite skeleton in `tests/contract/` with a fake connector.
