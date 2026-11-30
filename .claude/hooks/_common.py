import json
import os
import sys
from pathlib import Path

PROJECT_DIR = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])


def read_input() -> dict:
    try:
        return json.load(sys.stdin)
    except ValueError:
        return {}


def rel_path(file_path: str) -> str:
    """Path relative to the project root, with forward slashes. '' if outside the project."""
    if not file_path:
        return ""
    p = Path(file_path)
    if not p.is_absolute():
        p = PROJECT_DIR / p
    try:
        return p.resolve().relative_to(PROJECT_DIR.resolve()).as_posix()
    except ValueError:
        return ""


def pre_tool_decision(decision: str, reason: str) -> None:
    """Emit a PreToolUse decision: 'allow', 'deny' or 'ask'."""
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": reason,
                }
            }
        )
    )
    sys.exit(0)


def read_dotenv(name: str) -> str:
    """Read one key from the project .env. Hooks may read it; the agent may not."""
    env_file = PROJECT_DIR / ".env"
    if not env_file.exists():
        return os.environ.get(name, "")
    for line in env_file.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip('"').strip("'")
    return os.environ.get(name, "")
