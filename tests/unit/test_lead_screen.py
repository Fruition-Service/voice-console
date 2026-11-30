import io

import pytest
from openpyxl import Workbook

from voice_orchestrator.connectors.tabular import LeadFileError, read_lead_file
from voice_orchestrator.contracts import LeadStatus, Rule
from voice_orchestrator.gate.lead_screen import normalize_phone, resolve_timezone, screen_rows
from voice_orchestrator.gate.rules import evaluate, parse_int
from voice_orchestrator.tenants import CrmMapping

MAPPING = CrmMapping(
    external_id="Lead ID",
    phone_e164="Phone",
    first_name="First Name",
    last_name="Last Name",
    state="State",
    consent="Consent",
    attributes={"listed_debt": "Debt"},
)
DEBT_RULE = Rule(
    id="d", slot="listed_debt", op="gte", value=7000, reason_code="listed_debt_below_7k"
)


def row(**over: str) -> dict[str, str]:
    base = {
        "Lead ID": "L1",
        "Phone": "(415) 555-2671",
        "First Name": "John",
        "Last Name": "Smith",
        "State": "CA",
        "Consent": "yes",
        "Debt": "$24,000",
    }
    return base | over


def screen(rows: list[dict[str, str]], **kw: object) -> list[list[str]]:
    args: dict[str, object] = {
        "tenant_id": "client-a",
        "mapping": MAPPING,
        "lead_rules": [DEBT_RULE],
        "default_country": "US",
        "dnc_phones": set(),
        "existing_phone_owner": {},
    } | kw
    return [r.check.reason_codes for r in screen_rows(rows, **args)]  # type: ignore[arg-type]


def test_clean_row_is_ready_with_normalized_phone_and_timezone() -> None:
    [r] = screen_rows(
        [row()],
        tenant_id="client-a",
        mapping=MAPPING,
        lead_rules=[DEBT_RULE],
        default_country="US",
        dnc_phones=set(),
        existing_phone_owner={},
    )
    assert r.check.status is LeadStatus.READY
    assert r.lead is not None
    assert r.lead.phone_e164 == "+14155552671"
    assert r.lead.timezone == "America/Los_Angeles"
    assert r.lead.attributes == {"listed_debt": "$24,000"}
    assert r.row_number == 2


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"Phone": "12345"}, "invalid_phone"),
        ({"Phone": ""}, "missing_field:phone"),
        ({"Consent": "no"}, "no_consent"),
        ({"Consent": ""}, "missing_field:consent"),
        ({"Lead ID": ""}, "missing_field:external_id"),
        ({"First Name": ""}, "missing_field:first_name"),
        ({"Debt": "5000"}, "listed_debt_below_7k"),
    ],
)
def test_each_failure_has_a_reason(over: dict[str, str], reason: str) -> None:
    assert reason in screen([row(**over)])[0]


def test_missing_or_unparseable_debt_passes() -> None:
    assert screen([row(Debt="")]) == [[]]
    assert screen([row(Debt="not sure")]) == [[]]


def test_dnc_and_duplicates() -> None:
    assert "on_dnc" in screen([row()], dnc_phones={"+14155552671"})[0]
    dup_in_file = screen([row(), row(**{"Lead ID": "L2"}), row()])
    assert dup_in_file[1] == ["duplicate_phone"]
    assert "duplicate_external_id" in dup_in_file[2]
    # Same phone already stored under another lead ID.
    assert screen([row()], existing_phone_owner={"+14155552671": "OTHER"}) == [["duplicate_phone"]]
    # Re-import of the same lead is not a duplicate.
    assert screen([row()], existing_phone_owner={"+14155552671": "L1"}) == [[]]


def test_state_lead_rule_with_in() -> None:
    rule = Rule(id="s", slot="state", op="in", value=["NJ", "NY"], reason_code="state_out_of_scope")
    assert screen([row(State="ca")], lead_rules=[rule]) == [["state_out_of_scope"]]
    assert screen([row(State="nj")], lead_rules=[rule]) == [[]]


def test_phone_and_timezone_helpers() -> None:
    assert normalize_phone("+91 98765 43210", "US") == "+919876543210"
    assert normalize_phone("1-415-555-2671", "US") == "+14155552671"
    assert normalize_phone("abc", "US") is None
    assert resolve_timezone("Europe/London", "", None) == "Europe/London"
    assert resolve_timezone("Not/AZone", "NY", None) == "America/New_York"


@pytest.mark.parametrize(
    ("text", "num"), [("$12,500", 12500), ("12k", 12000), ("12.5 thousand", 12500), ("x", None)]
)
def test_parse_int(text: str, num: int | None) -> None:
    assert parse_int(text) == num


def test_evaluate_ops() -> None:
    gte = Rule(id="r", slot="s", op="gte", value=7000, reason_code="x")
    assert evaluate(gte, "7000") is True
    assert evaluate(gte, "6999") is False
    assert evaluate(gte, None) is None
    is_true = Rule(id="r", slot="s", op="is_true", reason_code="x")
    assert evaluate(is_true, "yes") is True
    assert evaluate(is_true, False) is False


def test_read_csv_and_xlsx() -> None:
    csv_bytes = "﻿Lead ID,Phone,First Name\nL1,4155552671,John\n,,\n".encode()
    assert read_lead_file("x.csv", csv_bytes) == [
        {"Lead ID": "L1", "Phone": "4155552671", "First Name": "John"}
    ]
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["Lead ID", "Phone", "First Name"])
    ws.append(["L1", 4155552671.0, "John"])
    buf = io.BytesIO()
    wb.save(buf)
    assert read_lead_file("x.xlsx", buf.getvalue()) == [
        {"Lead ID": "L1", "Phone": "4155552671", "First Name": "John"}
    ]


@pytest.mark.parametrize(
    ("name", "data", "msg"),
    [
        ("x.xls", b"", "save the file as .xlsx"),
        ("x.pdf", b"", "unsupported file type"),
        ("x.csv", b"", "empty"),
        ("x.csv", b"A,a\n1,2\n", "duplicate column headers"),
    ],
)
def test_bad_files_rejected(name: str, data: bytes, msg: str) -> None:
    with pytest.raises(LeadFileError, match=msg):
        read_lead_file(name, data)
