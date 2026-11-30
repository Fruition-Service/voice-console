"""Turn a value as the agent heard it ("about twenty-four thousand") into a typed slot value.

The ElevenLabs LLM is told to send plain numbers and yes/no, but callers speak loosely, so the
parser is forgiving. Unparseable means None: the engine re-asks instead of guessing.
"""

import re

from voice_orchestrator.contracts import FlowState
from voice_orchestrator.contracts._base import SlotValue
from voice_orchestrator.gate.rules import parse_bool

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90, "a": 1, "an": 1,
}  # fmt: skip
_SCALES = {"hundred": 100, "thousand": 1_000, "grand": 1_000, "k": 1_000, "million": 1_000_000}
_FILLER = {"and", "about", "around", "roughly", "maybe", "like", "approximately", "dollars",
           "dollar", "bucks", "usd", "a", "month", "per", "monthly", "or", "so", "just",
           "under", "over", "almost", "nearly", "i", "owe", "think", "its", "it's", "is",
           "total"}  # fmt: skip

_DIGITS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(k|thousand|grand|million|hundred)?\b")

_YES = {"yes", "yeah", "yep", "yup", "sure", "correct", "right", "ok", "okay", "true", "agreed",
        "i do", "that's me", "that is me", "speaking", "of course", "absolutely", "fine",
        "i can", "i agree", "sounds good"}  # fmt: skip
_NO = {"no", "nope", "nah", "false", "not really", "i can't", "i cannot", "no way", "i don't",
       "never", "refuse", "i won't"}  # fmt: skip


def parse_amount(value: SlotValue | None) -> int | None:
    """'$24,000' / '24k' / 'about 24 thousand' / 'twenty-four thousand' -> 24000."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().lower().replace(",", "").replace("$", " ")
    if not text:
        return None
    m = _DIGITS_RE.search(text)
    if m:
        number = float(m.group(1))
        scale = m.group(2)
        if scale in _SCALES:
            number *= _SCALES[scale]
        return round(number)
    return _parse_words(text)


def _parse_words(text: str) -> int | None:
    tokens = [t for t in re.split(r"[\s\-]+", text) if t]
    total, current, seen = 0, 0, False
    for tok in tokens:
        if tok in _UNITS and not (tok in ("a", "an") and seen):
            current += _UNITS[tok]
            seen = seen or tok not in ("a", "an")
        elif tok in _SCALES:
            scale = _SCALES[tok]
            current = max(current, 1) * scale
            seen = True
            if scale >= 1_000:
                total += current
                current = 0
        elif tok in _FILLER:
            continue
        else:
            return None
    return total + current if seen else None


def parse_yes_no(value: SlotValue | None) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    text = re.sub(r"[.!?,]", "", str(value).strip().lower())
    basic = parse_bool(text)
    if basic is not None and text:
        return basic
    if text in _YES or any(text.startswith(y + " ") for y in _YES):
        return True
    if text in _NO or any(text.startswith(n + " ") for n in _NO):
        return False
    return None


def parse_choice(value: SlotValue | None, choices: list[str]) -> str | None:
    """Match 'Self employed' to 'self_employed'. Anything else non-empty -> 'other' if offered."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    norm = re.sub(r"[\s\-]+", "_", text)
    for choice in choices:
        if norm == choice or norm.replace("_", "") == choice.replace("_", ""):
            return choice
    for choice in sorted(choices, key=len, reverse=True):
        if choice.replace("_", " ") in text or choice in norm:
            return choice
    return "other" if "other" in choices else None


def parse_slot(step: FlowState, value: SlotValue | None) -> SlotValue | None:
    match step.slot_type:
        case "int_usd" | "int":
            return parse_amount(value)
        case "bool":
            return parse_yes_no(value)
        case "enum":
            return parse_choice(value, step.enum_values)
        case _:
            text = "" if value is None else str(value).strip()
            return text or None
