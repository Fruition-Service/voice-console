import shutil
from pathlib import Path

import pytest
import yaml

from voice_orchestrator.compiler.loader import PackLoadError, load_pack

CLIENT_A = Path(__file__).resolve().parents[2] / "packs" / "client-a" / "qualifier"


def test_client_a_pack_validates() -> None:
    pack, rules = load_pack(CLIENT_A)
    assert pack.meta.id == "client-a-qualifier"
    assert pack.flow[0].id == "decision_maker"
    assert pack.flow[-1].next is None
    assert {r.reason_code for r in rules.rules} == {
        "not_decision_maker",
        "debt_below_7k",
        "refused_card_closure",
        "refused_affordability",
    }
    assert rules.computed[0].floor == 250
    assert len(pack.data_collection) == 10
    for code in ("debt_below_7k", "refused_card_closure", "refused_affordability"):
        assert code in pack.lines.close


def _copy(tmp_path: Path) -> Path:
    dst = tmp_path / "pack"
    shutil.copytree(CLIENT_A, dst)
    return dst


def test_rule_on_unknown_slot_fails(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    data = yaml.safe_load((d / "rules.yaml").read_text())
    data["rules"][0]["slot"] = "no_such_slot"
    (d / "rules.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(PackLoadError, match="no_such_slot"):
        load_pack(d)


def test_lines_inside_pack_yaml_rejected(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    data = yaml.safe_load((d / "pack.yaml").read_text())
    data["lines"] = {}
    (d / "pack.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(PackLoadError, match=r"lines\.yaml"):
        load_pack(d)


def test_missing_rules_file_fails(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    (d / "rules.yaml").unlink()
    with pytest.raises(PackLoadError, match="missing"):
        load_pack(d)
