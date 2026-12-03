"""The decide_next_step webhook tool: request from ElevenLabs, response to it (FR-4)."""

from enum import StrEnum

from pydantic import Field, field_validator

from voice_orchestrator.contracts._base import Lenient, Strict

MAX_UTTERANCE_CHARS = 500
MAX_INSTRUCTIONS_CHARS = 300


class DecisionEvent(StrEnum):
    ANSWER = "answer"
    OBJECTION = "objection"
    QUESTION = "question"
    DNC_REQUEST = "dnc_request"
    WRONG_PERSON = "wrong_person"
    CALLBACK_REQUEST = "callback_request"
    READY_TO_END = "ready_to_end"
    HANDOFF = "handoff"  # value: transferred | meeting_booked | failed | declined


HANDOFF_RESULTS = ("transferred", "meeting_booked", "failed", "declined")
MAX_CONTEXT_CHARS = 600


class DecisionRequest(Lenient):
    """Sent by the ElevenLabs agent. There is no current_state field on purpose: server state
    (CallState) is the truth, so the agent cannot skip a step by claiming it."""

    conversation_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    pack_id: str = Field(min_length=1)
    pack_version: str = Field(min_length=1)
    lead_id: str | None = None
    event: DecisionEvent
    slot: str | None = None
    value: str | None = None
    caller_utterance: str = ""

    @field_validator("caller_utterance")
    @classmethod
    def _truncate(cls, v: str) -> str:
        # Truncate rather than reject: a long utterance must never fail the call.
        return v[:MAX_UTTERANCE_CHARS]

    @field_validator("lead_id", "slot", "value", mode="before")
    @classmethod
    def _blank_is_none(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v


class NextAction(StrEnum):
    ASK = "ask"
    ANSWER = "answer"
    TRANSFER = "transfer"
    BOOK_MEETING = "book_meeting"
    CREATE_FOLLOWUP = "create_followup"
    BOOK_CALLBACK = "book_callback"
    END_CALL = "end_call"


class DecisionResponse(Strict):
    decision_id: str
    state: str
    intent: str
    instructions: str = Field(max_length=MAX_INSTRUCTIONS_CHARS)
    approved_line: str | None = None
    # Retrieved reference passage (ADR-022): background for the agent, never read out verbatim.
    context: str | None = Field(default=None, max_length=MAX_CONTEXT_CHARS)
    allowed_next_actions: list[NextAction] = Field(min_length=1)
    is_fallback: bool = False
