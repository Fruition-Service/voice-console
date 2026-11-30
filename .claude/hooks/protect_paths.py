"""PreToolUse (Edit|Write|MultiEdit|NotebookEdit): ask a human before touching protected paths.

Humans own contracts, legal lines, rules, migrations and the harness (ADR-015).
"""

import fnmatch

from _common import pre_tool_decision, read_input, rel_path

PROTECTED = [
    ("src/voice_orchestrator/contracts/*", "contracts are frozen; changes need human approval"),
    ("packs/*lines.yaml", "legal lines are human-edited only (ADR-003)"),
    ("packs/*rules.yaml", "pack rules are human-owned"),
    ("src/voice_orchestrator/scanner/rules/*", "scanner rules are human-owned"),
    ("src/voice_orchestrator/gate/rules/*", "compliance gate rules are human-owned"),
    ("migrations/*", "migrations are hand-written and human-reviewed"),
    ("alembic.ini", "migrations are hand-written and human-reviewed"),
    ("CLAUDE.md", "the harness is human-owned"),
    (".claude/*", "the harness is human-owned"),
    (".mcp.json", "the harness is human-owned"),
    (".github/*", "CI is human-owned"),
]


def main() -> None:
    data = read_input()
    tool_input = data.get("tool_input") or {}
    path = rel_path(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
    if not path:
        return
    for pattern, why in PROTECTED:
        if fnmatch.fnmatch(path, pattern):
            pre_tool_decision("ask", f"Protected path {path}: {why}.")


if __name__ == "__main__":
    main()
