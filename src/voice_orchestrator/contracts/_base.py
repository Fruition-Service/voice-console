"""Shared base models and field types for the contracts."""

import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict

E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")


def _check_e164(value: str) -> str:
    if not E164_RE.fullmatch(value):
        raise ValueError("phone must be E.164, e.g. +14155550123")
    return value


E164 = Annotated[str, AfterValidator(_check_e164)]

SlotValue = int | bool | str


class Strict(BaseModel):
    """Models we own: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Lenient(BaseModel):
    """Models filled by a third party (ElevenLabs): unknown fields are ignored."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
