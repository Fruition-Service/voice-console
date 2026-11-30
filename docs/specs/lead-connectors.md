# Spec: Lead / CRM connectors

- Status: Draft, 2026-11-24
- Decision: ADR-018
- Requirement IDs: FR-1.1 (`CrmConnector`), FR-7.1, FR-12.3

## Goal

Get leads in from wherever a client keeps them and write call outcomes back there, with one
interface. CSV first; Google Sheets and monday.com next; any other CRM later as one new connector.

## Interface (proposal; final shape is frozen with the contracts)

```python
class LeadRecord(BaseModel):
    external_id: str              # the client's row/item ID
    phone_e164: str
    first_name: str
    last_name: str
    timezone: str | None          # else derived from phone/state
    state: str | None
    consent: bool
    attributes: dict[str, str]    # client-specific columns, e.g. listed_debt

class CallOutcome(BaseModel):
    external_id: str
    call_id: str
    outcome: str                  # transferred / not_qualified / callback / dnc / ...
    qualified: bool | None
    disqualify_reason: str | None
    fields: dict[str, object]     # the five answers, program payment, closer summary
    ended_at: datetime

class CrmConnector(Protocol):
    def capabilities(self) -> ConnectorCapabilities: ...   # pull? webhook-in? push-out?
    async def pull_leads(self, since: datetime | None) -> AsyncIterator[LeadRecord]: ...
    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> list[LeadRecord]: ...
    async def push_outcome(self, outcome: CallOutcome) -> None: ...   # idempotent
```

Field mapping lives in `tenant.yaml`:

```yaml
connectors:
  crm:
    type: csv                      # csv | google_sheets | monday | ...
    mapping:
      external_id: "Lead ID"
      phone_e164: "Phone"
      first_name: "First Name"
      last_name: "Last Name"
      state: "State"
      consent: "Consent"
      attributes: { listed_debt: "Debt" }
    outcome_columns:               # where results are written back
      outcome: "Call Result"
      disqualify_reason: "Reason"
      closer_summary: "Notes"
```

## Implementations

| Connector | In | Out | Notes |
|---|---|---|---|
| **CSV** (pilot) | `make leads-import FILE=… TENANT=…` | `make outcomes-export TENANT=…` | Validates E.164, dedupes by phone, rejects rows without consent |
| Google Sheets | poll a sheet (service account) | update the row's outcome columns | Client shares the sheet with our service account |
| monday.com | board webhook (item created) + poll fallback | update item columns via GraphQL API | Client gives an API token + board ID |
| VICIdial | lead lists API | dispositions | Also the dialer (separate ADR) |

## Rules

- Our `leads` table is the source of truth; the CRM is a mirror. Every lead row carries `tenant_id`.
- Imports are idempotent on (`tenant_id`, `external_id`).
- `push_outcome` is retried with backoff and is idempotent per `call_id`.
- Connector secrets are referenced by name in `tenant.yaml` and resolved from the secret store
  (`.env` locally).
- Every connector passes the shared contract test suite in `tests/contract/`.

## Acceptance tests

1. CSV import maps columns per `tenant.yaml`, rejects bad phone numbers and rows without consent,
   and is idempotent on re-import.
2. CSV export writes one row per call with the outcome columns.
3. The contract suite runs against the CSV connector and a fake connector.
