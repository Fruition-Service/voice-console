"""The Claude Code guard hooks block what CLAUDE.md says they block."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[2] / ".claude" / "hooks"


def run_hook(name: str, payload: dict[str, object], project: Path) -> dict[str, object]:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    proc = subprocess.run(
        [sys.executable, str(HOOKS / name)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    out = proc.stdout.strip()
    if not out:
        return {}
    decision: dict[str, object] = json.loads(out)["hookSpecificOutput"]
    return decision


def decision(name: str, payload: dict[str, object], project: Path) -> str | None:
    out = run_hook(name, payload, project)
    value = out.get("permissionDecision")
    return str(value) if value else None


def bash(cmd: str) -> dict[str, object]:
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/voice_orchestrator/contracts/pack.py", "ask"),
        ("packs/client-a/sales/lines.yaml", "ask"),
        ("packs/client-a/sales/rules.yaml", "ask"),
        ("migrations/versions/0002_x.py", "ask"),
        ("CLAUDE.md", "ask"),
        (".claude/settings.json", "ask"),
        (".github/workflows/ci.yml", "ask"),
        ("src/voice_orchestrator/decision/service.py", None),
        ("packs/client-a/sales/pack.yaml", None),
    ],
)
def test_protect_paths(tmp_path: Path, path: str, expected: str | None) -> None:
    payload = {"tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / path)}}
    assert decision("protect_paths.py", payload, tmp_path) == expected


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"tool_name": "Read", "tool_input": {"file_path": ".env"}}, "deny"),
        ({"tool_name": "Read", "tool_input": {"file_path": ".env.production"}}, "deny"),
        ({"tool_name": "Read", "tool_input": {"file_path": "certs/client.pem"}}, "deny"),
        ({"tool_name": "Read", "tool_input": {"file_path": ".env.example"}}, None),
        (bash("cat .env"), "deny"),
        (bash("grep KEY ./.env"), "deny"),
        (bash("printenv"), "deny"),
        (bash("cat .env.example"), None),
        (bash("python -c 'import os; os.environ'"), None),
    ],
)
def test_secrets_guard(tmp_path: Path, payload: dict[str, object], expected: str | None) -> None:
    assert decision("secrets_guard.py", payload, tmp_path) == expected


@pytest.mark.parametrize(
    ("cmd", "expected"),
    [
        (
            "curl -X POST https://api.elevenlabs.io/v1/convai/twilio/outbound-call -d '+15550001111'",
            "deny",
        ),
        ("curl https://api.elevenlabs.io/v1/convai/twilio/outbound-call -d '+61400000001'", "ask"),
        ("elevenlabs agents call --to +15550001111", "deny"),
        ("elevenlabs agents call --to $NUMBER", "deny"),
        ("make test", None),
    ],
)
def test_live_call_guard(tmp_path: Path, cmd: str, expected: str | None) -> None:
    (tmp_path / ".env").write_text('ALLOWED_TEST_NUMBERS=["+61400000001"]\n')
    assert decision("live_call_guard.py", bash(cmd), tmp_path) == expected


@pytest.mark.parametrize(
    ("cmd", "expected"),
    [
        ("git push origin main", "deny"),
        ("git push origin develop", "deny"),
        ("git push origin deploy-tvh", "deny"),
        ("git push origin --delete deploy-tvh", "deny"),
        ("git branch -D deploy-tvh", "deny"),
        ("git branch -D develop", "deny"),
        ("git push --force origin feat/x", "deny"),
        ("git push -f", "deny"),
        ("git reset --hard HEAD~1", "deny"),
        ("git clean -fd", "deny"),
        ("git checkout .", "deny"),
        ("git push origin feature/pricing-v2", None),
        ("git status", None),
    ],
)
def test_git_guard(tmp_path: Path, cmd: str, expected: str | None) -> None:
    # tmp_path is not a git repo, so the "bare push while on protected branch" check sees no branch.
    assert decision("git_guard.py", bash(cmd), tmp_path) == expected
