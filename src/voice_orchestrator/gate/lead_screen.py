"""Lead pre-qualification (ADR-021): core hygiene checks + the pack's lead_rules.

Pure function over rows; the caller supplies what is already in the database (DNC list, phones of
existing leads), so this is testable without Postgres.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import phonenumbers
from phonenumbers import timezone as pn_timezone

from voice_orchestrator.contracts import LeadCheck, LeadRecord, LeadStatus, Rule
from voice_orchestrator.gate.rules import evaluate, parse_bool
from voice_orchestrator.tenants import CrmMapping, LeadPolicy

US_STATE_TZ = {
    "AL": "America/Chicago", "AK": "America/Anchorage", "AZ": "America/Phoenix",
    "AR": "America/Chicago", "CA": "America/Los_Angeles", "CO": "America/Denver",
    "CT": "America/New_York", "DE": "America/New_York", "DC": "America/New_York",
    "FL": "America/New_York", "GA": "America/New_York", "HI": "Pacific/Honolulu",
    "ID": "America/Boise", "IL": "America/Chicago", "IN": "America/Indiana/Indianapolis",
    "IA": "America/Chicago", "KS": "America/Chicago", "KY": "America/New_York",
    "LA": "America/Chicago", "ME": "America/New_York", "MD": "America/New_York",
    "MA": "America/New_York", "MI": "America/Detroit", "MN": "America/Chicago",
    "MS": "America/Chicago", "MO": "America/Chicago", "MT": "America/Denver",
    "NE": "America/Chicago", "NV": "America/Los_Angeles", "NH": "America/New_York",
    "NJ": "America/New_York", "NM": "America/Denver", "NY": "America/New_York",
    "NC": "America/New_York", "ND": "America/Chicago", "OH": "America/New_York",
    "OK": "America/Chicago", "OR": "America/Los_Angeles", "PA": "America/New_York",
    "RI": "America/New_York", "SC": "America/New_York", "SD": "America/Chicago",
    "TN": "America/Chicago", "TX": "America/Chicago", "UT": "America/Denver",
    "VT": "America/New_York", "VA": "America/New_York", "WA": "America/Los_Angeles",
    "WV": "America/New_York", "WI": "America/Chicago", "WY": "America/Denver",
}  # fmt: skip


@dataclass(frozen=True)
class ScreenedRow:
    row_number: int  # 2 = first data row (row 1 is the header)
    check: LeadCheck
    lead: LeadRecord | None  # set when the row parsed well enough to store as a lead
    fields: dict[str, str]  # mapped values, stored for rejected rows too
    raw: dict[str, str]


def missing_columns(headers: list[str], mapping: CrmMapping) -> list[str]:
    present = {h.strip().lower() for h in headers}
    required = [mapping.external_id, mapping.phone_e164, mapping.first_name, mapping.consent]
    return [c for c in required if c.strip().lower() not in present]


def normalize_phone(raw: str, default_country: str) -> str | None:
    if not raw.strip():
        return None
    try:
        num = phonenumbers.parse(raw, default_country)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def resolve_timezone(given: str, state: str, phone_e164: str | None) -> str | None:
    if given:
        try:
            ZoneInfo(given)
            return given
        except (ZoneInfoNotFoundError, ValueError):
            pass
    if state.upper() in US_STATE_TZ:
        return US_STATE_TZ[state.upper()]
    if phone_e164:
        zones = pn_timezone.time_zones_for_number(phonenumbers.parse(phone_e164))
        if len(zones) == 1 and zones[0] != "Etc/Unknown":
            return str(zones[0])
    return None


def _get(row: Mapping[str, str], header: str | None) -> str:
    if header is None:
        return ""
    want = header.strip().lower()
    for k, v in row.items():
        if k.strip().lower() == want:
            return v.strip()
    return ""


def screen_rows(
    rows: list[dict[str, str]],
    *,
    tenant_id: str,
    mapping: CrmMapping,
    lead_rules: list[Rule],
    default_country: str,
    dnc_phones: set[str],
    existing_phone_owner: Mapping[str, str],
    lead_policy: LeadPolicy | None = None,
) -> list[ScreenedRow]:
    """`existing_phone_owner` maps phone -> external_id of leads already stored for the tenant.

    With `lead_policy.require_source`, a row needs a source the tenant declares, so the agent can
    always answer "how did you get my number" truthfully (tenancy v2).
    """
    policy = lead_policy or LeadPolicy()
    out: list[ScreenedRow] = []
    seen_ids: set[str] = set()
    seen_phones: dict[str, str] = {}

    for i, row in enumerate(rows):
        f = {
            "external_id": _get(row, mapping.external_id),
            "phone": _get(row, mapping.phone_e164),
            "first_name": _get(row, mapping.first_name),
            "last_name": _get(row, mapping.last_name),
            "state": _get(row, mapping.state).upper(),
            "timezone": _get(row, mapping.timezone),
            "consent": _get(row, mapping.consent),
            "source": _get(row, mapping.source).lower(),
        }
        attributes = {name: _get(row, col) for name, col in mapping.attributes.items()}
        reasons: list[str] = []

        source = f["source"] or None
        if source is not None and policy.sources and source not in policy.sources:
            reasons.append("unknown_source")
        elif source is None and policy.require_source:
            reasons.append("missing_field:source")
        if source is not None:
            attributes["source"] = source  # persisted with the lead's attributes

        ext = f["external_id"]
        if not ext:
            reasons.append("missing_field:external_id")
        elif ext in seen_ids:
            reasons.append("duplicate_external_id")
        if not f["first_name"]:
            reasons.append("missing_field:first_name")

        phone = normalize_phone(f["phone"], default_country)
        if not f["phone"]:
            reasons.append("missing_field:phone")
        elif phone is None:
            reasons.append("invalid_phone")
        else:
            owner = seen_phones.get(phone) or existing_phone_owner.get(phone)
            if owner is not None and owner != ext:
                reasons.append("duplicate_phone")
            if phone in dnc_phones:
                reasons.append("on_dnc")

        consent = parse_bool(f["consent"])
        if not f["consent"]:
            reasons.append("missing_field:consent")
        elif consent is not True:
            reasons.append("no_consent")

        tz = resolve_timezone(f["timezone"], f["state"], phone)
        if tz is None and phone is not None:
            reasons.append("timezone_unknown")

        lookup = {**attributes, "state": f["state"]}
        for rule in lead_rules:
            if evaluate(rule, lookup.get(rule.slot) or None) is False:
                reasons.append(rule.reason_code)  # missing or unparseable = pass (ADR-021)

        if ext:
            seen_ids.add(ext)
        if phone and ext:
            seen_phones.setdefault(phone, ext)

        lead = None
        if ext and phone and f["first_name"]:
            lead = LeadRecord(
                tenant_id=tenant_id,
                external_id=ext,
                phone_e164=phone,
                first_name=f["first_name"],
                last_name=f["last_name"],
                state=f["state"] or None,
                timezone=tz,
                consent=consent is True,
                source=source,
                attributes={k: v for k, v in attributes.items() if v},
            )
        status = LeadStatus.REJECTED if reasons else LeadStatus.READY
        out.append(
            ScreenedRow(
                row_number=i + 2,
                check=LeadCheck(
                    external_id=ext or None, row_number=i + 2, status=status, reason_codes=reasons
                ),
                lead=lead,
                fields={**f, "phone_e164": phone or ""},
                raw=dict(row),
            )
        )
    return out
