"""Typed contracts v2 (docs/specs/contracts-v1.md, docs/specs/tenancy-v2.md).

FROZEN at 2.0.0 (2026-12-02): `knowledge` and `booking`. Everything else is still under team
review and expected to change. Changes need human approval and a version bump.
`telephony_draft` is a rough draft.
"""

from voice_orchestrator.contracts.booking import (
    AvailabilityQuery,
    BookingProvider,
    BookingRequest,
    BookingResult,
    BookToolRequest,
    BookToolResponse,
    Invitee,
    Slot,
    SlotsToolRequest,
    SlotsToolResponse,
)
from voice_orchestrator.contracts.call import CallOutcome, CallState, Outcome
from voice_orchestrator.contracts.decision import (
    DecisionEvent,
    DecisionRequest,
    DecisionResponse,
    NextAction,
)
from voice_orchestrator.contracts.knowledge import (
    Embedder,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeHit,
    KnowledgeKind,
    KnowledgeSource,
    KnowledgeStore,
)
from voice_orchestrator.contracts.leads import (
    ConnectorCapabilities,
    CrmConnector,
    ImportReport,
    LeadCheck,
    LeadRecord,
    LeadStatus,
)
from voice_orchestrator.contracts.market import CallingHours, HourWindow, MarketProfile
from voice_orchestrator.contracts.pack import (
    CORE_CATEGORIES,
    HANDOFF_STATE,
    Category,
    Classifier,
    Computed,
    DataField,
    FlowState,
    HandoffPath,
    KnowledgeConfig,
    Lines,
    Pack,
    PackMeta,
    Persona,
    Rule,
    RuleSet,
)
from voice_orchestrator.contracts.post_call import PostCallEvent, TranscriptTurn

CONTRACTS_VERSION = "2.0.0"
FROZEN_MODULES = ("knowledge", "booking")

__all__ = [
    "CONTRACTS_VERSION",
    "CORE_CATEGORIES",
    "FROZEN_MODULES",
    "HANDOFF_STATE",
    "AvailabilityQuery",
    "BookToolRequest",
    "BookToolResponse",
    "BookingProvider",
    "BookingRequest",
    "BookingResult",
    "CallOutcome",
    "CallState",
    "CallingHours",
    "Category",
    "Classifier",
    "Computed",
    "ConnectorCapabilities",
    "CrmConnector",
    "DataField",
    "DecisionEvent",
    "DecisionRequest",
    "DecisionResponse",
    "Embedder",
    "FlowState",
    "HandoffPath",
    "HourWindow",
    "ImportReport",
    "Invitee",
    "KnowledgeChunk",
    "KnowledgeConfig",
    "KnowledgeDocument",
    "KnowledgeHit",
    "KnowledgeKind",
    "KnowledgeSource",
    "KnowledgeStore",
    "LeadCheck",
    "LeadRecord",
    "LeadStatus",
    "Lines",
    "MarketProfile",
    "NextAction",
    "Outcome",
    "Pack",
    "PackMeta",
    "Persona",
    "PostCallEvent",
    "Rule",
    "RuleSet",
    "Slot",
    "SlotsToolRequest",
    "SlotsToolResponse",
    "TranscriptTurn",
]
