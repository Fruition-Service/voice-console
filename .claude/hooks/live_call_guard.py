"""PreToolUse (Bash): block commands that place a real call unless every number is allowlisted.

Allowlist: ALLOWED_TEST_NUMBERS in .env (JSON list or comma-separated E.164). NFR-9, FR-7.5.
"""

import json
import re

from _common import pre_tool_decision, read_dotenv, read_input

CALL_PATTERNS = [
    r"\belevenlabs\b.*\b(call|calls|outbound|dial)\b",
    r"api\.elevenlabs\.io\S*(outbound[-_]call|outbound-call|sip-trunk|twilio)",
    r"api\.twilio\.com\S*/Calls",
    r"StartOutboundVoiceContact|start-outbound-voice-contact",
    r"\bplace[-_]call\b",
]
E164 = re.compile(r"\+[1-9]\d{6,14}")


def allowlist() -> set:
    raw = read_dotenv("ALLOWED_TEST_NUMBERS")
    try:
        values = json.loads(raw) if raw.startswith("[") else raw.split(",")
    except ValueError:
        values = []
    return {v.strip() for v in values if v and v.strip()}


def main() -> None:
    cmd = (read_input().get("tool_input") or {}).get("command", "")
    if not any(re.search(p, cmd, re.IGNORECASE) for p in CALL_PATTERNS):
        return
    numbers = set(E164.findall(cmd))
    allowed = allowlist()
    if not numbers:
        pre_tool_decision(
            "deny", "Blocked: looks like a live call but no E.164 number is visible to check."
        )
    blocked = sorted(numbers - allowed)
    if blocked:
        pre_tool_decision(
            "deny",
            f"Blocked: {', '.join(blocked)} not in ALLOWED_TEST_NUMBERS. Only a human can add it.",
        )
    pre_tool_decision("ask", f"Live call to allowlisted {', '.join(sorted(numbers))}. Confirm.")


if __name__ == "__main__":
    main()
