"""Market (country) compliance profiles, kept as data in markets/<CODE>.yaml (ADR-026).

A tenant lists the markets it may call into. Only `approved` profiles may be dialled; `draft`
and `blocked` exist so the gap is visible. Profiles are reviewed by a human, like lines.yaml.
"""

from typing import Literal, Self

from pydantic import Field, model_validator

from voice_orchestrator.contracts._base import Strict

Region = Literal["apac", "emea", "amer"]


class HourWindow(Strict):
    start: int = Field(ge=0, le=23)  # local hour, inclusive
    end: int = Field(ge=1, le=24)  # local hour, exclusive

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class CallingHours(Strict):
    """In the prospect's local time. None = no calls that day."""

    weekdays: HourWindow | None
    saturday: HourWindow | None
    sunday: HourWindow | None
    public_holidays_allowed: bool = False


class MarketProfile(Strict):
    code: str = Field(pattern=r"^[A-Z]{2}(-[A-Z0-9]{1,3})?$")  # ISO 3166, "AU", "AE-DU"
    name: str
    region: Region
    status: Literal["approved", "draft", "blocked"]
    timezones: list[str] = Field(min_length=1)  # IANA; a lead's own timezone wins
    calling_hours: CallingHours
    dnc_registers: list[str] = Field(default_factory=list)  # "AU_DNCR", "UK_TPS", "UK_CTPS"
    consent_required_for_ai_calls: bool  # prior consent needed before an AI/automated call
    b2b_dnc_exempt: bool = False  # business numbers cannot be on / are exempt from the register
    ai_disclosure: str  # what the agent must say about being an AI
    recording_announcement_required: bool
    sources: list[str] = Field(default_factory=list)  # URLs the profile was built from
    notes: str = ""
