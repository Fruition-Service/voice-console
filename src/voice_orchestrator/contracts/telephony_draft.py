"""DRAFT, not frozen: telephony and dialer connectors (PRD FR-8, FR-11; ADR-020).

Do not build on these until telephony work starts and they are frozen.
"""

from typing import Literal, Protocol

from voice_orchestrator.contracts._base import Strict
from voice_orchestrator.contracts.leads import LeadRecord


class TelephonyCapabilities(Strict):
    starts_call: Literal["us", "dialer"]
    transfer: Literal["cold", "warm", "queue"]
    context_to_human: Literal["none", "spoken_summary", "whisper", "sip_headers"]
    knows_free_agents: bool


class TelephonyConnector(Protocol):
    def capabilities(self) -> TelephonyCapabilities: ...

    async def place_call(self, lead: LeadRecord, agent_id: str) -> str: ...

    async def resolve_context(self, call_ref: str) -> dict[str, str]: ...

    async def handoff(self, conversation_id: str, target: str, summary: str) -> None: ...


class DialerConnector(Protocol):
    async def free_agents(self) -> int: ...

    async def create_lead(self, lead: LeadRecord) -> str: ...

    async def disposition(self, external_id: str, outcome: str) -> None: ...
