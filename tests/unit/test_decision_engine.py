"""Acceptance tests 1-3 of docs/specs/client-a-qualifier.md against the real Client A pack."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from voice_orchestrator.compiler.loader import load_pack
from voice_orchestrator.contracts import (
    CallState,
    DecisionEvent,
    DecisionRequest,
    NextAction,
    Outcome,
)
from voice_orchestrator.decision.classify import keyword_category
from voice_orchestrator.decision.engine import Decision, decide, fallback_response, new_call_state
from voice_orchestrator.decision.parse import parse_amount, parse_choice, parse_yes_no

PACK_DIR = Path(__file__).resolve().parents[2] / "packs" / "client-a" / "qualifier"
PACK, RULES = load_pack(PACK_DIR)
NOW = datetime(2026, 11, 25, tzinfo=UTC)
VARS = {"company_name": "Debt Relief Center"}


def req(event: str = "answer", value: str | None = None, **kw: str | None) -> DecisionRequest:
    return DecisionRequest(
        conversation_id="conv-1",
        tenant_id="client-a",
        pack_id=PACK.meta.id,
        pack_version=PACK.meta.version,
        event=DecisionEvent(event),
        value=value,
        **kw,  # type: ignore[arg-type]
    )


def start() -> CallState:
    return new_call_state(PACK, req(), NOW)


def step(state: CallState, r: DecisionRequest, category: str | None = None) -> Decision:
    return decide(
        PACK, RULES, state, r, category=category, variables=VARS, decision_id="d", now=NOW
    )


def run(answers: list[str]) -> Decision:
    state = start()
    d: Decision | None = None
    for a in answers:
        d = step(state, req(value=a))
        state = d.state
    assert d is not None
    return d


QUALIFIED = ["yes", "24000", "4", "yes", "650", "yes", "employed"]


def test_qualified_path_transfers_with_transfer_line() -> None:
    d = run(QUALIFIED)
    assert d.state.outcome is Outcome.TRANSFERRED
    assert d.state.qualified is True
    assert d.response.allowed_next_actions == [NextAction.TRANSFER]
    assert d.response.approved_line == PACK.lines.transfer
    assert d.lead_effect == "done"
    assert d.state.slots["program_payment_usd"] == 480
    assert d.state.slots["employment"] == "employed"


@pytest.mark.parametrize(
    ("debt", "payment"), [(7000, 250), (15000, 300), (24000, 480), (100000, 2000)]
)
def test_program_payment(debt: int, payment: int) -> None:
    d = run(["yes", str(debt), "3", "yes", "500"])
    assert d.state.state == "program_payment"
    assert d.state.slots["program_payment_usd"] == payment
    assert f"{payment:,} dollars" in d.response.instructions


def test_not_decision_maker_ends_immediately() -> None:
    d = run(["no"])
    assert d.state.disqualify_reason == "not_decision_maker"
    assert d.state.outcome is Outcome.NOT_QUALIFIED
    assert d.response.allowed_next_actions == [NextAction.END_CALL]
    assert d.response.approved_line == PACK.lines.close["not_decision_maker"]


@pytest.mark.parametrize(
    ("answers", "reason"),
    [
        (["yes", "5000", "4000"], "debt_below_7k"),
        (["yes", "24000", "4", "no", "no"], "refused_card_closure"),
        (["yes", "15000", "3", "yes", "400", "no", "no"], "refused_affordability"),
    ],
)
def test_disqualify_after_one_educate(answers: list[str], reason: str) -> None:
    before = run(answers[:-1])
    assert before.response.intent == "educate"
    assert before.state.outcome is None
    d = run(answers)
    assert d.state.disqualify_reason == reason
    assert d.state.outcome is Outcome.NOT_QUALIFIED
    assert d.response.approved_line == PACK.lines.close[reason]


def test_educate_then_pass_continues() -> None:
    d = run(["yes", "5000", "9000"])
    assert d.state.state == "card_count"
    assert d.state.slots["total_unsecured_debt_usd"] == 9000


def test_never_advances_past_failed_rule() -> None:
    d = run(["yes", "5000"])
    assert d.state.state == "total_debt"
    d = run(["yes", "5000", "4000"])
    assert d.state.state == "total_debt"
    # A further answer after the ending changes nothing.
    again = step(d.state, req(value="50000"))
    assert again.state.outcome is Outcome.NOT_QUALIFIED
    assert again.state.slots["total_unsecured_debt_usd"] == 4000
    assert again.response.intent == "already_ended"


def test_agent_cannot_skip_a_step() -> None:
    state = start()
    d = step(state, req(value="24000", slot="total_unsecured_debt_usd"))
    assert d.state.state == "decision_maker"
    assert d.response.intent == "out_of_order"
    assert "total_unsecured_debt_usd" not in d.state.slots


def test_unclear_answer_reasks() -> None:
    d = step(start(), req(value="hmm let me think"))
    assert d.state.state == "decision_maker"
    assert d.response.intent == "unclear"


@pytest.mark.parametrize("prefix", [[], ["yes"], ["yes", "24000", "4"], QUALIFIED[:-1]])
def test_dnc_at_any_state_ends_and_marks_lead(prefix: list[str]) -> None:
    state = run(prefix).state if prefix else start()
    d = step(state, req("dnc_request", caller_utterance="stop calling me"))
    assert d.state.outcome is Outcome.DNC
    assert d.lead_effect == "dnc"
    assert d.response.approved_line == PACK.lines.dnc
    assert d.response.allowed_next_actions == [NextAction.END_CALL]
    assert d.state.slots["dnc_requested"] is True


def test_dnc_as_objection_category() -> None:
    d = step(start(), req("objection", caller_utterance="take me off your list"), "do_not_call")
    assert d.state.outcome is Outcome.DNC


def test_objection_with_approved_line_then_back_to_step() -> None:
    state = run(["yes"]).state
    d = step(state, req("objection", caller_utterance="is this a scam?"), "is_this_a_scam")
    assert d.response.approved_line == PACK.lines.objections["is_this_a_scam"]
    assert d.response.allowed_next_actions == [NextAction.ANSWER, NextAction.ASK]
    assert d.state.state == "total_debt"
    assert d.state.objections == ["is_this_a_scam"]


def test_objection_line_is_rendered() -> None:
    d = step(start(), req("question", caller_utterance="who is this?"), "who_are_you")
    assert d.response.approved_line is not None
    assert "Debt Relief Center" in d.response.approved_line
    assert "{{" not in d.response.approved_line


def test_unknown_objection_has_no_line() -> None:
    d = step(start(), req("question", caller_utterance="what's the weather"), "other")
    assert d.response.approved_line is None
    assert d.state.outcome is None


def test_not_interested_without_line_ends() -> None:
    d = step(start(), req("objection", caller_utterance="not interested"), "not_interested")
    assert d.state.outcome is Outcome.NOT_INTERESTED


def test_callback_and_wrong_person() -> None:
    d = step(start(), req("callback_request", value="tomorrow 3pm"))
    assert d.state.outcome is Outcome.CALLBACK
    assert d.state.slots["callback_at"] == "tomorrow 3pm"
    assert NextAction.BOOK_CALLBACK in d.response.allowed_next_actions
    d = step(start(), req("wrong_person"))
    assert d.state.outcome is Outcome.WRONG_PERSON
    assert d.response.approved_line == PACK.lines.wrong_person


def test_input_state_is_not_mutated() -> None:
    state = start()
    step(state, req(value="yes"))
    assert state.state == "decision_maker"
    assert state.slots == {}


def test_fallback_response() -> None:
    r = fallback_response(PACK, "total_debt", "d")
    assert r.is_fallback
    assert r.approved_line == PACK.lines.fallback
    assert r.allowed_next_actions == [NextAction.END_CALL]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("24000", 24000),
        ("$24,000", 24000),
        ("about 24 thousand", 24000),
        ("24k", 24000),
        ("twenty-four thousand", 24000),
        ("around twenty four thousand dollars", 24000),
        ("six hundred fifty", 650),
        ("a hundred thousand", 100000),
        ("12.5k", 12500),
        ("not sure", None),
        ("", None),
    ],
)
def test_parse_amount(text: str, expected: int | None) -> None:
    assert parse_amount(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("yes", True), ("Yeah, that's me", True), ("sure.", True), ("no", False),
     ("nope", False), ("not really", False), ("maybe", None)],
)  # fmt: skip
def test_parse_yes_no(text: str, expected: bool | None) -> None:
    assert parse_yes_no(text) is expected


def test_parse_choice() -> None:
    values = ["employed", "self_employed", "retired", "unemployed", "other"]
    assert parse_choice("Self employed", values) == "self_employed"
    assert parse_choice("I'm retired", values) == "retired"
    assert parse_choice("unemployed right now", values) == "unemployed"
    assert parse_choice("student", values) == "other"


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("Please stop calling me", "do_not_call"),
        ("how did you get my number?", "how_got_my_info"),
        ("is this some kind of scam", "is_this_a_scam"),
        ("are you a robot?", "are_you_human"),
        ("what are the fees", "cost_fees"),
        ("I feel fine", None),
        ("will this hurt my credit score", "credit_score"),
        ("can you call me back tomorrow", "call_me_later"),
        ("who is this?", "who_are_you"),
        ("I'm not interested", "not_interested"),
    ],
)
def test_keyword_category(text: str, category: str | None) -> None:
    assert keyword_category(text, PACK.classifier) == category


def test_core_categories_need_no_pack() -> None:
    assert keyword_category("please stop calling me") == "do_not_call"
    assert keyword_category("wrong number mate") == "wrong_person"
    assert keyword_category("how did you get my number") is None  # pack category
