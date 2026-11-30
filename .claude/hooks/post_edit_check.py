"""PostToolUse (Edit|Write|MultiEdit): ruff + the touched module's unit tests. Exit 2 reports back."""

import subprocess
import sys

from _common import PROJECT_DIR, read_input, rel_path


def run(cmd: list) -> tuple:
    p = subprocess.run(cmd, cwd=PROJECT_DIR, capture_output=True, text=True, timeout=110)
    return p.returncode, (p.stdout + p.stderr).strip()


def tests_for(path: str) -> list:
    if path.startswith("tests/"):
        if "/integration/" in path or "/e2e/" in path:
            return []
        return [path] if path.rsplit("/", 1)[-1].startswith("test_") else []
    parts = path.split("/")
    if len(parts) < 3 or parts[:2] != ["src", "voice_orchestrator"]:
        return []
    module = parts[2].removesuffix(".py")
    found = []
    for kind in ("unit", "golden", "rules", "contract"):
        base = PROJECT_DIR / "tests" / kind
        found += [p.relative_to(PROJECT_DIR).as_posix() for p in base.rglob(f"test_{module}*.py")]
        sub = base / module
        if sub.is_dir():
            found.append(sub.relative_to(PROJECT_DIR).as_posix())
    return found


def main() -> None:
    ti = read_input().get("tool_input") or {}
    path = rel_path(ti.get("file_path", ""))
    if not path.endswith(".py"):
        return
    problems = []
    code, out = run(["uv", "run", "--quiet", "ruff", "check", path])
    if code:
        problems.append(f"ruff check {path}:\n{out}")
    code, out = run(["uv", "run", "--quiet", "ruff", "format", "--check", path])
    if code:
        problems.append(f"ruff format: {path} needs formatting (run `make fmt`).")
    targets = tests_for(path)
    if targets:
        code, out = run(
            [
                "uv",
                "run",
                "--quiet",
                "pytest",
                "-q",
                "-x",
                "-m",
                "not integration and not e2e",
                *targets,
            ]
        )
        if code not in (0, 5):  # 5 = no tests collected
            problems.append(f"pytest {' '.join(targets)}:\n{out[-3000:]}")
    if problems:
        print("\n\n".join(problems), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
