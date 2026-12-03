"""Tenancy v2 (docs/specs/tenancy-v2.md): pack schema v2, handoff paths, lead sources, markets."""

import csv
import shutil
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml
from pydantic import ValidationError

from voice_orchestrator.compiler.loader import load_pack
from voice_orchestrator.contracts import (
    CONTRACTS_VERSION,
    HANDOFF_STATE,
    BookToolRequest,
    CallState,
    Category,
    DecisionEvent,
    DecisionRequest,
    Invitee,
    NextAction,
    Outcome,
    Slot,
)
from voice_orchestrator.decision.classify import groq_prompt, keyword_category
from voice_orchestrator.decision.engine import Decision, decide, new_call_state
from voice_orchestrator.gate.lead_screen import screen_rows
from voice_orchestrator.markets import dial_blockers, load_market
from voice_orchestrator.tenants import LeadPolicy, TenantConfig, load_tenant

ROOT = Path(__file__).resolve().parents[2]
FRUITION_DIR = ROOT / "packs" / "fruition" / "sales"
PACK, RULES = load_pack(FRUITION_DIR)
NOW = datetime(2026, 12, 2, tzinfo=UTC)
VARS = {"company_name": "Fruition"}
QUALIFIED = ["yes", "120", "spreadsheets", "too many spreadsheets", "this quarter"]


def req(event: str = "answer", value: str | None = None, **kw: str | None) -> DecisionRequest:
    return DecisionRequest(
        conversation_id="conv-f",
        tenant_id="fruition",
        pack_id=PACK.meta.id,
        pack_version=PACK.meta.version,
        event=DecisionEvent(event),
        value=value,
        **kw,  # type: ignore[arg-type]
    )


def step(state: CallState, r: DecisionRequest, category: str | None = None) -> Decision:
    return decide(
        PACK, RULES, state, r, category=category, variables=VARS, decision_id="d", now=NOW
    )


def qualify(lead_source: str | None = None) -> Decision:
    state = new_call_state(PACK, req(), NOW, lead_source=lead_source)
    d: Decision | None = None
    for a in QUALIFIED:
        d = step(state, req(value=a))
        state = d.state
    assert d is not None
    return d


# ---- pack schema v2 ---------------------------------------------------------------------------


def test_contracts_version_bumped() -> None:
    assert CONTRACTS_VERSION == "2.0.0"


def test_fruition_pack_loads_with_handoff_paths() -> None:
    assert PACK.meta.schema_version == 2
    assert PACK.on_qualified == ["transfer", "book_meeting", "follow_up"]
    assert PACK.persona.handoff_role == "Nikhil"
    assert "how_got_my_info" in PACK.classifier.labels
    assert PACK.classifier.labels[:2] == ("do_not_call", "wrong_person")
    assert PACK.classifier.labels[-1] == "other"


def _copy(tmp_path: Path) -> Path:
    dst = tmp_path / "pack"
    shutil.copytree(FRUITION_DIR, dst)
    return dst


def _edit(path: Path, fn: object) -> None:
    data = yaml.safe_load(path.read_text())
    fn(data)  # type: ignore[operator]
    path.write_text(yaml.safe_dump(data))


def test_v1_pack_is_rejected(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    _edit(d / "pack.yaml", lambda p: p["meta"].pop("schema_version"))
    with pytest.raises(ValidationError, match="schema_version"):
        load_pack(d)


def test_book_meeting_path_needs_its_line(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    _edit(d / "lines.yaml", lambda p: p.pop("book_meeting"))
    with pytest.raises(ValidationError, match=r"lines\.book_meeting"):
        load_pack(d)


def test_core_category_cannot_be_redeclared() -> None:
    with pytest.raises(ValidationError, match="built in"):
        Category(id="do_not_call", phrases=["stop"])
    with pytest.raises(ValidationError, match="snake_case"):
        Category(id="Bad-Id")


def test_pack_categories_and_groq_prompt() -> None:
    assert keyword_category("we already work with another agency", PACK.classifier) == (
        "already_have_vendor"
    )
    assert keyword_category("sorry I'm in a meeting", PACK.classifier) == "call_me_later"
    # core still wins over a pack phrase in the same sentence
    assert keyword_category("no budget, and stop calling me", PACK.classifier) == "do_not_call"
    prompt = groq_prompt(PACK.classifier)
    assert "B2B sales call" in prompt
    assert "no_budget (no money for this now)" in prompt
    assert "debt" not in prompt


# ---- handoff sequence -------------------------------------------------------------------------


def test_qualified_starts_with_transfer() -> None:
    d = qualify()
    assert d.state.qualified is True
    assert d.state.handoff_path == "transfer"
    assert d.state.outcome is Outcome.TRANSFERRED
    assert d.response.allowed_next_actions == [NextAction.TRANSFER]
    assert d.response.approved_line is not None and "Nikhil" in d.response.approved_line


def test_failed_transfer_offers_meeting_then_booked() -> None:
    d = qualify()
    d = step(d.state, req("handoff", "failed"))
    assert d.state.outcome is None
    assert d.state.state == HANDOFF_STATE
    assert d.state.handoff_path == "book_meeting"
    assert d.response.allowed_next_actions == [NextAction.BOOK_MEETING, NextAction.END_CALL]
    assert d.response.approved_line == PACK.lines.book_meeting
    assert d.response.intent == "transfer_failed"

    # an objection while offering times goes back to the offer, not to a flow question
    o = step(d.state, req("question", caller_utterance="how much is it"), category="pricing")
    assert o.response.approved_line == PACK.lines.objections["pricing"]
    assert "offering meeting times" in o.response.instructions

    booked = step(o.state, req("handoff", "meeting_booked"))
    assert booked.state.outcome is Outcome.MEETING_BOOKED
    assert booked.response.approved_line == PACK.lines.close["meeting_booked"]
    assert booked.lead_effect == "done"
    # repeated events after the ending change nothing
    again = step(booked.state, req("answer", "yes"))
    assert again.response.intent == "already_ended"
    assert again.state.outcome is Outcome.MEETING_BOOKED


def test_declined_meeting_becomes_follow_up() -> None:
    d = step(qualify().state, req("handoff", "failed"))
    d = step(d.state, req("handoff", "declined"))
    assert d.state.outcome is Outcome.FOLLOW_UP
    assert d.response.allowed_next_actions == [NextAction.CREATE_FOLLOWUP, NextAction.END_CALL]
    assert d.response.approved_line == PACK.lines.close["follow_up"]


def test_ready_to_end_after_qualifying_is_follow_up() -> None:
    d = step(qualify().state, req("handoff", "failed"))
    d = step(d.state, req("ready_to_end"))
    assert d.state.outcome is Outcome.FOLLOW_UP


def test_handoff_before_qualifying_is_refused() -> None:
    state = new_call_state(PACK, req(), NOW)
    d = step(state, req("handoff", "meeting_booked"))
    assert d.state.outcome is None
    assert d.response.intent == "not_qualified_yet"


def test_disqualified_by_timeline_after_educate() -> None:
    state = new_call_state(PACK, req(), NOW)
    for a in [*QUALIFIED[:-1], "no plans", "no plans"]:
        d = step(state, req(value=a))
        state = d.state
    assert d.state.outcome is Outcome.NOT_QUALIFIED
    assert d.state.disqualify_reason == "no_timeline"


# ---- lead sources -----------------------------------------------------------------------------


def test_how_got_my_info_uses_lead_source_line() -> None:
    state = new_call_state(PACK, req(), NOW, lead_source="referral")
    asked = req("question", caller_utterance="where did you get my number")
    d = step(state, asked, "how_got_my_info")
    assert d.response.approved_line == PACK.lines.lead_sources["referral"]
    unknown = new_call_state(PACK, req(), NOW)
    d = step(unknown, req("question"), "how_got_my_info")
    assert d.response.approved_line == PACK.lines.objections["how_got_my_info"]


def test_unanswered_objection_names_the_handoff_role() -> None:
    state = new_call_state(PACK, req(), NOW)
    d = step(state, req("question", caller_utterance="do you do SAP?"), "other")
    assert "Nikhil can cover it" in d.response.instructions


# ---- tenants ----------------------------------------------------------------------------------


def test_tenants_load_with_lifecycle() -> None:
    fruition = load_tenant(ROOT / "tenants", "fruition")
    demo = load_tenant(ROOT / "tenants", "client-a")
    assert not fruition.is_demo and demo.is_demo
    assert fruition.markets == ["AU", "NZ"]
    [nikhil] = fruition.salespeople
    assert nikhil.transfer is not None and nikhil.transfer.type == "connect_queue"
    assert nikhil.booking is not None and nikhil.booking.provider == "calcom"
    assert fruition.lead_policy.require_source
    assert set(PACK.lines.lead_sources) == set(fruition.lead_policy.sources)


def test_require_source_needs_a_source_column() -> None:
    data = yaml.safe_load((ROOT / "tenants" / "fruition" / "tenant.yaml").read_text())
    data["connectors"]["crm"]["mapping"].pop("source")
    with pytest.raises(ValidationError, match=r"mapping\.source"):
        TenantConfig.model_validate(data)


def test_phone_transfer_target_must_be_e164() -> None:
    data = yaml.safe_load((ROOT / "tenants" / "fruition" / "tenant.yaml").read_text())
    data["salespeople"][0]["transfer"] = {"type": "phone", "phone_e164": "0412 345 678"}
    with pytest.raises(ValidationError, match=r"E\.164"):
        TenantConfig.model_validate(data)


def test_fake_leads_screen_by_source() -> None:
    tenant = load_tenant(ROOT / "tenants", "fruition")
    path = ROOT / "tenants" / "fruition" / "samples" / "leads-fake.csv"
    with path.open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    screened = screen_rows(
        rows,
        tenant_id="fruition",
        mapping=tenant.crm.mapping,
        lead_rules=RULES.lead_rules,
        default_country=tenant.default_country,
        dnc_phones=set(),
        existing_phone_owner={},
        lead_policy=tenant.lead_policy,
    )
    by_id = {s.check.external_id: s for s in screened}
    assert "missing_field:source" in by_id["FAKE-008"].check.reason_codes
    assert "unknown_source" in by_id["FAKE-009"].check.reason_codes
    assert "listed_too_small" in by_id["FAKE-005"].check.reason_codes  # 18 employees
    ok = by_id["FAKE-001"]
    assert ok.check.reason_codes == []
    assert ok.lead is not None and ok.lead.source == "referral"
    assert ok.lead.attributes["source"] == "referral"
    assert ok.lead.phone_e164.startswith("+61")


def test_source_optional_without_policy() -> None:
    policy = LeadPolicy()
    assert not policy.require_source


# ---- markets ----------------------------------------------------------------------------------


@pytest.mark.parametrize("code", ["AU", "NZ", "SG", "IN", "AE", "GB"])
def test_market_profiles_load(code: str) -> None:
    profile = load_market(ROOT / "markets", code)
    assert profile.code == code
    assert profile.status in ("draft", "blocked")  # nothing approved without a review


def test_dial_window() -> None:
    au = load_market(ROOT / "markets", "AU")
    approved = au.model_copy(update={"status": "approved"})
    syd = ZoneInfo("Australia/Sydney")
    tue_10 = datetime(2026, 12, 8, 10, tzinfo=syd)
    assert dial_blockers(approved, tue_10) == []
    assert dial_blockers(au, tue_10) == ["market_draft"]
    assert dial_blockers(approved, datetime(2026, 12, 8, 20, tzinfo=syd)) == [
        "outside_calling_hours"
    ]
    assert dial_blockers(approved, datetime(2026, 12, 12, 16, tzinfo=syd)) == []  # Saturday
    assert dial_blockers(approved, datetime(2026, 12, 13, 11, tzinfo=syd)) == ["no_calls_today"]
    assert dial_blockers(approved, tue_10, is_public_holiday=True) == ["public_holiday"]
    with pytest.raises(ValueError, match="timezone-aware"):
        dial_blockers(approved, datetime(2026, 12, 8, 10))


# ---- frozen booking contract ------------------------------------------------------------------


def test_booking_contract_validation() -> None:
    start = datetime(2026, 12, 9, 0, tzinfo=UTC)
    with pytest.raises(ValidationError, match="after start"):
        Slot(start=start, end=start)
    with pytest.raises(ValidationError, match="email"):
        Invitee(name="Olivia", email="not-an-email", timezone="Australia/Sydney")
    tool = BookToolRequest.model_validate(
        {
            "conversation_id": "c",
            "tenant_id": "fruition",
            "pack_id": "fruition-sales",
            "slot_start": "2026-12-09T00:00:00Z",
            "invitee_name": "Olivia",
            "invitee_email": " Olivia@Example.com ",
            "extra_from_elevenlabs": 1,
        }
    )
    assert tool.invitee_email == "olivia@example.com"
    with pytest.raises(ValidationError):
        Slot(start=datetime(2026, 12, 9), end=datetime(2026, 12, 9, 1))  # naive times


# ---- review fixes -----------------------------------------------------------------------------


def test_handoff_event_cannot_reopen_a_final_outcome() -> None:
    d = step(qualify().state, req("handoff", "failed"))  # now offering a meeting
    dnc = step(d.state, req("objection", caller_utterance="stop calling me"), "do_not_call")
    assert dnc.state.outcome is Outcome.DNC
    for value in ("transferred", "meeting_booked", "failed", "declined", "???"):
        late = step(dnc.state, req("handoff", value))
        assert late.state.outcome is Outcome.DNC
        assert late.response.allowed_next_actions == [NextAction.END_CALL]


def test_handoff_result_must_be_an_offered_path() -> None:
    pack = PACK.model_copy(update={"on_qualified": ["book_meeting", "follow_up"]})
    state = new_call_state(pack, req(), NOW)
    for a in QUALIFIED:
        state = decide(pack, RULES, state, req(value=a), category=None, variables=VARS,
                       decision_id="d", now=NOW).state  # fmt: skip
    assert state.handoff_path == "book_meeting" and state.outcome is None
    d = decide(pack, RULES, state, req("handoff", "transferred"), category=None, variables=VARS,
               decision_id="d", now=NOW)  # fmt: skip
    assert d.state.outcome is None
    assert d.response.allowed_next_actions == [NextAction.BOOK_MEETING, NextAction.END_CALL]


def test_demo_pack_failed_transfer_uses_follow_up_line() -> None:
    demo_pack, demo_rules = load_pack(ROOT / "packs" / "client-a" / "qualifier")
    demo_req = DecisionRequest(
        conversation_id="c", tenant_id="client-a", pack_id=demo_pack.meta.id,
        pack_version=demo_pack.meta.version, event=DecisionEvent.ANSWER,
    )  # fmt: skip
    state = new_call_state(demo_pack, demo_req, NOW)
    for a in ["yes", "24000", "4", "yes", "650", "yes", "employed"]:
        state = decide(demo_pack, demo_rules, state, demo_req.model_copy(update={"value": a}),
                       category=None, variables={}, decision_id="d", now=NOW).state  # fmt: skip
    assert state.outcome is Outcome.TRANSFERRED
    failed = demo_req.model_copy(update={"event": DecisionEvent.HANDOFF, "value": "failed"})
    d = decide(demo_pack, demo_rules, state, failed, category=None, variables={},
               decision_id="d", now=NOW)  # fmt: skip
    assert d.state.outcome is Outcome.FOLLOW_UP
    assert d.response.approved_line == demo_pack.lines.close["follow_up"]
    assert d.response.approved_line != demo_pack.lines.fallback
    junk = demo_req.model_copy(update={"event": DecisionEvent.HANDOFF, "value": ""})
    again = decide(demo_pack, demo_rules, d.state, junk, category=None, variables={},
                   decision_id="d", now=NOW)  # fmt: skip
    assert again.state.outcome is Outcome.FOLLOW_UP
    assert again.response.allowed_next_actions == [NextAction.END_CALL]


def test_lead_policy_source_ids_lowercase() -> None:
    with pytest.raises(ValidationError, match="lowercase"):
        LeadPolicy(sources={"Referral": {"label": "x", "basis": "referral"}})  # type: ignore[dict-item]
