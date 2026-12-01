"""Load a pack folder (pack.yaml + lines.yaml + rules.yaml) into typed contracts."""

from pathlib import Path
from typing import Any

import yaml

from voice_orchestrator.contracts import Pack, RuleSet


class PackLoadError(ValueError):
    pass


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise PackLoadError(f"missing {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise PackLoadError(f"{path} must contain a mapping")
    return data


def validate_pack_rules(pack: Pack, rules: RuleSet) -> None:
    slots = {s.slot for s in pack.flow if s.slot}
    for rule in rules.rules:
        if rule.slot not in slots:
            raise PackLoadError(f"rule {rule.id!r} uses slot {rule.slot!r} not in the flow")
    for comp in rules.computed:
        if comp.of_slot not in slots:
            raise PackLoadError(f"computed {comp.id!r} uses slot {comp.of_slot!r} not in the flow")


def load_pack(pack_dir: Path) -> tuple[Pack, RuleSet]:
    """lines.yaml is merged into the pack as `lines`; rules.yaml becomes the RuleSet."""
    pack_data = _read_yaml(pack_dir / "pack.yaml")
    if "lines" in pack_data:
        raise PackLoadError("lines belong in lines.yaml, not pack.yaml")
    pack_data["lines"] = _read_yaml(pack_dir / "lines.yaml")
    pack = Pack.model_validate(pack_data)
    rules = RuleSet.model_validate(_read_yaml(pack_dir / "rules.yaml"))
    validate_pack_rules(pack, rules)
    return pack, rules
