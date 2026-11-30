"""PreToolUse (Bash): protect main, develop and deploy-* branches from direct push, force push and deletion."""

import re
import subprocess

from _common import PROJECT_DIR, pre_tool_decision, read_input

PROTECTED_BRANCH_RE = r"(main|master|develop|deploy-[a-z0-9-]+)"

RULES = [
    (r"\bgit\b.*\bpush\b.*(\s--force\b|\s--force-with-lease\b|\s-f\b|\s\+\S)", "force push"),
    (rf"\bgit\b.*\bpush\b.*\b{PROTECTED_BRANCH_RE}\b", "direct push to protected branch"),
    (
        rf"\bgit\b.*\bpush\b.*(\s--delete\b|\s-d\b|\s:)\s*{PROTECTED_BRANCH_RE}\b",
        "deleting protected remote branch",
    ),
    (
        rf"\bgit\b.*\bbranch\b.*\s-(?:D|d)\b.*\b{PROTECTED_BRANCH_RE}\b",
        "deleting protected branch",
    ),
    (r"\bgit\b.*\breset\b.*--hard\b", "git reset --hard"),
    (r"\bgit\b.*\bclean\b.*-\w*f", "git clean -f"),
    (r"\bgit\b.*\bcheckout\b\s+(--\s+)?\.(\s|$)", "discarding all changes"),
    (r"\bgit\b.*\brestore\b\s+(--\S+\s+)*\.(\s|$)", "discarding all changes"),
]


def is_protected_branch(branch: str) -> bool:
    return branch in ("main", "master", "develop") or branch.startswith("deploy-")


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
            pre_tool_decision("deny", f"Blocked: {what}. A human does this via PR.")
    # Bare `git push` while on a protected branch also pushes that branch directly.
    branch = current_branch()
    if re.search(r"\bgit\b.*\bpush\b", cmd) and is_protected_branch(branch):
        pre_tool_decision(
            "deny",
            f"Blocked: push while on protected branch {branch!r}. Work on a feature branch; merge via PR.",
        )


if __name__ == "__main__":
    main()
