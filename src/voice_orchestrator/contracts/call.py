"""Per-call state (Redis, write-through to Postgres) and call outcomes (FR-5, ADR-018)."""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from voice_orchestrator.contracts._base import SlotValue, Strict


class Outcome(StrEnum):
    TRANSFERRED = "transferred"
    MEETING_BOOKED = "meeting_booked"
    FOLLOW_UP = "follow_up"  # qualified, no live transfer or booking; the CRM item drives it
    NOT_QUALIFIED = "not_qualified"
    CALLBACK = "callback"
    DNC = "dnc"
    WRONG_PERSON = "wrong_person"
    NOT_INTERESTED = "not_interested"
    HUNG_UP = "hung_up"
    FALLBACK_ENDED = "fallback_ended"
    NO_ANSWER = "no_answer"  # telephony only
    VOICEMAIL = "voicemail"  # telephony only


class CallState(Strict):
    conversation_id: str
    tenant_id: str
    lead_id: str | None = None
    pack_id: str
    pack_version: str
    state: str
    slots: dict[str, SlotValue] = Field(default_factory=dict)
    objections: list[str] = Field(default_factory=list)
    educate_attempts: dict[str, int] = Field(default_factory=dict)
    qualified: bool | None = None
    disqualify_reason: str | None = None
    handoff_path: str | None = None  # current entry of pack.on_qualified once qualified
    lead_source: str | None = None  # from the lead record; picks lines.lead_sources
    outcome: Outcome | None = None
    started_at: datetime
    updated_at: datetime


class CallOutcome(Strict):
    """What gets pushed back to the client's CRM. Idempotent per conversation_id."""

    tenant_id: str
    external_id: str | None = None
    conversation_id: str
    outcome: Outcome
    qualified: bool | None = None
    disqualify_reason: str | None = None
    fields: dict[str, SlotValue | None] = Field(default_factory=dict)
    closer_summary: str | None = None
    callback_at: datetime | None = None
    ended_at: datetime
