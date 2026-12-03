"""Pack schema v2 (pack.yaml + lines.yaml) and rule schema (rules.yaml). Packs are declarative.

v2 (2026-12-02, docs/specs/tenancy-v2.md): objection categories, the classifier context, the
handoff role and the qualified handoff paths moved from engine code into the pack.
"""

import re
from typing import Literal, Self

from pydantic import Field, model_validator

from voice_orchestrator.contracts._base import Strict

SlotType = Literal["int_usd", "int", "bool", "enum", "text"]
HandoffPath = Literal["transfer", "book_meeting", "follow_up"]

# Always classified first by core code; a pack cannot remove or redefine them.
CORE_CATEGORIES: tuple[str, ...] = ("do_not_call", "wrong_person")
_CATEGORY_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


class PackMeta(Strict):
    id: str
    tenant_id: str
    version: str
    industry: str
    language: str = "en"
    schema_version: Literal[2]


class Persona(Strict):
    agent_name: str
    voice_id: str
    llm_model: str
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    handoff_role: str = "a colleague"  # "the specialist", "Nikhil"; used in engine instructions
    prompt_sections: dict[str, str] = Field(default_factory=dict)


class Category(Strict):
    """An objection/question label. Phrases are whole-word keyword matches, checked in order."""

    id: str
    phrases: list[str] = Field(default_factory=list)
    description: str | None = None  # shown to Groq next to the id

    @model_validator(mode="after")
    def _valid_id(self) -> Self:
        if not _CATEGORY_ID.fullmatch(self.id):
            raise ValueError(f"category id {self.id!r} must be snake_case, 2-40 chars")
        if self.id in CORE_CATEGORIES or self.id == "other":
            raise ValueError(f"category {self.id!r} is built in; do not declare it")
        return self


class Classifier(Strict):
    context: str = Field(min_length=10, max_length=200)  # "a B2B sales call for a consultancy"
    categories: list[Category] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [c.id for c in self.categories]
        if len(ids) != len(set(ids)):
            raise ValueError("classifier category ids must be unique")
        return self

    @property
    def labels(self) -> tuple[str, ...]:
        return (*CORE_CATEGORIES, *(c.id for c in self.categories), "other")


class FlowState(Strict):
    id: str
    ask: str
    slot: str | None = None
    slot_type: SlotType | None = None
    enum_values: list[str] = Field(default_factory=list)
    next: str | None = None  # None = transfer

    @model_validator(mode="after")
    def _slot_consistency(self) -> Self:
        if (self.slot is None) != (self.slot_type is None):
            raise ValueError("slot and slot_type must be set together")
        if self.slot_type == "enum" and not self.enum_values:
            raise ValueError("enum slot needs enum_values")
        return self


class Lines(Strict):
    """Spoken verbatim (Say Literal). Human-owned (protected path)."""

    first_message: str
    disclosure: str | None = None
    transfer: str
    book_meeting: str | None = None  # offered when the handoff path is book_meeting
    fallback: str
    dnc: str
    wrong_person: str
    filler: str
    close: dict[str, str]  # reason code / outcome -> closing line
    objections: dict[str, str] = Field(default_factory=dict)  # category -> approved answer
    lead_sources: dict[str, str] = Field(default_factory=dict)  # lead source -> "how got my info"


class DataField(Strict):
    id: str
    type: Literal["boolean", "integer", "string"]
    description: str


class KnowledgeConfig(Strict):
    """Frozen 2.0.0. Reference-document retrieval inside decide_next_step (ADR-022, ADR-024)."""

    min_score: float = Field(default=0.5, ge=0.0, le=1.0)
    top_k: int = Field(default=3, ge=1, le=10)
    retrieval_budget_ms: int = Field(default=250, ge=50, le=500)


HANDOFF_STATE = "handoff"  # CallState.state while a qualified caller is offered the next path


def _transfer_only() -> list[HandoffPath]:
    return ["transfer"]


class Pack(Strict):
    meta: PackMeta
    persona: Persona
    classifier: Classifier
    flow: list[FlowState] = Field(min_length=1)
    on_qualified: list[HandoffPath] = Field(default_factory=_transfer_only, min_length=1)
    lines: Lines
    knowledge: KnowledgeConfig | None = None
    connectors: dict[str, str] = Field(default_factory=dict)  # crm: csv, telephony: none
    data_collection: list[DataField] = Field(default_factory=list)
    eval_criteria: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _flow_links(self) -> Self:
        ids = [s.id for s in self.flow]
        if len(ids) != len(set(ids)):
            raise ValueError("flow state ids must be unique")
        if HANDOFF_STATE in ids:
            raise ValueError(f"flow state id {HANDOFF_STATE!r} is reserved")
        for s in self.flow:
            if s.next is not None and s.next not in ids:
                raise ValueError(f"flow state {s.id!r} points to unknown state {s.next!r}")
        return self

    @model_validator(mode="after")
    def _handoff_lines(self) -> Self:
        if len(self.on_qualified) != len(set(self.on_qualified)):
            raise ValueError("on_qualified paths must be unique")
        if "book_meeting" in self.on_qualified and not self.lines.book_meeting:
            raise ValueError("on_qualified has book_meeting but lines.book_meeting is missing")
        if "book_meeting" in self.on_qualified and "meeting_booked" not in self.lines.close:
            raise ValueError("on_qualified has book_meeting; lines.close.meeting_booked is missing")
        # Every qualified call can end in follow_up (last path failed, caller ends the call).
        if "follow_up" not in self.lines.close:
            raise ValueError("lines.close.follow_up is required (a qualified call can end there)")
        return self


RuleOp = Literal["gte", "lte", "eq", "is_true", "in"]


class Rule(Strict):
    id: str
    slot: str
    op: RuleOp
    value: int | bool | str | list[str] | None = None
    reason_code: str
    educate_attempts: int = Field(default=0, ge=0, le=3)

    @model_validator(mode="after")
    def _value_matches_op(self) -> Self:
        v = self.value
        if self.op == "is_true" and v is not None:
            raise ValueError("is_true takes no value")
        if self.op in ("gte", "lte") and (not isinstance(v, int) or isinstance(v, bool)):
            raise ValueError(f"{self.op} needs an integer value")
        if self.op == "in" and not (isinstance(v, list) and v):
            raise ValueError("in needs a non-empty list value")
        if self.op == "eq" and (v is None or isinstance(v, list)):
            raise ValueError("eq needs a single value")
        return self


class Computed(Strict):
    """Typed formulas only; no free-form expressions are ever evaluated."""

    id: str
    kind: Literal["percent_with_floor"]
    of_slot: str
    percent: float = Field(gt=0, le=100)
    floor: int = Field(ge=0)


class RuleSet(Strict):
    rules: list[Rule] = Field(default_factory=list)  # judged during the call
    lead_rules: list[Rule] = Field(default_factory=list)  # judged at import; missing field = pass
    computed: list[Computed] = Field(default_factory=list)
