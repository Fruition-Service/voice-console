"""Tenant config (tenants/<id>/tenant.yaml) and pack lookup by pack id."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from voice_orchestrator.compiler.loader import load_pack
from voice_orchestrator.contracts import Pack, RuleSet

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
    attributes: dict[str, str] = Field(default_factory=dict)


class CrmConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    mapping: CrmMapping
    outcome_columns: dict[str, str] = Field(default_factory=dict)


class TenantConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    display_name: str
    default_country: str = "US"  # for phone numbers written without a country code
    packs: list[str] = Field(min_length=1)
    dynamic_variables: dict[str, str] = Field(default_factory=dict)
    agents: dict[str, str] = Field(default_factory=dict)  # pack id -> ElevenLabs agent id
    connectors: dict[str, CrmConfig] = Field(default_factory=dict)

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


def find_pack(packs_dir: Path, pack_id: str) -> tuple[Pack, RuleSet]:
    for pack_yaml in sorted(packs_dir.glob("**/pack.yaml")):
        data = yaml.safe_load(pack_yaml.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("meta", {}).get("id") == pack_id:
            return load_pack(pack_yaml.parent)
    raise PackNotFoundError(pack_id)
