"""Stop: the done gate. ruff + mypy + full test suite must pass before the agent stops.

Skips when no source file changed since the last green run. Integration tests run when Docker is
reachable; otherwise they are skipped and the reason says so.
"""

import hashlib
import json
import subprocess
import sys

from _common import PROJECT_DIR, read_input

WATCHED = ["src", "tests", "migrations", "pyproject.toml", "uv.lock", "alembic.ini"]
CACHE = PROJECT_DIR / ".claude" / ".stop-gate-green"


def fingerprint() -> str:
    h = hashlib.sha256()
    for top in WATCHED:
        root = PROJECT_DIR / top
        files = [root] if root.is_file() else sorted(root.rglob("*")) if root.exists() else []
        for f in files:
            if f.is_file() and "__pycache__" not in f.parts:
                h.update(f.relative_to(PROJECT_DIR).as_posix().encode())
                h.update(f.read_bytes())
    return h.hexdigest()


def run(cmd: list) -> tuple:
    p = subprocess.run(cmd, cwd=PROJECT_DIR, capture_output=True, text=True, timeout=540)
    return p.returncode, (p.stdout + p.stderr).strip()


def docker_up() -> bool:
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def main() -> None:
    data = read_input()
    if data.get("stop_hook_active"):
        return  # already continuing because of this hook; do not loop
    fp = fingerprint()
    if CACHE.exists() and CACHE.read_text() == fp:
        return

    marker = "not e2e" if docker_up() else "not integration and not e2e"
    steps = [
        ["uv", "run", "--quiet", "ruff", "check", "."],
        ["uv", "run", "--quiet", "ruff", "format", "--check", "."],
        ["uv", "run", "--quiet", "mypy"],
        ["uv", "run", "--quiet", "pytest", "-q", "-m", marker],
    ]
    for cmd in steps:
        code, out = run(cmd)
        if code:
            reason = (
                f"Done gate failed at `{' '.join(cmd[3:])}`. Fix before stopping:\n{out[-4000:]}"
            )
            print(json.dumps({"decision": "block", "reason": reason}))
            sys.exit(0)
    CACHE.write_text(fp)
    if marker != "not e2e":
        print(
            "Done gate passed, but Docker was down so integration tests were skipped.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
