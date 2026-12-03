"""Meeting booking for qualified callers (ADR-025). Provider: Cal.com through our own tools.

FROZEN at contracts 2.0.0 (2026-12-02). Changes need a new ADR and a major version bump.

The agent never talks to the calendar directly: it calls our `available_slots` and
`book_meeting` webhook tools, so every booking passes the engine (caller must be qualified) and
lands in the CRM. Times are UTC on the wire; `spoken` is pre-rendered in the invitee's timezone.
"""

import re
from datetime import datetime
from typing import Annotated, Literal, Protocol, Self

from pydantic import AfterValidator, AwareDatetime, Field, model_validator

from voice_orchestrator.contracts._base import E164, Lenient, Strict

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _check_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not _EMAIL_RE.fullmatch(value):
        raise ValueError("not an email address")
    return value


Email = Annotated[str, AfterValidator(_check_email)]

BookingProviderName = Literal["calcom"]


class Slot(Strict):
    start: AwareDatetime
    end: AwareDatetime
    spoken: str = ""  # "Tuesday the 9th at 10 am" in the invitee's timezone

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.end <= self.start:
            raise ValueError("slot end must be after start")
        return self


class Invitee(Strict):
    name: str = Field(min_length=1)
    email: Email
    timezone: str = Field(min_length=1)  # IANA, e.g. Australia/Sydney
    phone_e164: E164 | None = None


class AvailabilityQuery(Strict):
    tenant_id: str
    salesperson_id: str
    window_start: AwareDatetime
    window_end: AwareDatetime
    invitee_timezone: str
    max_slots: int = Field(default=3, ge=1, le=10)


class BookingRequest(Strict):
    tenant_id: str
    conversation_id: str  # idempotency key: one booking per call
    lead_id: str | None = None
    salesperson_id: str
    slot_start: AwareDatetime
    invitee: Invitee
    notes: str = Field(default="", max_length=2000)  # call summary for the salesperson


class BookingResult(Strict):
    status: Literal["confirmed", "slot_taken", "failed"]
    provider: BookingProviderName
    booking_id: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    meeting_url: str | None = None
    reason: str | None = None


class BookingProvider(Protocol):
    provider: BookingProviderName

    async def available_slots(self, query: AvailabilityQuery) -> list[Slot]: ...

    async def book(self, req: BookingRequest) -> BookingResult:
        """Idempotent per req.conversation_id: a retry returns the first result."""
        ...

    async def cancel(self, booking_id: str, reason: str) -> None: ...


# ---- webhook tool bodies (sent by the ElevenLabs agent, so Lenient) -------------------------


class SlotsToolRequest(Lenient):
    conversation_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    pack_id: str = Field(min_length=1)
    lead_id: str | None = None
    preference: str = ""  # caller's words: "next Tuesday morning"


class SlotsToolResponse(Strict):
    slots: list[Slot]
    instructions: str = Field(max_length=300)


class BookToolRequest(Lenient):
    conversation_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    pack_id: str = Field(min_length=1)
    lead_id: str | None = None
    slot_start: AwareDatetime
    invitee_name: str = Field(min_length=1)
    invitee_email: Email


class BookToolResponse(Strict):
    status: Literal["confirmed", "slot_taken", "not_allowed", "failed"]
    approved_line: str | None = None
    instructions: str = Field(max_length=300)
