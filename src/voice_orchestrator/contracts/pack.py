"""Pack schema (pack.yaml + lines.yaml) and rule schema (rules.yaml). Packs are declarative."""

from typing import Literal, Self

from pydantic import Field, model_validator

from voice_orchestrator.contracts._base import Strict

SlotType = Literal["int_usd", "int", "bool", "enum", "text"]


class PackMeta(Strict):
    id: str
    tenant_id: str
    version: str
    industry: str
    language: str = "en"


class Persona(Strict):
    agent_name: str
    voice_id: str
    llm_model: str
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    prompt_sections: dict[str, str] = Field(default_factory=dict)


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
    fallback: str
    dnc: str
    wrong_person: str
    filler: str
    close: dict[str, str]  # reason code -> closing line
    objections: dict[str, str] = Field(default_factory=dict)  # category -> approved answer


class DataField(Strict):
    id: str
    type: Literal["boolean", "integer", "string"]
    description: str


class KnowledgeConfig(Strict):
    min_score: float = Field(default=0.5, ge=0.0, le=1.0)
    top_k: int = Field(default=3, ge=1, le=10)


class Pack(Strict):
    meta: PackMeta
    persona: Persona
    flow: list[FlowState] = Field(min_length=1)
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
        for s in self.flow:
            if s.next is not None and s.next not in ids:
                raise ValueError(f"flow state {s.id!r} points to unknown state {s.next!r}")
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
