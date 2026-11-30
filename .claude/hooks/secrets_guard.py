"""PreToolUse (Read|Edit|Write|MultiEdit|Grep|Glob|Bash): never let the agent read secrets (NFR-5)."""

import re

from _common import pre_tool_decision, read_input, rel_path

SECRET_FILE = re.compile(r"(^|/)(\.env(\.(?!example$)[^/]+)?|secrets/.*|.*\.pem|.*\.key)$")
# A .env-like token in a shell command, excluding .env.example.
SECRET_IN_CMD = re.compile(
    r"(?<![\w.-])(\S*/)?\.env(?!\.example)(\.\w+)?(?![\w.-])|\bsecrets/|\.pem\b|\.key\b"
)
ENV_DUMP = re.compile(r"^\s*(printenv|env|set)\s*($|\|)|\bdocker\s+compose\s+config\b")


def main() -> None:
    data = read_input()
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}

    if tool == "Bash":
        cmd = ti.get("command", "")
        if SECRET_IN_CMD.search(cmd) or ENV_DUMP.search(cmd):
            pre_tool_decision(
                "deny",
                "Blocked: this command may expose secrets (.env, keys, env dump). "
                "Use .env.example for variable names; ask the human for values.",
            )
        return

    raw = ti.get("file_path") or ti.get("path") or ""
    if tool == "Glob":
        raw = raw or ti.get("pattern", "")
    path = rel_path(raw) or raw
    if SECRET_FILE.search(path) or (tool == "Grep" and ti.get("glob", "").startswith(".env")):
        pre_tool_decision("deny", f"Blocked: {path} is a secret file. Use .env.example instead.")


if __name__ == "__main__":
    main()
