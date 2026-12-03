"""Tenant config (tenants/<id>/tenant.yaml) and pack lookup by pack id.

Tenancy v2 (docs/specs/tenancy-v2.md): lifecycle (active/demo), markets, salespeople with typed
transfer and booking targets, and a lead-source policy.
"""

from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from voice_orchestrator.compiler.loader import load_pack
from voice_orchestrator.contracts import Pack, RuleSet
from voice_orchestrator.contracts._base import E164

REQUIRED_MAPPED = ("external_id", "phone_e164", "first_name", "consent")


class TenantNotFoundError(LookupError):
    pass


class PackNotFoundError(LookupError):
    pass


class CrmMapping(BaseModel):
    """Lead field -> source column header. Matched case-insensitively."""

    model_config = ConfigDict(extra="forbid")

    external_id: str
    phone_e164: str
    first_name: str
    consent: str
    last_name: str | None = None
    state: str | None = None
    timezone: str | None = None
    source: str | None = None  # lead source column; required when lead_policy.require_source
    attributes: dict[str, str] = Field(default_factory=dict)


class CrmConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    mapping: CrmMapping
    outcome_columns: dict[str, str] = Field(default_factory=dict)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectQueueTarget(_Model):
    """Amazon Connect: the flow's Escalate branch routes to this queue (ADR-025)."""

    type: Literal["connect_queue"]
    queue: str = Field(min_length=1)  # queue name or ARN


class ConnectQuickConnectTarget(_Model):
    type: Literal["connect_quick_connect"]
    quick_connect: str = Field(min_length=1)  # name or ARN; may point at an external number


class PhoneTarget(_Model):
    type: Literal["phone"]
    phone_e164: E164


TransferTarget = Annotated[
    ConnectQueueTarget | ConnectQuickConnectTarget | PhoneTarget, Field(discriminator="type")
]


class BookingTarget(_Model):
    provider: Literal["calcom"]
    event_type: str = Field(min_length=1)  # Cal.com event type id or slug
    secret_env: str = "CALCOM_API_KEY"  # env var name holding the key; never the key itself


class Salesperson(_Model):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    name: str
    timezone: str  # IANA
    transfer: TransferTarget | None = None
    booking: BookingTarget | None = None


class LeadSource(_Model):
    label: str
    basis: Literal["existing_relationship", "referral", "inbound_enquiry", "consent", "event",
                   "public_business_listing"]  # fmt: skip


class LeadPolicy(_Model):
    require_source: bool = False
    sources: dict[str, LeadSource] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sources_when_required(self) -> Self:
        bad = [k for k in self.sources if k != k.lower() or not k.strip()]
        if bad:
            raise ValueError(f"lead_policy source ids must be lowercase: {bad}")
        if self.require_source and not self.sources:
            raise ValueError("lead_policy.require_source needs at least one source")
        return self


class TenantConfig(_Model):
    tenant_id: str
    display_name: str
    lifecycle: Literal["active", "demo"] = "active"  # demo: browser test calls only
    default_country: str = "US"  # for phone numbers written without a country code
    markets: list[str] = Field(default_factory=list)  # markets/<CODE>.yaml the tenant may call
    packs: list[str] = Field(min_length=1)
    dynamic_variables: dict[str, str] = Field(default_factory=dict)
    agents: dict[str, str] = Field(default_factory=dict)  # pack id -> ElevenLabs agent id
    salespeople: list[Salesperson] = Field(default_factory=list)
    lead_policy: LeadPolicy = Field(default_factory=LeadPolicy)
    connectors: dict[str, CrmConfig] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ids = [s.id for s in self.salespeople]
        if len(ids) != len(set(ids)):
            raise ValueError("salespeople ids must be unique")
        crm = self.connectors.get("crm")
        if self.lead_policy.require_source and crm is not None and crm.mapping.source is None:
            raise ValueError("lead_policy.require_source needs connectors.crm.mapping.source")
        return self

    @property
    def is_demo(self) -> bool:
        return self.lifecycle == "demo"

    @property
    def crm(self) -> CrmConfig:
        if "crm" not in self.connectors:
            raise ValueError(f"tenant {self.tenant_id!r} has no crm connector configured")
        return self.connectors["crm"]


def load_tenant(tenants_dir: Path, tenant_id: str) -> TenantConfig:
    path = tenants_dir / tenant_id / "tenant.yaml"
    if not path.is_file():
        raise TenantNotFoundError(tenant_id)
    cfg = TenantConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    if cfg.tenant_id != tenant_id:
        raise ValueError(f"{path} declares tenant_id {cfg.tenant_id!r}")
    return cfg


def find_pack_dir(packs_dir: Path, pack_id: str) -> Path:
    for pack_yaml in sorted(packs_dir.glob("**/pack.yaml")):
        data = yaml.safe_load(pack_yaml.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("meta", {}).get("id") == pack_id:
            return pack_yaml.parent
    raise PackNotFoundError(pack_id)


def find_pack(packs_dir: Path, pack_id: str) -> tuple[Pack, RuleSet]:
    return load_pack(find_pack_dir(packs_dir, pack_id))
