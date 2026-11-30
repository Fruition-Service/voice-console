from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from voice_orchestrator.contracts import (
    CallOutcome,
    DecisionEvent,
    DecisionRequest,
    DecisionResponse,
    FlowState,
    ImportReport,
    LeadCheck,
    LeadRecord,
    LeadStatus,
    NextAction,
    Outcome,
    PostCallEvent,
    Rule,
)
from voice_orchestrator.contracts.decision import MAX_UTTERANCE_CHARS

NOW = datetime(2026, 11, 25, tzinfo=UTC)


def _req(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "conversation_id": "conv_1",
        "tenant_id": "client-a",
        "pack_id": "client-a-qualifier",
        "pack_version": "0.1.0",
        "event": "answer",
        "slot": "total_unsecured_debt_usd",
        "value": "about 24 thousand",
        "caller_utterance": "around twenty four thousand",
    }
    return base | over


def test_decision_request_parses_elevenlabs_payload_and_ignores_extras() -> None:
    r = DecisionRequest.model_validate(_req(system__agent_id="agent_x", lead_id=""))
    assert r.event is DecisionEvent.ANSWER
    assert r.lead_id is None


def test_decision_request_truncates_long_utterance() -> None:
    r = DecisionRequest.model_validate(_req(caller_utterance="x" * 2000))
    assert len(r.caller_utterance) == MAX_UTTERANCE_CHARS


def test_decision_request_rejects_unknown_event_and_has_no_state_field() -> None:
    with pytest.raises(ValidationError):
        DecisionRequest.model_validate(_req(event="skip_to_transfer"))
    assert "current_state" not in DecisionRequest.model_fields


def test_decision_response_limits() -> None:
    ok = DecisionResponse(
        decision_id="d1",
        state="card_count",
        intent="answer",
        instructions="Ask how many cards.",
        allowed_next_actions=[NextAction.ASK],
    )
    assert not ok.is_fallback
    with pytest.raises(ValidationError):
        DecisionResponse(
            decision_id="d1",
            state="s",
            intent="i",
            instructions="x" * 301,
            allowed_next_actions=[NextAction.ASK],
        )
    with pytest.raises(ValidationError):
        DecisionResponse(
            decision_id="d1", state="s", intent="i", instructions="ok", allowed_next_actions=[]
        )


@pytest.mark.parametrize("phone", ["+14155550123", "+919876543210"])
def test_lead_accepts_e164(phone: str) -> None:
    lead = LeadRecord(
        tenant_id="t", external_id="1", phone_e164=phone, first_name="John", consent=True
    )
    assert lead.phone_e164 == phone


@pytest.mark.parametrize("phone", ["4155550123", "+0123456789", "+1 415 555 0123", "+1"])
def test_lead_rejects_non_e164(phone: str) -> None:
    with pytest.raises(ValidationError):
        LeadRecord(tenant_id="t", external_id="1", phone_e164=phone, first_name="J", consent=True)


def test_owned_models_forbid_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        LeadRecord.model_validate(
            {
                "tenant_id": "t",
                "external_id": "1",
                "phone_e164": "+14155550123",
                "first_name": "J",
                "consent": True,
                "ssn": "nope",
            }
        )


def test_import_report_and_outcome() -> None:
    report = ImportReport(
        import_id="imp_1",
        tenant_id="client-a",
        source="upload:leads.xlsx",
        total=3,
        ready=1,
        rejected=2,
        rejected_by_reason={"invalid_phone": 1, "no_consent": 1},
        checks=[LeadCheck(row_number=2, status=LeadStatus.REJECTED, reason_codes=["no_consent"])],
        created_at=NOW,
    )
    assert report.rejected_by_reason["invalid_phone"] == 1
    out = CallOutcome(
        tenant_id="client-a",
        conversation_id="conv_1",
        outcome=Outcome.TRANSFERRED,
        qualified=True,
        fields={"program_payment_usd": 480},
        ended_at=NOW,
    )
    assert out.outcome == "transferred"


@pytest.mark.parametrize(
    ("op", "value"),
    [("gte", None), ("gte", True), ("is_true", 1), ("in", []), ("in", "NJ"), ("eq", None)],
)
def test_rule_value_must_match_op(op: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        Rule.model_validate({"id": "r", "slot": "s", "op": op, "value": value, "reason_code": "x"})


def test_rule_unknown_op_rejected() -> None:
    with pytest.raises(ValidationError):
        Rule.model_validate({"id": "r", "slot": "s", "op": "gt", "value": 1, "reason_code": "x"})


def test_flow_state_slot_consistency() -> None:
    with pytest.raises(ValidationError):
        FlowState(id="a", ask="q", slot="x")
    with pytest.raises(ValidationError):
        FlowState(id="a", ask="q", slot="x", slot_type="enum")


def test_post_call_event_parses_and_keeps_raw() -> None:
    payload = {
        "conversation_id": "conv_1",
        "agent_id": "agent_1",
        "status": "done",
        "started_at": "2026-11-25T10:00:00Z",
        "duration_secs": 95,
        "transcript": [
            {"role": "agent", "text": "Hi", "time_in_call_secs": 0.0, "extra": 1},
            {"role": "user", "text": "Hello", "time_in_call_secs": 1.5},
        ],
        "data_collection": {"total_unsecured_debt_usd": 24000, "employment": "employed"},
        "evaluation": {"dnc_respected": "success"},
        "dynamic_variables": {"tenant_id": "client-a"},
        "raw": {"anything": ["kept"]},
        "unknown_top_level": True,
    }
    ev = PostCallEvent.model_validate(payload)
    assert ev.transcript[1].role == "user"
    assert ev.raw == {"anything": ["kept"]}
