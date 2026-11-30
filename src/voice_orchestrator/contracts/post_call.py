"""Our parsed view of the ElevenLabs post-call webhook (FR-12).

The raw payload is kept in `raw` for evidence; only the fields the ledger needs are typed, so an
ElevenLabs payload change breaks one parser, not the ledger.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from voice_orchestrator.contracts._base import Lenient, SlotValue


class TranscriptTurn(Lenient):
    role: Literal["agent", "user"]
    text: str
    time_in_call_secs: float = 0.0


class PostCallEvent(Lenient):
    conversation_id: str
    agent_id: str
    status: str
    started_at: datetime
    duration_secs: int = Field(ge=0)
    cost: float | None = None
    transcript: list[TranscriptTurn] = Field(default_factory=list)
    data_collection: dict[str, SlotValue | None] = Field(default_factory=dict)
    evaluation: dict[str, str] = Field(default_factory=dict)  # criterion -> success/failure/unknown
    dynamic_variables: dict[str, str] = Field(default_factory=dict)
    raw: dict[str, Any] = Field(default_factory=dict)
