"""PreToolUse (Bash): block push to main, force push and reset --hard."""

import re
import subprocess

from _common import PROJECT_DIR, pre_tool_decision, read_input

RULES = [
    (r"\bgit\b.*\bpush\b.*(\s--force\b|\s--force-with-lease\b|\s-f\b|\s\+\S)", "force push"),
    (r"\bgit\b.*\bpush\b.*\b(main|master)\b", "push to main"),
    (r"\bgit\b.*\breset\b.*--hard\b", "git reset --hard"),
    (r"\bgit\b.*\bclean\b.*-\w*f", "git clean -f"),
    (r"\bgit\b.*\bcheckout\b\s+(--\s+)?\.(\s|$)", "discarding all changes"),
    (r"\bgit\b.*\brestore\b\s+(--\S+\s+)*\.(\s|$)", "discarding all changes"),
]


def current_branch() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def main() -> None:
    cmd = (read_input().get("tool_input") or {}).get("command", "")
    for pattern, what in RULES:
        if re.search(pattern, cmd):
            pre_tool_decision("deny", f"Blocked: {what}. A human does this by hand.")
    # Bare `git push` while on main also pushes main.
    if re.search(r"\bgit\b.*\bpush\b", cmd) and current_branch() in ("main", "master"):
        pre_tool_decision("deny", "Blocked: push while on main. Work on a branch; a human merges.")


if __name__ == "__main__":
    main()
