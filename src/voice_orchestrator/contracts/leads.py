"""Leads, lead screening and the CRM connector interface (ADR-018, ADR-021)."""

from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from pydantic import Field

from voice_orchestrator.contracts._base import E164, Strict
from voice_orchestrator.contracts.call import CallOutcome


class LeadRecord(Strict):
    tenant_id: str = Field(min_length=1)
    external_id: str = Field(min_length=1)
    phone_e164: E164
    first_name: str
    last_name: str = ""
    state: str | None = None  # US state code
    timezone: str | None = None  # IANA
    consent: bool
    source: str | None = None  # tenant lead_policy source id: "referral", "event", ...
    attributes: dict[str, str] = Field(default_factory=dict)


class LeadStatus(StrEnum):
    READY = "ready"
    REJECTED = "rejected"
    CALLED = "called"
    DONE = "done"


class LeadCheck(Strict):
    """Screening result for one source row."""

    external_id: str | None = None
    row_number: int | None = None
    status: LeadStatus
    reason_codes: list[str] = Field(default_factory=list)


class ImportReport(Strict):
    import_id: str
    tenant_id: str
    source: str  # "upload:leads.xlsx", "google_sheets", ...
    total: int = Field(ge=0)
    ready: int = Field(ge=0)
    rejected: int = Field(ge=0)
    rejected_by_reason: dict[str, int] = Field(default_factory=dict)
    checks: list[LeadCheck] = Field(default_factory=list)  # rejected rows only
    created_at: datetime


class ConnectorCapabilities(Strict):
    pull: bool
    webhook_in: bool
    push_out: bool


class CrmConnector(Protocol):
    def capabilities(self) -> ConnectorCapabilities: ...

    def pull_leads(self, since: datetime | None) -> AsyncIterator[LeadRecord]: ...

    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> list[LeadRecord]: ...

    async def push_outcome(self, outcome: CallOutcome) -> None:
        """Idempotent per outcome.conversation_id."""
        ...
