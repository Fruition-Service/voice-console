"""Evaluate rules.yaml rules on values. Thresholds are judged here, never by an LLM (ADR-017)."""

import re

from voice_orchestrator.contracts import Rule
from voice_orchestrator.contracts._base import SlotValue

_TRUE = {"true", "yes", "y", "1", "x", "agreed", "ok"}
_FALSE = {"false", "no", "n", "0", ""}
_NUM_RE = re.compile(r"^\$?\s*(\d+(?:\.\d+)?)\s*(k|thousand)?$")


def parse_bool(value: SlotValue | None) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    return None


def parse_int(value: SlotValue | None) -> int | None:
    """'$12,500' -> 12500, '12k' -> 12000, '12.5 thousand' -> 12500. None when unparseable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().lower().replace(",", "").replace(" ", "")
    m = _NUM_RE.match(text)
    if not m:
        return None
    number = float(m.group(1)) * (1000 if m.group(2) else 1)
    return round(number)


def evaluate(rule: Rule, value: SlotValue | None) -> bool | None:
    """True = passes, False = fails, None = no usable value (caller decides what that means)."""
    if rule.op == "is_true":
        b = parse_bool(value)
        return b
    if rule.op in ("gte", "lte"):
        n = parse_int(value)
        if n is None:
            return None
        assert isinstance(rule.value, int)
        return n >= rule.value if rule.op == "gte" else n <= rule.value
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    text = str(value).strip().casefold()
    if rule.op == "in":
        assert isinstance(rule.value, list)
        return text in {v.casefold() for v in rule.value}
    return text == str(rule.value).casefold()  # eq
