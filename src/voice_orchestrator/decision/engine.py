"""The call-time rules engine behind decide_next_step (docs/specs/decision-engine.md).

Pure and synchronous: (pack, rules, call state, request, category) -> (new state, response).
No I/O, no model calls; the service around it handles Redis, Groq and the deadline.

Server state is the truth: the agent can only answer the step we are on. Thresholds are judged
by rules.yaml in code, never by an LLM, and a failed rule can never be skipped.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, assert_never

from voice_orchestrator.contracts import (
    HANDOFF_STATE,
    CallState,
    DecisionEvent,
    DecisionRequest,
    DecisionResponse,
    FlowState,
    HandoffPath,
    NextAction,
    Outcome,
    Pack,
    Rule,
    RuleSet,
)
from voice_orchestrator.contracts._base import SlotValue
from voice_orchestrator.contracts.decision import MAX_INSTRUCTIONS_CHARS
from voice_orchestrator.decision.parse import parse_slot
from voice_orchestrator.gate.rules import evaluate

LeadEffect = Literal["dnc", "done"]

_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


@dataclass(frozen=True)
class Decision:
    state: CallState
    response: DecisionResponse
    lead_effect: LeadEffect | None = None


def new_call_state(
    pack: Pack, req: DecisionRequest, now: datetime, *, lead_source: str | None = None
) -> CallState:
    return CallState(
        conversation_id=req.conversation_id,
        tenant_id=req.tenant_id,
        lead_id=req.lead_id,
        pack_id=pack.meta.id,
        pack_version=pack.meta.version,
        state=pack.flow[0].id,
        lead_source=lead_source,
        started_at=now,
        updated_at=now,
    )


def render(text: str, variables: Mapping[str, SlotValue]) -> str:
    """Fill {{name}} from known values; unknown names stay as written."""

    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in variables:
            return m.group(0)
        value = variables[key]
        if isinstance(value, int) and not isinstance(value, bool):
            return f"{value:,}"
        return str(value)

    return _VAR_RE.sub(sub, text)


def compute(rules: RuleSet, slots: Mapping[str, SlotValue]) -> dict[str, SlotValue]:
    out: dict[str, SlotValue] = {}
    for c in rules.computed:
        base = slots.get(c.of_slot)
        if isinstance(base, int) and not isinstance(base, bool):
            out[c.id] = max(c.floor, round(base * c.percent / 100))
    return out


def decide(
    pack: Pack,
    rules: RuleSet,
    state: CallState,
    req: DecisionRequest,
    *,
    category: str | None,
    variables: Mapping[str, str],
    decision_id: str,
    now: datetime,
) -> Decision:
    ctx = _Ctx(pack, rules, state.model_copy(deep=True), variables, decision_id, now)
    return ctx.run(req, category)


class _Ctx:
    def __init__(
        self,
        pack: Pack,
        rules: RuleSet,
        state: CallState,
        variables: Mapping[str, str],
        decision_id: str,
        now: datetime,
    ) -> None:
        self.pack = pack
        self.rules = rules
        self.s = state
        self.variables = variables
        self.decision_id = decision_id
        self.now = now
        self.steps = {f.id: f for f in pack.flow}

    # ---- entry -----------------------------------------------------------------------------

    def run(self, req: DecisionRequest, category: str | None) -> Decision:
        self.s.updated_at = self.now
        if req.event is DecisionEvent.DNC_REQUEST or category == "do_not_call":
            return self._dnc(req)
        if req.event is DecisionEvent.HANDOFF:
            return self._handoff_result(req)
        if self.s.outcome is not None:
            return self._terminal(intent="already_ended")
        if self.s.state == HANDOFF_STATE and req.event is DecisionEvent.ANSWER:
            return self._offer(self._path(), intent="handoff_pending")
        match req.event:
            case DecisionEvent.ANSWER:
                return self._answer(req)
            case DecisionEvent.OBJECTION | DecisionEvent.QUESTION:
                return self._objection(req, category or "other")
            case DecisionEvent.WRONG_PERSON:
                return self._end(Outcome.WRONG_PERSON, self.pack.lines.wrong_person, None)
            case DecisionEvent.CALLBACK_REQUEST:
                return self._callback(req)
            case DecisionEvent.READY_TO_END:
                if self.s.qualified:
                    return self._follow_up()
                return self._end(Outcome.NOT_INTERESTED, self._close("not_interested"), None)
            case DecisionEvent.HANDOFF:  # handled above; kept for exhaustiveness
                return self._handoff_result(req)
            case _:
                assert_never(req.event)

    # ---- events ----------------------------------------------------------------------------

    def _answer(self, req: DecisionRequest) -> Decision:
        step = self.steps[self.s.state]
        if step.slot is None:  # a step with nothing to collect just moves on
            return self._advance(step)
        if req.slot is not None and req.slot != step.slot:
            return self._ask(
                step,
                intent="out_of_order",
                lead=f"We are still on {step.slot}; that answer was not recorded. ",
            )
        value = parse_slot(step, req.value if req.value is not None else req.caller_utterance)
        if value is None:
            return self._ask(step, intent="unclear", lead="No clear answer yet. Ask again simply: ")
        self.s.slots[step.slot] = value
        self.s.slots.update(compute(self.rules, self.s.slots))

        rule = self._rule_for(step.slot)
        if rule is None or evaluate(rule, value) is not False:
            return self._advance(step)
        return self._failed(step, rule)

    def _failed(self, step: FlowState, rule: Rule) -> Decision:
        used = self.s.educate_attempts.get(rule.id, 0)
        if used < rule.educate_attempts:
            self.s.educate_attempts[rule.id] = used + 1
            return self._respond(
                intent="educate",
                instructions=(
                    "That answer does not qualify yet. Explain once, briefly and without "
                    f"pressure, why it matters, then ask again: {self._ask_text(step)}"
                ),
                approved_line=self._line(self.pack.lines.objections.get(step.id)),
                actions=[NextAction.ASK],
            )
        self.s.qualified = False
        self.s.disqualify_reason = rule.reason_code
        return self._end(Outcome.NOT_QUALIFIED, self._close(rule.reason_code), "done")

    def _advance(self, step: FlowState) -> Decision:
        if step.next is None:
            self.s.qualified = True
            return self._offer(self.pack.on_qualified[0], intent="qualified")
        nxt = self.steps[step.next]
        self.s.state = nxt.id
        return self._ask(nxt, intent="answer")

    # ---- handoff (pack.on_qualified) -------------------------------------------------------

    def _path(self) -> HandoffPath:
        current = self.s.handoff_path
        for path in self.pack.on_qualified:
            if path == current:
                return path
        return self.pack.on_qualified[0]

    def _offer(self, path: HandoffPath, *, intent: str) -> Decision:
        """Put the qualified caller on one handoff path and tell the agent what to do."""
        self.s.handoff_path = path
        if path == "transfer":
            # Optimistic, as in v1: a failed transfer reported via `handoff` reopens the call.
            self.s.outcome = Outcome.TRANSFERRED
            return self._respond(
                intent=intent,
                instructions="Qualified. Say the approved line word for word, then transfer.",
                approved_line=self._line(self.pack.lines.transfer),
                actions=[NextAction.TRANSFER],
                lead_effect="done",
            )
        if path == "book_meeting":
            self.s.outcome = None
            self.s.state = HANDOFF_STATE
            return self._respond(
                intent=intent,
                instructions=(
                    "Say the approved line word for word, then offer meeting times using the "
                    "booking tools. Report the result with event handoff."
                ),
                approved_line=self._line(self.pack.lines.book_meeting),
                actions=[NextAction.BOOK_MEETING, NextAction.END_CALL],
            )
        return self._follow_up(intent=intent)

    def _follow_up(self, *, intent: str = "follow_up") -> Decision:
        self.s.handoff_path = "follow_up"
        self.s.outcome = Outcome.FOLLOW_UP
        return self._respond(
            intent=intent,
            instructions="Say the approved line word for word, then end the call.",
            approved_line=self._line(self._close("follow_up")),
            actions=[NextAction.CREATE_FOLLOWUP, NextAction.END_CALL],
            lead_effect="done",
        )

    def _handoff_result(self, req: DecisionRequest) -> Decision:
        # Only an open handoff can change: no outcome yet, or the optimistic transfer (which a
        # failed transfer may reopen). DNC, follow-up, meeting booked etc. are final.
        if self.s.outcome not in (None, Outcome.TRANSFERRED):
            return self._terminal(intent="already_ended")
        if not self.s.qualified:
            return self._ask(
                self.steps[self.s.state], intent="not_qualified_yet", lead="Not qualified yet. "
            )
        result = (req.value or "").strip().lower()
        offered = self.pack.on_qualified
        if result == "transferred" and "transfer" in offered:
            self.s.handoff_path = "transfer"
            self.s.outcome = Outcome.TRANSFERRED
            return self._terminal(intent="transferred")
        if result == "meeting_booked" and "book_meeting" in offered:
            self.s.handoff_path = "book_meeting"
            self.s.outcome = Outcome.MEETING_BOOKED
            return self._respond(
                intent="meeting_booked",
                instructions="Say the approved line word for word, then end the call.",
                approved_line=self._line(self._close("meeting_booked")),
                actions=[NextAction.END_CALL],
                lead_effect="done",
            )
        if result not in ("failed", "declined"):
            if self.s.outcome is Outcome.TRANSFERRED:
                return self._terminal(intent="handoff_unclear")
            return self._offer(self._path(), intent="handoff_unclear")
        paths = offered
        current = self._path()
        later = paths[paths.index(current) + 1 :]
        nxt = next((p for p in later if p != "follow_up"), None)
        if nxt is None:
            return self._follow_up(intent=f"{current}_{result}")
        return self._offer(nxt, intent=f"{current}_{result}")

    def _objection(self, req: DecisionRequest, category: str) -> Decision:
        if category == "wrong_person":
            return self._end(Outcome.WRONG_PERSON, self.pack.lines.wrong_person, None)
        if category == "call_me_later":
            return self._callback(req)
        repeat = category in self.s.objections
        self.s.objections.append(category)
        approved = self._approved_answer(category)
        if category == "not_interested" and (approved is None or repeat):
            if self.s.qualified:
                return self._follow_up(intent="not_interested")
            return self._end(Outcome.NOT_INTERESTED, self._close("not_interested"), "done")
        resume = self._resume_text()
        role = self.pack.persona.handoff_role
        if approved is not None:
            instructions = f"Say the approved line word for word, then {resume}"
        else:
            instructions = (
                "Answer in one short sentence using only what you know. Make no promises; if "
                f"unsure, say {role} can cover it. Then {resume}"
            )
        return self._respond(
            intent=category,
            instructions=instructions,
            approved_line=self._line(approved),
            actions=[NextAction.ANSWER, NextAction.ASK],
        )

    def _callback(self, req: DecisionRequest) -> Decision:
        if req.value:
            self.s.slots["callback_at"] = req.value
        decision = self._end(Outcome.CALLBACK, self._close("callback"), None)
        response = decision.response.model_copy(
            update={"allowed_next_actions": [NextAction.BOOK_CALLBACK, NextAction.END_CALL]}
        )
        return Decision(state=decision.state, response=response)

    def _dnc(self, req: DecisionRequest) -> Decision:
        self.s.slots["dnc_requested"] = True
        if "do_not_call" not in self.s.objections and req.event is not DecisionEvent.DNC_REQUEST:
            self.s.objections.append("do_not_call")
        return self._end(Outcome.DNC, self.pack.lines.dnc, "dnc")

    # ---- endings ---------------------------------------------------------------------------

    def _end(self, outcome: Outcome, line: str, effect: LeadEffect | None) -> Decision:
        self.s.outcome = outcome
        return self._respond(
            intent=self.s.disqualify_reason or outcome.value,
            instructions="Say the approved line word for word, then end the call.",
            approved_line=self._line(line),
            actions=[NextAction.END_CALL],
            lead_effect=effect,
        )

    def _terminal(self, *, intent: str) -> Decision:
        """Repeat the ending for a call that already has an outcome; change nothing."""
        outcome = self.s.outcome
        assert outcome is not None
        if outcome is Outcome.TRANSFERRED:
            line, action = self.pack.lines.transfer, NextAction.TRANSFER
        elif outcome in (Outcome.MEETING_BOOKED, Outcome.FOLLOW_UP):
            line, action = self._close(outcome.value), NextAction.END_CALL
        elif outcome is Outcome.DNC:
            line, action = self.pack.lines.dnc, NextAction.END_CALL
        elif outcome is Outcome.WRONG_PERSON:
            line, action = self.pack.lines.wrong_person, NextAction.END_CALL
        else:
            key = self.s.disqualify_reason or outcome.value
            line, action = self._close(key), NextAction.END_CALL
        return self._respond(
            intent=intent,
            instructions="The call has ended. Say the approved line if you have not, then "
            + ("transfer." if action is NextAction.TRANSFER else "end the call."),
            approved_line=self._line(line),
            actions=[action],
        )

    # ---- helpers ---------------------------------------------------------------------------

    def _ask(self, step: FlowState, *, intent: str, lead: str = "") -> Decision:
        return self._respond(
            intent=intent, instructions=lead + self._ask_text(step), actions=[NextAction.ASK]
        )

    def _respond(
        self,
        *,
        intent: str,
        instructions: str,
        actions: list[NextAction],
        approved_line: str | None = None,
        lead_effect: LeadEffect | None = None,
    ) -> Decision:
        response = DecisionResponse(
            decision_id=self.decision_id,
            state=self.s.state,
            intent=intent,
            instructions=_clip(instructions),
            approved_line=approved_line,
            allowed_next_actions=actions,
        )
        return Decision(state=self.s, response=response, lead_effect=lead_effect)

    def _rule_for(self, slot: str) -> Rule | None:
        return next((r for r in self.rules.rules if r.slot == slot), None)

    def _vars(self) -> dict[str, SlotValue]:
        return {**self.variables, **self.s.slots}

    def _ask_text(self, step: FlowState) -> str:
        return render(step.ask, self._vars())

    def _resume_text(self) -> str:
        """What to do after answering an objection: the current question, or the open handoff."""
        if self.s.state == HANDOFF_STATE:
            return "go back to offering meeting times."
        return f"ask: {self._ask_text(self.steps[self.s.state])}"

    def _approved_answer(self, category: str) -> str | None:
        lines = self.pack.lines
        if category == "how_got_my_info" and self.s.lead_source in lines.lead_sources:
            return lines.lead_sources[self.s.lead_source]
        return lines.objections.get(category)

    def _line(self, text: str | None) -> str | None:
        return None if text is None else render(text, self._vars())

    def _close(self, key: str) -> str:
        return self.pack.lines.close.get(key, self.pack.lines.fallback)


def _clip(text: str) -> str:
    if len(text) <= MAX_INSTRUCTIONS_CHARS:
        return text
    return text[: MAX_INSTRUCTIONS_CHARS - 1].rstrip() + "…"


def fallback_response(pack: Pack | None, state_id: str, decision_id: str) -> DecisionResponse:
    """ADR-004: on error or deadline, say the fallback line and end."""
    line = pack.lines.fallback if pack is not None else None
    return DecisionResponse(
        decision_id=decision_id,
        state=state_id,
        intent="fallback",
        instructions=(
            "Say the approved line word for word, then end the call."
            if line
            else "Say you are having a technical problem, someone will follow up, then end."
        ),
        approved_line=line,
        allowed_next_actions=[NextAction.END_CALL],
        is_fallback=True,
    )
