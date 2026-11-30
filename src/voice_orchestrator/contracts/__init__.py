"""Typed contracts v1 (docs/specs/contracts-v1.md).

NOT FROZEN: approved for testing 2026-11-25, still under team review and expected to change.
Changes need human approval and a version bump. `telephony_draft` is a rough draft.
"""

from voice_orchestrator.contracts.call import CallOutcome, CallState, Outcome
from voice_orchestrator.contracts.decision import (
    DecisionEvent,
    DecisionRequest,
    DecisionResponse,
    NextAction,
)
from voice_orchestrator.contracts.knowledge import (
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
from voice_orchestrator.contracts.pack import (
    Computed,
    DataField,
    FlowState,
    KnowledgeConfig,
    Lines,
    Pack,
    PackMeta,
    Persona,
    Rule,
    RuleSet,
)
from voice_orchestrator.contracts.post_call import PostCallEvent, TranscriptTurn

CONTRACTS_VERSION = "1.0.0"

__all__ = [
    "CONTRACTS_VERSION",
    "CallOutcome",
    "CallState",
    "Computed",
    "ConnectorCapabilities",
    "CrmConnector",
    "DataField",
    "DecisionEvent",
    "DecisionRequest",
    "DecisionResponse",
    "FlowState",
    "ImportReport",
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
    "NextAction",
    "Outcome",
    "Pack",
    "PackMeta",
    "Persona",
    "PostCallEvent",
    "Rule",
    "RuleSet",
    "TranscriptTurn",
]
