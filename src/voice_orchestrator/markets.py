"""Market compliance profiles (markets/<CODE>.yaml) and the calling-window check (ADR-026).

Data, not code: adding a country is a reviewed YAML file. Only `approved` profiles may be dialled.
Dial-time enforcement (with the lead's own timezone and the national holiday calendar) belongs to
the compliance gate when telephony lands; this module gives it the pure pieces.
"""

from datetime import datetime
from pathlib import Path

import yaml

from voice_orchestrator.contracts import HourWindow, MarketProfile


class MarketNotFoundError(LookupError):
    pass


def load_market(markets_dir: Path, code: str) -> MarketProfile:
    path = markets_dir / f"{code}.yaml"
    if not path.is_file():
        raise MarketNotFoundError(code)
    profile = MarketProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    if profile.code != code:
        raise ValueError(f"{path} declares code {profile.code!r}")
    return profile


def load_markets(markets_dir: Path, codes: list[str]) -> dict[str, MarketProfile]:
    return {code: load_market(markets_dir, code) for code in codes}


def _window(profile: MarketProfile, local: datetime) -> HourWindow | None:
    hours = profile.calling_hours
    weekday = local.weekday()
    if weekday < 5:
        return hours.weekdays
    return hours.saturday if weekday == 5 else hours.sunday


def dial_blockers(
    profile: MarketProfile, local: datetime, *, is_public_holiday: bool = False
) -> list[str]:
    """Reasons a call may not be placed now. `local` must be in the prospect's timezone."""
    if local.tzinfo is None:
        raise ValueError("local time must be timezone-aware (the prospect's timezone)")
    reasons: list[str] = []
    if profile.status != "approved":
        reasons.append(f"market_{profile.status}")
    if is_public_holiday and not profile.calling_hours.public_holidays_allowed:
        reasons.append("public_holiday")
    window = _window(profile, local)
    if window is None:
        reasons.append("no_calls_today")
    elif not (window.start <= local.hour < window.end):
        reasons.append("outside_calling_hours")
    return reasons
